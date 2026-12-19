from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from app.config import settings


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


# Used when the email does not exist, so both paths cost one bcrypt check and
# response time does not reveal which emails have accounts.
_DUMMY_HASH = bcrypt.hashpw(b"documind-timing-equalizer", bcrypt.gensalt()).decode()


def burn_password_check(password: str) -> None:
    verify_password(password, _DUMMY_HASH)


def verify_password(password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(
            password.encode("utf-8"), hashed_password.encode("utf-8")
        )
    except ValueError:
        return False


MAX_PASSWORD_BYTES = 72


def password_fits_bcrypt(password: str) -> bool:
    """bcrypt only uses the first 72 bytes; Vietnamese characters take 2-3 bytes."""
    return len(password.encode("utf-8")) <= MAX_PASSWORD_BYTES


def create_access_token(subject: str, version: int = 0) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": subject,
        "ver": version,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> tuple[str, int] | None:
    """Return (subject, token version) for a valid token, otherwise None."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "iat"]},
        )
    except jwt.PyJWTError:
        return None
    subject = payload.get("sub")
    version = payload.get("ver", 0)
    if not isinstance(subject, str) or not isinstance(version, int):
        return None
    return subject, version
