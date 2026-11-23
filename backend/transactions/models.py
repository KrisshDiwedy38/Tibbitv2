from django.db import models, transaction as db_transaction
from django.conf import settings
from django.utils import timezone
from datetime import timedelta
from listings.models import Listings
import secrets


class Transaction(models.Model):
   """
   Records of completed/in-progress transactions with OTP verification
   """
   # Status choices
   STATUS_CHOICES = [
      ('pending', 'Pending'),          # Transaction initiated, waiting for OTP verification
      ('completed', 'Completed'),      # Both OTPs verified
      ('cancelled', 'Cancelled'),      # Either party cancelled
      ('disputed', 'Disputed'),        # Issue reported
   ]
   
   MAX_OTP_ATTEMPTS = 5
   OTP_VALID_FOR = timedelta(hours=24)

   # Parties involved
   seller = models.ForeignKey(
      settings.AUTH_USER_MODEL,
      on_delete=models.CASCADE,
      related_name='transactions_as_seller'
   )
   buyer = models.ForeignKey(
      settings.AUTH_USER_MODEL,
      on_delete=models.CASCADE,
      related_name='transactions_as_buyer'
   )
   
   # Related listing
   listing = models.ForeignKey(
      Listings,
      on_delete=models.SET_NULL,
      null=True,
      related_name='transactions'
   )
   
   # Transaction details
   agreed_price = models.DecimalField(max_digits=10, decimal_places=2)
   status = models.CharField(
      max_length=20,
      choices=STATUS_CHOICES,
      default='pending'
   )
   
   # OTP verification for seller
   seller_otp = models.CharField(max_length=6, blank=True, null=True)
   seller_otp_created_at = models.DateTimeField(blank=True, null=True)
   seller_otp_attempts = models.PositiveSmallIntegerField(default=0)
   seller_verified = models.BooleanField(default=False)
   seller_verified_at = models.DateTimeField(blank=True, null=True)

   # OTP verification for buyer
   buyer_otp = models.CharField(max_length=6, blank=True, null=True)
   buyer_otp_created_at = models.DateTimeField(blank=True, null=True)
   buyer_otp_attempts = models.PositiveSmallIntegerField(default=0)
   buyer_verified = models.BooleanField(default=False)
   buyer_verified_at = models.DateTimeField(blank=True, null=True)
   
   # Notes
   notes = models.TextField(blank=True, null=True)
   
   # Timestamps
   created_at = models.DateTimeField(auto_now_add=True)
   completed_at = models.DateTimeField(blank=True, null=True)
   cancelled_at = models.DateTimeField(blank=True, null=True)
   
   class Meta:
      db_table = 'transactions'
      verbose_name = 'Transaction'
      verbose_name_plural = 'Transactions'
      ordering = ['-created_at']
      indexes = [
         models.Index(fields=['seller', '-created_at']),
         models.Index(fields=['buyer', '-created_at']),
         models.Index(fields=['status', '-created_at']),
      ]
   
   def __str__(self):
      return f"Transaction #{self.id}: {self.seller.email} → {self.buyer.email}"
      
   def clean(self):
      from django.core.exceptions import ValidationError
      if self.buyer == self.seller:
         raise ValidationError("Buyer and seller cannot be the same person.")
         
   def save(self, *args, **kwargs):
      self.clean()
      super().save(*args, **kwargs)
    
   def generate_otps(self):
      """
      Generate OTPs for both seller and buyer
      Returns (seller_otp, buyer_otp)
      """
      # Generate seller OTP
      self.seller_otp = str(secrets.randbelow(1000000)).zfill(6)
      self.seller_otp_created_at = timezone.now()
      
      # Generate buyer OTP
      self.buyer_otp = str(secrets.randbelow(1000000)).zfill(6)
      self.buyer_otp_created_at = timezone.now()
      
      self.save()
      return self.seller_otp, self.buyer_otp
   
   def _otp_still_valid(self, created_at):
      """A trade code is valid for OTP_VALID_FOR after it was generated."""
      return bool(created_at) and timezone.now() - created_at < self.OTP_VALID_FOR

   def verify_seller_otp(self, entered_otp):
      """Buyer enters the seller's code. Returns (success, message)."""
      return self._verify_party_otp('seller', entered_otp)

   def verify_buyer_otp(self, entered_otp):
      """Seller enters the buyer's code. Returns (success, message)."""
      return self._verify_party_otp('buyer', entered_otp)

   def _verify_party_otp(self, party, entered_otp):
      # Lock the trade row so concurrent requests (a double tap, or both parties
      # at the same moment) run one after another: every wrong guess is counted,
      # so parallel guesses can't get past the attempt cap, and completion plus
      # the stock reduction happen exactly once.
      with db_transaction.atomic():
         trade = Transaction.objects.select_for_update().get(pk=self.pk)
         result = trade._apply_party_otp(party, entered_otp)
      self.refresh_from_db()
      return result

   def _apply_party_otp(self, party, entered_otp):
      """Runs on the locked row. party is 'seller' or 'buyer': whose code is being checked."""
      label = party.capitalize()

      # The guard lives here, not in the view, so no caller can verify a
      # cancelled or completed trade.
      if self.status != 'pending':
         return False, f"Transaction is already {self.status}."

      stored_otp = getattr(self, f'{party}_otp')
      if not stored_otp:
         return False, f"No OTP found for {party}."

      if getattr(self, f'{party}_verified'):
         return True, f"{label} is already verified."

      attempts = getattr(self, f'{party}_otp_attempts')
      if attempts >= self.MAX_OTP_ATTEMPTS:
         return False, "Too many failed attempts. Cancel and start a new trade to get fresh codes."

      if not self._otp_still_valid(getattr(self, f'{party}_otp_created_at')):
         return False, f"{label} OTP has expired."

      if not secrets.compare_digest(stored_otp, entered_otp):
         attempts += 1
         setattr(self, f'{party}_otp_attempts', attempts)
         self.save(update_fields=[f'{party}_otp_attempts'])
         return False, f"Invalid {party} OTP. {self.MAX_OTP_ATTEMPTS - attempts} attempts remaining."

      now = timezone.now()
      setattr(self, f'{party}_verified', True)
      setattr(self, f'{party}_verified_at', now)
      changed = [f'{party}_verified', f'{party}_verified_at']

      if self.seller_verified and self.buyer_verified:
         self.status = 'completed'
         self.completed_at = now
         changed += ['status', 'completed_at']
         # Lock the listing too, so two trades finishing at once can't both read
         # the same quantity and oversell. Lock order is always trade, then listing.
         listing = Listings.objects.select_for_update().filter(pk=self.listing_id).first()
         if listing:
            listing.reduce_quantity()

      self.save(update_fields=changed)
      return True, f"{label} verified successfully!"

   def cancel(self, cancelled_by):
      """Cancel a pending trade. Returns (success, message)."""
      with db_transaction.atomic():
         trade = Transaction.objects.select_for_update().get(pk=self.pk)
         if trade.status != 'pending':
            success, message = False, "Only pending transactions can be cancelled."
         else:
            trade.status = 'cancelled'
            trade.cancelled_at = timezone.now()
            trade.notes = f"Cancelled by {cancelled_by.email} at {trade.cancelled_at}"
            trade.save(update_fields=['status', 'cancelled_at', 'notes'])
            success, message = True, "Transaction cancelled successfully."
      self.refresh_from_db()
      return success, message
   
   def is_completed(self):
      """Check if transaction is completed"""
      return self.status == 'completed'


