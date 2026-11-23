from rest_framework import viewsets, status, permissions
from rest_framework.decorators import action
from rest_framework.response import Response
from django.db.models import Q
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import SearchFilter, OrderingFilter
from .models import Category, Listings, SavedListing
from .serializers import (
    CategorySerializer,
    ListingSerializer,
    ListingCreateUpdateSerializer,
    SavedListingSerializer
)

from backend.permissions import IsOwnerOrReadOnly

class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = CategorySerializer
    permission_classes = [permissions.AllowAny]

    def get_queryset(self):
        return Category.objects.filter(is_active=True)

class ListingViewSet(viewsets.ModelViewSet):
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['category', 'condition', 'listing_type']
    search_fields = ['title', 'description', 'location']
    ordering_fields = ['price', 'created_at']
    ordering = ['-created_at']

    def get_queryset(self):
        user = self.request.user
        base = Listings.objects.select_related('category', 'seller').prefetch_related('images')

        if self.action in ['update', 'partial_update', 'destroy']:
            # Only your own listings; anyone else's id is a 404, not a 403,
            # so the response doesn't confirm that the listing exists.
            return base.filter(seller=user)

        # Campus isolation: a student only ever sees listings from sellers at their
        # own university. This also covers save/unsave, which use get_object().
        # The join uses the existing FK indexes on users.university_id and listings.seller_id.
        if not user.university_id:
            return base.none()
        campus = base.filter(seller__university_id=user.university_id)

        if self.action == 'retrieve':
            # Your own hidden/expired listings stay viewable to you.
            return campus.filter(Q(status__in=['active', 'sold']) | Q(seller=user))

        # Deleted/expired listings are never browsable here (that used to be possible
        # with ?status=all); a seller's own listings in any status come from /mine/.
        return campus.filter(status__in=['active', 'sold'])

    def get_permissions(self):
        if self.action in ['update', 'partial_update', 'destroy']:
            return [permissions.IsAuthenticated(), IsOwnerOrReadOnly()]
        return [permissions.IsAuthenticated()]

    def get_serializer_class(self):
        if self.action in ['create', 'update', 'partial_update']:
            return ListingCreateUpdateSerializer
        return ListingSerializer

    def perform_create(self, serializer):
        serializer.save(seller=self.request.user)

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        instance.increment_views()
        serializer = self.get_serializer(instance)
        return Response(serializer.data)

    @action(detail=False, methods=['get'], permission_classes=[permissions.IsAuthenticated])
    def mine(self, request):
        status_filter = request.query_params.get('status')
        queryset = Listings.objects.filter(seller=request.user).select_related('category', 'seller').prefetch_related('images').order_by('-created_at')
        if status_filter and status_filter != 'all':
            queryset = queryset.filter(status=status_filter)
        serializer = ListingSerializer(queryset, many=True, context={'request': request})
        return Response(serializer.data)

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def save(self, request, pk=None):
        listing = self.get_object()
        saved_listing, created = SavedListing.objects.get_or_create(user=request.user, listing=listing)
        if created:
            return Response({'status': 'listing saved'}, status=status.HTTP_201_CREATED)
        return Response({'status': 'listing already saved'}, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def unsave(self, request, pk=None):
        listing = self.get_object()
        SavedListing.objects.filter(user=request.user, listing=listing).delete()
        return Response({'status': 'listing unsaved'}, status=status.HTTP_200_OK)

class SavedListingViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = SavedListingSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return SavedListing.objects.filter(user=self.request.user).select_related('listing')
