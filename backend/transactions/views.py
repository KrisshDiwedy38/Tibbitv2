from rest_framework import viewsets, status, permissions
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from django.conf import settings
from django.db import transaction as db_transaction
from django.db.models import Q
from django.utils.crypto import constant_time_compare
from listings.models import Listings
from .models import Transaction, Review
from .serializers import (
    TransactionSerializer,
    TransactionCreateSerializer,
    OTPVerifySerializer,
    ReviewSerializer
)

class TransactionViewSet(viewsets.ModelViewSet):
    permission_classes = [permissions.IsAuthenticated]
    # A trade is only changed through its own actions (verify_otp, cancel). No
    # PUT/PATCH/DELETE, so neither party can edit agreed_price or delete the record.
    http_method_names = ['get', 'post', 'head', 'options']

    def get_queryset(self):
        user = self.request.user
        queryset = Transaction.objects.filter(
            Q(buyer=user) | Q(seller=user)
        ).select_related('buyer', 'seller', 'listing').order_by('-created_at')
        
        status_param = self.request.query_params.get('status')
        if status_param:
            queryset = queryset.filter(status=status_param)
        return queryset

    def get_serializer_class(self):
        if self.action == 'create':
            return TransactionCreateSerializer
        if self.action == 'verify_otp':
            return OTPVerifySerializer
        return TransactionSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        listing = serializer.validated_data['listing']
        buyer = serializer.validated_data.get('buyer')

        if buyer:
            seller = request.user
        else:
            seller = listing.seller
            buyer = request.user

        with db_transaction.atomic():
            # Lock the listing so two people starting trades at the same moment
            # can't both see a free unit. Lock order matches verify (trade rows
            # are only created here, the listing is the one row locked).
            listing = Listings.objects.select_for_update().get(pk=listing.pk)
            # Stale pending trades stop holding stock as soon as anyone looks.
            Transaction.expire_stale(Transaction.objects.filter(listing=listing))
            pending = Transaction.objects.filter(listing=listing, status='pending')

            # Re-checked under the lock: the serializer's checks ran before it,
            # so a double tap could otherwise create two trades.
            if listing.status != 'active':
                raise ValidationError({"listing": "This listing is no longer available for a new trade."})
            if pending.filter(buyer=buyer, seller=seller).exists():
                raise ValidationError("There's already an active trade for this listing between you two.")
            # Each pending trade reserves one unit until it completes, is
            # cancelled, is reported as a no-show, or expires.
            if pending.count() >= listing.quantity:
                raise ValidationError({"listing": "Every unit is reserved by a pending trade right now. Try again later."})

            transaction = serializer.save(buyer=buyer, seller=seller)
        # Only the creator's code exists yet; it is returned here once and never
        # again. The other party gets theirs from the my_code action.
        my_code = transaction.issue_code(transaction.party_of(request.user))

        out_serializer = TransactionSerializer(transaction, context={'request': request})
        return Response({**out_serializer.data, 'my_otp': my_code}, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def report_no_show(self, request, pk=None):
        """The party who turned up reports that the other didn't (rules in Transaction.no_show_problem)."""
        transaction = self.get_object()
        success, message = transaction.report_no_show(request.user)
        if not success:
            return Response({"error": message}, status=status.HTTP_400_BAD_REQUEST)
        return Response({
            "message": message,
            "transaction": TransactionSerializer(transaction, context={'request': request}).data,
        }, status=status.HTTP_200_OK)

    @action(detail=False, methods=['get', 'post'])
    def expire_stale(self, request):
        # Open to anonymous callers: see the as_view() overrides in urls.py.
        """
        Called by Vercel Cron (GET, "Authorization: Bearer <CRON_SECRET>") to
        expire stale pending trades in bulk. Trade creation already expires them
        lazily per listing; this catches the rest. 404 without the right secret,
        so the endpoint doesn't advertise itself.
        """
        secret = settings.CRON_SECRET
        if not secret or not constant_time_compare(request.headers.get('Authorization', ''), f'Bearer {secret}'):
            return Response({"error": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response({"expired": Transaction.expire_stale()}, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'])
    def my_code(self, request, pk=None):
        """
        Issue the requesting party a fresh code and return it once. Used the first
        time a party opens their code, and again if they lose it (the old one stops
        working). get_object() already 404s for anyone outside the trade.
        """
        transaction = self.get_object()
        code = transaction.issue_code(transaction.party_of(request.user))
        if code is None:
            return Response({"error": f"Transaction is already {transaction.status}."}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"code": code}, status=status.HTTP_200_OK)

    @action(detail=False, methods=['get'])
    def for_context(self, request):
        """
        Fetch existing transaction for a specific listing and other user (used in chat)
        """
        listing_id = request.query_params.get('listing_id')
        other_user_id = request.query_params.get('other_user_id')
        user = request.user

        if not listing_id or not other_user_id:
            return Response({"error": "listing_id and other_user_id are required."}, status=status.HTTP_400_BAD_REQUEST)

        transaction = Transaction.objects.filter(
            listing_id=listing_id
        ).filter(
            (Q(buyer=user, seller_id=other_user_id) | Q(seller=user, buyer_id=other_user_id))
        ).order_by('-created_at').first()

        if not transaction:
            return Response({"transaction": None}, status=status.HTTP_200_OK)

        serializer = TransactionSerializer(transaction, context={'request': request})
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], serializer_class=OTPVerifySerializer)
    def verify_otp(self, request, pk=None):
        """
        Unified OTP verification endpoint for on-campus physical exchange.
        Seller enters Buyer's OTP; Buyer enters Seller's OTP.
        """
        transaction = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        entered_otp = serializer.validated_data['otp'].strip()

        if request.user not in [transaction.buyer, transaction.seller]:
            return Response({"error": "You are not a party in this transaction."}, status=status.HTTP_403_FORBIDDEN)

        # If user is seller, verify buyer's OTP (entered by seller)
        if request.user == transaction.seller:
            success, message = transaction.verify_buyer_otp(entered_otp)
        else:
            # If user is buyer, verify seller's OTP (entered by buyer)
            success, message = transaction.verify_seller_otp(entered_otp)

        if success:
            # Reload from DB to get updated status and timestamps
            transaction.refresh_from_db()
            response_serializer = TransactionSerializer(transaction, context={'request': request})
            return Response({
                "message": message,
                "transaction": response_serializer.data
            }, status=status.HTTP_200_OK)

        return Response({"error": message}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        transaction = self.get_object()
        if request.user not in [transaction.buyer, transaction.seller]:
            return Response({"error": "Not authorized."}, status=status.HTTP_403_FORBIDDEN)
        
        success, message = transaction.cancel(cancelled_by=request.user)
        if not success:
            return Response({"error": message}, status=status.HTTP_400_BAD_REQUEST)

        response_serializer = TransactionSerializer(transaction, context={'request': request})
        return Response({
            "message": message,
            "transaction": response_serializer.data
        }, status=status.HTTP_200_OK)


class ReviewViewSet(viewsets.ModelViewSet):
    serializer_class = ReviewSerializer
    permission_classes = [permissions.IsAuthenticated]
    # Reviews are write-once: no editing or deleting after posting.
    http_method_names = ['get', 'post', 'head', 'options']

    def get_queryset(self):
        queryset = Review.objects.all().select_related('transaction', 'reviewer', 'reviewee').order_by('-created_at')
        user_id = self.request.query_params.get('user')
        if user_id:
            queryset = queryset.filter(reviewee_id=user_id)
        return queryset

    def perform_create(self, serializer):
        transaction = serializer.validated_data['transaction']
        
        if self.request.user not in [transaction.buyer, transaction.seller]:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You can only review a transaction you participated in.")
            
        if not transaction.is_completed():
            from rest_framework.exceptions import ValidationError
            raise ValidationError("You can only leave a review for a completed transaction.")
            
        if Review.objects.filter(transaction=transaction, reviewer=self.request.user).exists():
            from rest_framework.exceptions import ValidationError
            raise ValidationError("You have already reviewed this transaction.")

        reviewee = transaction.seller if self.request.user == transaction.buyer else transaction.buyer
        serializer.save(reviewer=self.request.user, reviewee=reviewee)
