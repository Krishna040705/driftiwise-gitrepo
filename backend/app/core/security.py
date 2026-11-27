from datetime import datetime, timedelta, timezone
from enum import Enum
import secrets
from typing import Any, Optional

import bcrypt
import jwt

from app.core.config import settings


class UserRole(str, Enum):
    ADMIN = "admin"
    ML_ENGINEER = "ml_engineer"
    REVIEWER = "reviewer"
    DEVICE_OPERATOR = "device_operator"
    VIEWER = "viewer"


ROLE_LABELS = {
    UserRole.ADMIN: "Administrator",
    UserRole.ML_ENGINEER: "ML Engineer / Researcher",
    UserRole.REVIEWER: "Reviewer / Faculty",
    UserRole.DEVICE_OPERATOR: "Device Operator",
    UserRole.VIEWER: "Viewer",
}


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def create_access_token(subject: str, role: str, extra: Optional[dict[str, Any]] = None) -> str:
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "type": "access",
        "jti": secrets.token_hex(12),
        "iat": now,
        "exp": expire,
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def create_refresh_token(subject: str, role: str) -> str:
    now = datetime.now(timezone.utc)
    expire = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "type": "refresh",
        "jti": secrets.token_hex(16),
        "iat": now,
        "exp": expire,
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str) -> dict[str, Any]:
    return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])


def generate_secure_token(nbytes: int = 24) -> str:
    return secrets.token_urlsafe(nbytes)
