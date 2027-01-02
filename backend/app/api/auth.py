"""Authentication endpoints: login, current user profile, logout audit."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.deps import ROLE_PERMISSIONS, get_current_user, record_audit_log
from app.core.security import create_access_token, verify_password
from app.db.session import get_db
from app.models.entities import User
from app.schemas.api import LoginRequest

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _serialize_user(user: User) -> dict:
    role_name = user.role.name if user.role else "viewer"
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "full_name": user.full_name,
        "role": role_name,
        "role_display": user.role.display_name if user.role else role_name,
        "permissions": sorted(ROLE_PERMISSIONS.get(role_name, set())),
        "is_active": user.is_active,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
    }


@router.post("/login")
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    user = (
        db.query(User)
        .options(joinedload(User.role))
        .filter(User.username == payload.username.strip())
        .first()
    )
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        record_audit_log(
            db,
            action="auth_login_failed",
            username=payload.username.strip(),
            resource_type="auth",
            ip_address=request.client.host if request.client else "",
            details={"reason": "invalid_credentials"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    user.last_login_at = datetime.now(timezone.utc)
    token = create_access_token({"sub": str(user.id), "role": user.role.name, "username": user.username})
    record_audit_log(
        db,
        action="auth_login_success",
        user=user,
        resource_type="auth",
        resource_id=str(user.id),
        ip_address=request.client.host if request.client else "",
    )
    db.commit()

    settings = get_settings()
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in_minutes": settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        "user": _serialize_user(user),
    }


@router.get("/me")
def get_me(user: User = Depends(get_current_user)):
    settings = get_settings()
    return {
        "user": _serialize_user(user),
        "system": {
            "app_name": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "operation_mode": settings.OPERATION_MODE,
            "physical_controller_enabled": settings.ENABLE_PHYSICAL_CONTROLLER,
        },
    }


@router.post("/logout")
def logout(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    record_audit_log(
        db,
        action="auth_logout",
        user=user,
        resource_type="auth",
        resource_id=str(user.id),
        ip_address=request.client.host if request.client else "",
    )
    db.commit()
    return {"status": "ok"}
