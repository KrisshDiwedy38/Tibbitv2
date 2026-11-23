from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers
from .models import Transaction, Review
from users.models import CustomUser
from listings.models import Listings

class TransactionSerializer(serializers.ModelSerializer):
    seller_email = serializers.CharField(source='seller.email', read_only=True)
    seller_name = serializers.SerializerMethodField()
    seller_avatar = serializers.SerializerMethodField()
    buyer_email = serializers.CharField(source='buyer.email', read_only=True)
    buyer_name = serializers.SerializerMethodField()
    buyer_avatar = serializers.SerializerMethodField()
    listing_title = serializers.CharField(source='listing.title', read_only=True)
    listing_image = serializers.SerializerMethodField()
    my_code_issued = serializers.SerializerMethodField()
    i_verified = serializers.SerializerMethodField()
    other_party_verified = serializers.SerializerMethodField()
    has_reviewed = serializers.SerializerMethodField()
    can_report_no_show = serializers.SerializerMethodField()

    class Meta:
        model = Transaction
        fields = [
            'id', 'seller', 'seller_email', 'seller_name', 'seller_avatar',
            'buyer', 'buyer_email', 'buyer_name', 'buyer_avatar',
            'listing', 'listing_title', 'listing_image', 'agreed_price',
            'status', 'seller_verified', 'buyer_verified', 'i_verified',
            'other_party_verified', 'my_code_issued', 'has_reviewed', 'notes',
            'meetup_at', 'can_report_no_show', 'no_show_reported_by',
            'created_at', 'completed_at', 'cancelled_at'
        ]
        read_only_fields = [
            'seller', 'buyer', 'status', 'seller_verified', 'buyer_verified',
            'meetup_at', 'no_show_reported_by',
            'created_at', 'completed_at', 'cancelled_at'
        ]

    def get_can_report_no_show(self, obj):
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return False
        return obj.no_show_problem(request.user) is None

    def get_seller_name(self, obj):
        name = obj.seller.get_full_name()
        return name.strip() if name and name.strip() else obj.seller.email.split('@')[0]

    def get_seller_avatar(self, obj):
        return obj.seller.avatar_url

    def get_buyer_name(self, obj):
        name = obj.buyer.get_full_name()
        return name.strip() if name and name.strip() else obj.buyer.email.split('@')[0]

    def get_buyer_avatar(self, obj):
        return obj.buyer.avatar_url

    def get_listing_image(self, obj):
        if obj.listing and obj.listing.images.exists():
            try:
                return obj.listing.images.first().image.url
            except Exception:
                return None
        return None

    def get_my_code_issued(self, obj):
        """Whether the current user already has a code. The code itself is never readable again."""
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return False
        party = obj.party_of(request.user)
        return bool(party and getattr(obj, f'{party}_otp'))

    def get_i_verified(self, obj):
        """Has the current user completed THEIR verification action (entered the other party's OTP)?"""
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return False
        if request.user == obj.seller:
            return obj.buyer_verified
        if request.user == obj.buyer:
            return obj.seller_verified
        return False

    def get_other_party_verified(self, obj):
        """Has the other party completed THEIR verification action (entered the current user's OTP)?"""
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return False
        if request.user == obj.seller:
            return obj.seller_verified
        if request.user == obj.buyer:
            return obj.buyer_verified
        return False

    def get_has_reviewed(self, obj):
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return False
        return Review.objects.filter(transaction=obj, reviewer=request.user).exists()


class TransactionCreateSerializer(serializers.ModelSerializer):
    buyer = serializers.PrimaryKeyRelatedField(queryset=CustomUser.objects.all(), required=False)

    # Required: without an agreed time there is no point after which a no-show can be reported.
    meetup_at = serializers.DateTimeField(required=True)

    class Meta:
        model = Transaction
        fields = ['listing', 'buyer', 'agreed_price', 'notes', 'meetup_at']

    MAX_MEETUP_AHEAD = timedelta(days=14)
    # Small allowance for clock differences between the browser and the server.
    MEETUP_CLOCK_SKEW = timedelta(minutes=5)

    def validate_meetup_at(self, value):
        now = timezone.now()
        if value < now - self.MEETUP_CLOCK_SKEW:
            raise serializers.ValidationError("The meetup time must be in the future.")
        if value > now + self.MAX_MEETUP_AHEAD:
            raise serializers.ValidationError("Pick a meetup time within the next 14 days.")
        return value

    def validate(self, attrs):
        request = self.context.get('request')
        listing = attrs.get('listing')
        buyer = attrs.get('buyer')

        # Campus isolation: same rule as listing browsing, so an id from another
        # campus can't be traded on directly. Same message as an unavailable listing,
        # so it doesn't reveal that the listing exists elsewhere.
        if not request.user.university_id or listing.seller.university_id != request.user.university_id:
            raise serializers.ValidationError({"listing": "This listing is no longer available for a new trade."})

        if buyer and buyer.university_id != request.user.university_id:
            raise serializers.ValidationError({"buyer": "You can only trade with students from your campus."})

        if listing.status != 'active':
            raise serializers.ValidationError({"listing": "This listing is no longer available for a new trade."})

        if not buyer and request.user == listing.seller:
            raise serializers.ValidationError({"buyer": "Buyer ID is required when seller initiates transaction."})

        if buyer and request.user != listing.seller:
            raise serializers.ValidationError({"listing": "Only the listing's seller can start a transaction with a specific buyer."})

        actual_buyer = buyer if buyer else request.user
        if actual_buyer == listing.seller:
            raise serializers.ValidationError("Buyer and seller cannot be the same person.")

        # Repeat no-shows can't start or be pulled into new trades.
        if request.user.blocked_from_trading:
            raise serializers.ValidationError("You can't start new trades because of repeated no-shows. Contact support.")
        other_party = listing.seller if actual_buyer == request.user else actual_buyer
        if other_party.blocked_from_trading:
            raise serializers.ValidationError("This student can't take part in new trades right now.")

        # The "already an active trade" and stock checks live in the view, under
        # the listing lock and after stale trades are expired.
        return attrs


class OTPVerifySerializer(serializers.Serializer):
    otp = serializers.CharField(max_length=6, min_length=6)


class ReviewSerializer(serializers.ModelSerializer):
    reviewer_email = serializers.CharField(source='reviewer.email', read_only=True)
    reviewer_name = serializers.SerializerMethodField()
    reviewer_avatar = serializers.SerializerMethodField()
    reviewee_email = serializers.CharField(source='reviewee.email', read_only=True)

    class Meta:
        model = Review
        fields = [
            'id', 'transaction', 'reviewer', 'reviewer_email', 'reviewer_name',
            'reviewer_avatar', 'reviewee', 'reviewee_email', 'rating', 'comment', 'created_at'
        ]
        read_only_fields = ['reviewer', 'reviewee', 'created_at']

    def get_reviewer_name(self, obj):
        name = obj.reviewer.get_full_name()
        return name.strip() if name and name.strip() else obj.reviewer.email.split('@')[0]

    def get_reviewer_avatar(self, obj):
        return obj.reviewer.avatar_url


class PublicReviewSerializer(ReviewSerializer):
    """Review serializer for public-facing profiles — omits reviewer/reviewee email (PII)."""
    class Meta(ReviewSerializer.Meta):
        fields = [f for f in ReviewSerializer.Meta.fields if f not in ('reviewer_email', 'reviewee_email')]