class Review(models.Model):
   """
   Reviews/ratings after transaction completion
   """
   # Rating choices
   RATING_CHOICES = [
      (1, '1 Star'),
      (2, '2 Stars'),
      (3, '3 Stars'),
      (4, '4 Stars'),
      (5, '5 Stars'),
   ]
   
   # RESTRICT, not PROTECT: deleting a Transaction directly is refused while it has
   # reviews, but deleting a user still works, because that delete cascades to the
   # user's reviews and the trade in the same operation. PROTECT would block that too.
   transaction = models.ForeignKey(
      Transaction,
      on_delete=models.RESTRICT,
      related_name='reviews'
   )
   reviewer = models.ForeignKey(
      settings.AUTH_USER_MODEL,
      on_delete=models.CASCADE,
      related_name='reviews_given'
   )
   reviewee = models.ForeignKey(
      settings.AUTH_USER_MODEL,
      on_delete=models.CASCADE,
      related_name='reviews_received'
   )
   rating = models.IntegerField(choices=RATING_CHOICES)
   comment = models.TextField(blank=True, null=True)
   created_at = models.DateTimeField(auto_now_add=True)
   
   class Meta:
      db_table = 'reviews'
      verbose_name = 'Review'
      verbose_name_plural = 'Reviews'
      unique_together = ['transaction', 'reviewer']  # One review per person per transaction
      ordering = ['-created_at']
   
   def __str__(self):
      return f"{self.reviewer.email} → {self.reviewee.email}: {self.rating} stars"
