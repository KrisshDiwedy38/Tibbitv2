from django.db import models, transaction as db_transaction
from django.db.models import F, Q
from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone
from datetime import timedelta
from backend.otp import check_code, hash_code, new_code
from listings.models import Listings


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
      ('no_show', 'No-show'),          # One party reported the other never turned up
      ('expired', 'Expired'),          # Went stale without a handoff; frees the reserved stock
   ]

   MAX_OTP_ATTEMPTS = 5
   OTP_VALID_FOR = timedelta(hours=24)
   # A no-show can be reported this long after the agreed meetup time...
   NO_SHOW_GRACE = timedelta(minutes=30)
   # ...and a pending trade goes stale (expires) this long after it, or after
   # creation for older trades that have no meetup time.
   STALE_AFTER = timedelta(hours=24)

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
   # seller_otp / buyer_otp hold an HMAC of each party's code (backend/otp.py), never the code.
   seller_otp = models.CharField(max_length=64, blank=True, null=True)
   seller_otp_created_at = models.DateTimeField(blank=True, null=True)
   seller_otp_attempts = models.PositiveSmallIntegerField(default=0)
   seller_verified = models.BooleanField(default=False)
   seller_verified_at = models.DateTimeField(blank=True, null=True)

   # OTP verification for buyer
   buyer_otp = models.CharField(max_length=64, blank=True, null=True)
   buyer_otp_created_at = models.DateTimeField(blank=True, null=True)
   buyer_otp_attempts = models.PositiveSmallIntegerField(default=0)
   buyer_verified = models.BooleanField(default=False)
   buyer_verified_at = models.DateTimeField(blank=True, null=True)
   
   # Notes
   notes = models.TextField(blank=True, null=True)

   # Agreed meetup time. Required for new trades (null only on older rows).
   meetup_at = models.DateTimeField(blank=True, null=True)

   # Who reported the no-show (the other party is the one who didn't turn up).
   no_show_reported_by = models.ForeignKey(
      settings.AUTH_USER_MODEL,
      on_delete=models.SET_NULL,
      null=True,
      blank=True,
      related_name='+'
   )
   no_show_reported_at = models.DateTimeField(blank=True, null=True)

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
    
   def party_of(self, user):
      """'seller', 'buyer', or None for someone outside the trade."""
      if user.pk == self.seller_id:
         return 'seller'
      if user.pk == self.buyer_id:
         return 'buyer'
      return None

   def _otp_context(self, party):
      return f"trade:{self.pk}:{party}"

   def issue_code(self, party):
      """
      Give `party` a fresh code and return it. Only its hash is stored, so this
      return value is the one and only time the plaintext exists: the API shows
      it to its owner once, and losing it means asking for a new one.
      Returns None if the trade is no longer pending.

      The failed-attempt counter for this code is deliberately NOT reset: otherwise
      the person guessing could get unlimited tries by having a new code issued.
      """
      with db_transaction.atomic():
         trade = Transaction.objects.select_for_update().get(pk=self.pk)
         if trade.status != 'pending':
            code = None
         else:
            code = new_code()
            setattr(trade, f'{party}_otp', hash_code(code, trade._otp_context(party)))
            setattr(trade, f'{party}_otp_created_at', timezone.now())
            trade.save(update_fields=[f'{party}_otp', f'{party}_otp_created_at'])
      self.refresh_from_db()
      return code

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

      stored_hash = getattr(self, f'{party}_otp')
      if not stored_hash:
         return False, f"The {party} hasn't opened their code yet. Ask them to tap 'Show my code'."

      if getattr(self, f'{party}_verified'):
         return True, f"{label} is already verified."

      attempts = getattr(self, f'{party}_otp_attempts')
      if attempts >= self.MAX_OTP_ATTEMPTS:
         return False, "Too many failed attempts. Cancel and start a new trade to get fresh codes."

      if not self._otp_still_valid(getattr(self, f'{party}_otp_created_at')):
         return False, f"{label} OTP has expired."

      if not check_code(entered_otp, stored_hash, self._otp_context(party)):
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

   def stale_at(self):
      """When this trade expires if it is still pending."""
      return (self.meetup_at or self.created_at) + self.STALE_AFTER

   def no_show_problem(self, reporter, now=None):
      """Why `reporter` can't report a no-show right now, or None if they can."""
      now = now or timezone.now()
      if self.party_of(reporter) is None:
         return "You are not part of this trade."
      if self.status != 'pending':
         return f"Transaction is already {self.status}."
      if not self.meetup_at:
         return "This trade has no meetup time, so a no-show can't be reported."
      if now < self.meetup_at + self.NO_SHOW_GRACE:
         return "You can report a no-show 30 minutes after the meetup time."
      if now >= self.stale_at():
         return "This trade has expired."
      # A verified code means the two of them met in person, so neither can
      # claim the other never showed up.
      if self.seller_verified or self.buyer_verified:
         return "A code was already verified, so the meetup happened. Cancel the trade instead."
      return None

   def report_no_show(self, reporter):
      """
      The party who turned up reports that the other didn't. Closes the trade
      (which releases the reserved stock) and adds one to the absent party's
      no_show_count. Returns (success, message).
      """
      with db_transaction.atomic():
         trade = Transaction.objects.select_for_update().get(pk=self.pk)
         problem = trade.no_show_problem(reporter)
         if problem:
            success, message = False, problem
         else:
            trade.status = 'no_show'
            trade.no_show_reported_by = reporter
            trade.no_show_reported_at = timezone.now()
            trade.save(update_fields=['status', 'no_show_reported_by', 'no_show_reported_at'])
            absent_id = trade.buyer_id if reporter.pk == trade.seller_id else trade.seller_id
            # F() does the +1 inside the UPDATE statement, so concurrent reports
            # against the same user (on different trades) can't overwrite each other.
            get_user_model().objects.filter(pk=absent_id).update(no_show_count=F('no_show_count') + 1)
            success, message = True, "No-show reported. The trade is closed and the item is available again."
      self.refresh_from_db()
      return success, message

   @classmethod
   def expire_stale(cls, queryset=None):
      """
      Mark pending trades past stale_at() as expired, which releases the stock
      they were holding. Returns how many were expired.
      """
      now = timezone.now()
      stale = (
         Q(meetup_at__isnull=False, meetup_at__lt=now - cls.STALE_AFTER)
         | Q(meetup_at__isnull=True, created_at__lt=now - cls.STALE_AFTER)
      )
      queryset = cls.objects.all() if queryset is None else queryset
      # One UPDATE ... WHERE status = 'pending'. If a trade is being completed at
      # the same moment, its row lock makes this wait, and Postgres re-checks the
      # WHERE afterwards, so a trade that just completed is never overwritten.
      return queryset.filter(stale, status='pending').update(status='expired', cancelled_at=now)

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
