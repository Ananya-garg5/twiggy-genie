
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.models import AccessToken, User


TOKEN_EXPIRY_HOURS = 24


def hash_token(raw_token: str) -> str:
    """Return the SHA-256 hash of an access token."""
    return hashlib.sha256(
        raw_token.encode("utf-8")
    ).hexdigest()


def generate_access_token(db: Session, user_id: int) -> str:
    """Generate a secure token and store only its hash."""

    raw_token = secrets.token_urlsafe(32)

    token_hash = hash_token(raw_token)

    expires_at = datetime.now(timezone.utc) + timedelta(
        hours=TOKEN_EXPIRY_HOURS
    )

    access_token = AccessToken(
        user_id=user_id,
        token_hash=token_hash,
        expires_at=expires_at
    )

    db.add(access_token)
    db.flush()

    # Return the original token only once.
    return raw_token


def get_current_user(db: Session, raw_token: str) -> User:
    """Validate an access token and return its associated user."""

    token_hash = hash_token(raw_token)

    access_token = (
        db.query(AccessToken)
        .filter(AccessToken.token_hash == token_hash)
        .first()
    )

    if access_token is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid access token."
        )

    if access_token.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Access token has been revoked."
        )

    # SQLite may return a timezone-naive datetime.
    # Interpret it as UTC before comparing.
    expires_at = access_token.expires_at

    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(
            tzinfo=timezone.utc
        )

    if expires_at <= datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Access token has expired."
        )

    user = (
        db.query(User)
        .filter(User.id == access_token.user_id)
        .first()
    )

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User associated with token does not exist."
        )

    return user


def generate_token_for_existing_user(
    db: Session,
    user_id: int
) -> str:
    """Generate a new access token for an existing user."""

    user = (
        db.query(User)
        .filter(User.id == user_id)
        .first()
    )

    if user is None:
        raise ValueError("User not found.")

    return generate_access_token(db, user.id)
