from django.conf import settings
from django.db import models, transaction as db_transaction
from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator, MaxValueValidator
from django.utils import timezone
from datetime import timedelta
from backend.otp import check_code, hash_code, new_code
from backend.storage_backends import AvatarStorage
from .managers import CustomUserManager

import logging
import math

logger = logging.getLogger(__name__)

class University(models.Model):
   """
   Model to store university details and their email domains.
   """

   name = models.CharField(max_length=200)
   slug = models.SlugField(max_length=200, unique=True, blank=True, null=True)
   email_domain = models.CharField(max_length=100, unique=True)
   location = models.CharField(max_length=200, blank=True, null=True)
   is_active = models.BooleanField(default=True)
   is_verified = models.BooleanField(default=False)
   created_at = models.DateTimeField(auto_now_add=True)

   class Meta:
      verbose_name = 'University'
      verbose_name_plural = 'Universities'
      ordering = ['name']

   def __str__(self):
      return self.name
   
   def save(self, *args, **kwargs):
      if not self.slug:
         from django.utils.text import slugify
         self.slug = slugify(self.name)
      super().save(*args, **kwargs)

class CustomUser(AbstractUser):
   """
   Custom User model that uses email as the primary identificator, includes OTP verification for student email validation
   """
   ROLE_CHOICES = [
      ('student', 'Student'),
      ('alumni', 'Alumni'),
      ('organization', 'Organization'),
   ]

   # Making username optional/auto-generated
   username = models.CharField(max_length=100, unique=True, blank=True, null=True)
   # Email as primary identifier 
   email = models.EmailField(unique=True)
   
   role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='student')
   
   # Setting relation from User to University
   university = models.ForeignKey(
      University,
      on_delete=models.PROTECT,
      related_name='students',
      null=True,
      blank=True
   )

   #Email Verification Fields
   is_email_verified = models.BooleanField(default=False)
   # HMAC of the current code (backend/otp.py), never the code itself.
   email_otp = models.CharField(max_length=64, blank=True, null=True)
   otp_created_at = models.DateTimeField(blank=True, null=True)
   otp_attempts = models.IntegerField(default=0)
   # Sends and failed attempts share one window (settings.OTP_WINDOW_MINUTES).
   # Requesting a new code never clears otp_attempts; only a successful verify
   # or the window running out does.
   otp_window_start = models.DateTimeField(blank=True, null=True)
   otp_send_count = models.PositiveSmallIntegerField(default=0)

   # Trades where the other party reported this user didn't turn up (see
   # Transaction.report_no_show). Lowers reputation_score and, at
   # settings.NO_SHOW_TRADE_BLOCK_THRESHOLD, blocks starting new trades.
   no_show_count = models.PositiveIntegerField(default=0)

   #Profile Fields
   phone_number = models.CharField(max_length=15, blank=True, null=True)
   profile_picture = models.ImageField(
      upload_to='profile_pictures/',
      storage=AvatarStorage(),
      blank=True,
      null=True
   )
        
   bio = models.TextField(max_length=500, blank=True, null=True)
   graduation_year = models.IntegerField(
      blank=True,
      null=True,
      validators=[MinValueValidator(2020), MaxValueValidator(2035)]
   )

   #Timestamps
   created_at = models.DateTimeField(auto_now_add=True)
   updated_at = models.DateTimeField(auto_now=True)

   # Use custom manager
   objects = CustomUserManager()
    
   # setting email for authentication instead of username
   USERNAME_FIELD = 'email'
   REQUIRED_FIELDS = ['first_name', 'last_name']
    
   class Meta:
      db_table = 'users'
      verbose_name = 'User'
      verbose_name_plural = 'Users'
      ordering = ['-created_at']

   def __str__(self):
      return self.email

   @property
   def reputation_score(self):
      """
      Average rating from reviews received (0.0 with none yet), minus
      settings.NO_SHOW_REPUTATION_PENALTY per reported no-show, never below 0.
      """
      from django.db.models import Avg
      avg = self.reviews_received.aggregate(Avg('rating'))['rating__avg'] or 0.0
      penalty = self.no_show_count * settings.NO_SHOW_REPUTATION_PENALTY
      return round(max(0.0, avg - penalty), 2)

   @property
   def blocked_from_trading(self):
      return self.no_show_count >= settings.NO_SHOW_TRADE_BLOCK_THRESHOLD

   def save(self, *args, **kwargs):
      """
      Overiding Save to auto-generate username
      """

      if not self.username:
         self.username = self.email.split('@')[0]
      super().save(*args, **kwargs)

   def get_full_name(self):

      full_name = f'{self.first_name} {self.last_name}'
      return full_name.strip()

   @property
   def avatar_url(self):
      """Profile picture URL, or None if unset/unreadable — the one place this try/except lives."""
      if not self.profile_picture:
         return None
      try:
         return self.profile_picture.url
      except Exception:
         return None

   def _locked(self):
      """Fresh copy of this row with a FOR UPDATE lock. Call inside db_transaction.atomic()."""
      return type(self).objects.select_for_update().get(pk=self.pk)

   def _otp_context(self):
      return f"user:{self.pk}:email"

   def _otp_window_active(self):
      return bool(self.otp_window_start) and (
         timezone.now() - self.otp_window_start < timedelta(minutes=settings.OTP_WINDOW_MINUTES)
      )

   def otp_retry_after_seconds(self):
      """Seconds until the current OTP window ends (0 if no window is active)."""
      if not self._otp_window_active():
         return 0
      window_end = self.otp_window_start + timedelta(minutes=settings.OTP_WINDOW_MINUTES)
      return max(1, math.ceil((window_end - timezone.now()).total_seconds()))

   def generate_otp(self):
      """
      Create a new 6-digit OTP and email it to the user.
      Returns the OTP, or None if the send limit for the current window is used up.

      Register, resend and password reset all come through here, so the limit and
      the "never reset attempts on resend" rule apply to every path at once.
      """
      # Row lock so two simultaneous requests can't both see a free slot and both send.
      with db_transaction.atomic():
         user = self._locked()
         if not user._otp_window_active():
            user.otp_window_start = timezone.now()
            user.otp_send_count = 0
            user.otp_attempts = 0
         if user.otp_send_count >= settings.OTP_MAX_SENDS_PER_WINDOW:
            self.refresh_from_db()
            return None
         otp = new_code()
         user.email_otp = hash_code(otp, user._otp_context())
         user.otp_created_at = timezone.now()
         user.otp_send_count += 1
         user.save(update_fields=['email_otp', 'otp_created_at', 'otp_send_count', 'otp_attempts', 'otp_window_start'])
      self.refresh_from_db()

      # Email is sent after the lock is released so a slow mail server never holds the row.
      from django.core.mail import send_mail
      subject = 'Your Tibbit Verification OTP'
      message = f'Your OTP (One Time Password) is {otp}. It is valid for {settings.OTP_EXPIRY_MINUTES} minutes.'
      email_from = getattr(settings, 'DEFAULT_FROM_EMAIL', 'onboarding@resend.dev')

      if settings.DEBUG:
         # Local development only; production never logs a code.
         logger.info("[DEV OTP] %s: %s", self.email, otp)

      try:
         send_mail(subject, message, email_from, [self.email])
      except Exception:
         logger.exception("Failed to send OTP email to %s", self.email)

      return otp

   def is_otp_valid(self):
      """Checking if the OTP has not expired."""
      if not self.otp_created_at:
         return False
      return timezone.now() - self.otp_created_at < timedelta(minutes=settings.OTP_EXPIRY_MINUTES)

   def verify_otp(self, entered_otp):
      """
      Verifying entered OTP.
      Returns (success : bool , message : str)
      """
      # Row lock so parallel wrong guesses are counted one by one and can't slip past the cap.
      with db_transaction.atomic():
         user = self._locked()
         result = user._check_otp(entered_otp)
      self.refresh_from_db()
      return result

   def _check_otp(self, entered_otp):
      """Runs on the locked row from verify_otp."""
      if not self.email_otp:
         return False, "No OTP found, Please request a new OTP"

      # attempts from an old window are stale; that window's code has also expired.
      if self.otp_attempts >= settings.OTP_MAX_ATTEMPTS and self._otp_window_active():
         minutes = math.ceil(self.otp_retry_after_seconds() / 60)
         return False, f"Too many failed attempts. Try again in {minutes} minute(s)."

      if not self.is_otp_valid():
         return False, "OTP has expired, Please request a new OTP"

      if not check_code(entered_otp, self.email_otp, self._otp_context()):
         self.otp_attempts += 1
         self.save(update_fields=['otp_attempts'])
         remaining = max(0, settings.OTP_MAX_ATTEMPTS - self.otp_attempts)
         return False, f"Invalid OTP , {remaining} attempts remaining."

      self.is_email_verified = True
      self.email_otp = None
      self.otp_created_at = None
      self.otp_attempts = 0
      self.save(update_fields=['is_email_verified', 'email_otp', 'otp_created_at', 'otp_attempts'])

      return True, "Email Verified successfully!"

class WaitlistEntry(models.Model):
   """
   Model to store waitlist signups before full registration.
   """
   email = models.EmailField(unique=True)
   university_name = models.CharField(max_length=200)
   is_verified = models.BooleanField(default=False)
   created_at = models.DateTimeField(auto_now_add=True)

   class Meta:
      verbose_name = 'Waitlist Entry'
      verbose_name_plural = 'Waitlist Entries'
      ordering = ['-created_at']

   def __str__(self):
      return f"{self.email} - {self.university_name}"
