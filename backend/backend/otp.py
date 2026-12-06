"""
One-time codes are never stored in plaintext; the database holds only an HMAC.

Why HMAC with SECRET_KEY and not a password hash: a 6-digit code has only a
million possible values, so a slow hash (PBKDF2/bcrypt) can still be brute-forced
offline in minutes. The secret key is what protects a leaked database: without
it, the stored HMACs can't be checked against any guess.

Each hash is bound to a context ("user:12:email", "trade:7:seller"), so the same
code in two rows produces different hashes and one row's hash is useless in another.
"""
import secrets

from django.utils.crypto import constant_time_compare, salted_hmac


def new_code():
    """Random 6-digit code from a cryptographic RNG."""
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_code(code, context):
    return salted_hmac("tibbit.otp", f"{context}:{code}", algorithm="sha256").hexdigest()


def check_code(code, stored_hash, context):
    """Constant-time comparison so response timing doesn't leak how close a guess was."""
    return bool(stored_hash) and constant_time_compare(hash_code(code, context), stored_hash)
