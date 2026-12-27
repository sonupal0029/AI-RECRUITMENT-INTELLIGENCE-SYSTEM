"""Password hashing (Argon2id) and the password policy.

Passwords are never logged, returned or stored in any other form. Verification of an unknown account still runs
one hash so response time does not reveal whether an e-mail address is registered.
"""

from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher()  # argon2id with the library's current recommended parameters
_DUMMY_HASH = _hasher.hash("timing-equaliser-not-a-real-password")

# Not a dictionary: just the passwords people reach for first. Length + this list + the e-mail check is the policy.
_COMMON = frozenset(
    "password passw0rd letmein welcome admin administrator qwerty abc123 iloveyou changeme secret recruitment".split()
)
MAX_LENGTH = 128  # bounds hashing cost
_LEET = str.maketrans("0134@$5", "oleaass")


def _common_base(lowered: str) -> str:
    """'Passw0rd2024!' -> 'password': undo common substitutions, drop trailing digits/symbols."""
    return lowered.rstrip("0123456789!@#$%^&*()-_=+.?").translate(_LEET)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, stored_hash: str | None) -> bool:
    """Constant-ish time: an unknown user (``stored_hash=None``) is verified against a dummy hash."""
    try:
        return _hasher.verify(stored_hash or _DUMMY_HASH, password) and stored_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(stored_hash: str) -> bool:
    return _hasher.check_needs_rehash(stored_hash)


def password_problems(password: str, *, email: str = "", min_length: int = 12) -> list[str]:
    """Human-readable reasons a password is not acceptable (empty list = acceptable)."""
    problems: list[str] = []
    if len(password) < min_length:
        problems.append(f"Use at least {min_length} characters.")
    if len(password) > MAX_LENGTH:
        problems.append(f"Use at most {MAX_LENGTH} characters.")
    lowered = password.lower()
    if _common_base(lowered) in _COMMON:
        problems.append("That password is too common.")
    local = email.split("@", 1)[0].lower()
    if len(local) >= 3 and local in lowered:
        problems.append("The password must not contain your e-mail name.")
    if len(set(password)) < 5:
        problems.append("Use a wider mix of characters.")
    if password.strip() != password:
        problems.append("The password must not start or end with a space.")
    return problems
