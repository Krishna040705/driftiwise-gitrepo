from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, status
import jwt
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_client_ip, get_current_user
from app.core.security import (
    ROLE_LABELS,
    UserRole,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.db.base import get_db
from app.models.entities import RevokedToken, User
from app.schemas.api import LoginRequest, PasswordResetRequest, RefreshRequest, TokenResponse
from app.services.audit import record_audit_event

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _serialize_user(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "role_label": ROLE_LABELS.get(UserRole(user.role), user.role)
        if user.role in [r.value for r in UserRole]
        else user.role,
        "department": user.department,
        "is_active": user.is_active,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        "created_at": user.created_at.isoformat(),
    }


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email.lower().strip()).first()
    if not user or not verify_password(payload.password, user.password_hash):
        record_audit_event(
            db,
            actor_email=payload.email,
            action="auth.login_failed",
            target_type="user",
            details={"reason": "invalid_credentials"},
            ip_address=get_client_ip(request),
            commit=True,
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is disabled")

    user.last_login_at = datetime.now(timezone.utc)
    access = create_access_token(user.id, user.role)
    refresh = create_refresh_token(user.id, user.role)

    record_audit_event(
        db,
        actor=user,
        action="auth.login_success",
        target_type="user",
        target_id=user.id,
        ip_address=get_client_ip(request),
    )
    db.commit()

    return TokenResponse(
        access_token=access,
        refresh_token=refresh,
        expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        user=_serialize_user(user),
    )


@router.post("/refresh", response_model=TokenResponse)
def refresh_token(payload: RefreshRequest, db: Session = Depends(get_db)):
    try:
        decoded = decode_token(payload.refresh_token)
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired refresh token")

    if decoded.get("type") != "refresh":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token type")

    jti = decoded.get("jti")
    if jti and db.query(RevokedToken).filter(RevokedToken.jti == jti).first():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token has been revoked")

    user = db.query(User).filter(User.id == decoded.get("sub")).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User unavailable")

    access = create_access_token(user.id, user.role)
    new_refresh = create_refresh_token(user.id, user.role)
    return TokenResponse(
        access_token=access,
        refresh_token=new_refresh,
        expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        user=_serialize_user(user),
    )


@router.post("/logout")
def logout(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header.split(" ", 1)[1].strip()
        try:
            decoded = decode_token(token)
            jti = decoded.get("jti")
            exp = decoded.get("exp")
            if jti:
                exp_dt = datetime.fromtimestamp(exp, tz=timezone.utc) if exp else datetime.now(timezone.utc)
                if not db.query(RevokedToken).filter(RevokedToken.jti == jti).first():
                    db.add(RevokedToken(jti=jti, user_id=current_user.id, expires_at=exp_dt))
        except Exception:
            pass

    record_audit_event(
        db,
        actor=current_user,
        action="auth.logout",
        target_type="user",
        target_id=current_user.id,
        ip_address=get_client_ip(request),
    )
    db.commit()
    return {"status": "logged_out"}


@router.get("/me")
def get_me(current_user: User = Depends(get_current_user)):
    return _serialize_user(current_user)


@router.post("/reset-password")
def reset_own_password(
    payload: PasswordResetRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
    current_user.password_hash = hash_password(payload.new_password)
    record_audit_event(
        db,
        actor=current_user,
        action="auth.password_changed",
        target_type="user",
        target_id=current_user.id,
    )
    db.commit()
    return {"status": "password_updated"}
