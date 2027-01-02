"""FastAPI dependency helpers for authentication, RBAC, and audit logging."""

from collections import defaultdict
from datetime import datetime, timezone
import time
from typing import Callable, Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.entities import AuditLog, User

bearer_scheme = HTTPBearer(auto_error=False)

# Role permission hierarchy
ROLE_PERMISSIONS: dict[str, set[str]] = {
    "super_admin": {
        "view",
        "analytics",
        "reports_export",
        "alerts_manage",
        "signal_control",
        "cameras_manage",
        "intersections_manage",
        "users_manage",
        "settings_manage",
        "models_manage",
    },
    "traffic_operator": {
        "view",
        "analytics",
        "reports_export",
        "alerts_manage",
        "signal_control",
        "cameras_manage",
    },
    "analyst": {
        "view",
        "analytics",
        "reports_export",
    },
    "viewer": {
        "view",
    },
}

# Lightweight in-memory sliding-window rate limiter (use Redis in multi-replica deployments)
_rate_buckets: dict[str, list[float]] = defaultdict(list)


def check_rate_limit(request: Request) -> None:
    settings = get_settings()
    if settings.ENVIRONMENT == "test":
        return
    client_ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    window = 60.0
    bucket = _rate_buckets[client_ip]
    cutoff = now - window
    while bucket and bucket[0] < cutoff:
        bucket.pop(0)
    if len(bucket) >= settings.RATE_LIMIT_REQUESTS_PER_MINUTE:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please retry shortly.",
        )
    bucket.append(now)


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_access_token(credentials.credentials)
    if not payload or "sub" not in payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        user_id = int(payload["sub"])
    except (TypeError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token subject")

    user = (
        db.query(User)
        .options(joinedload(User.role))
        .filter(User.id == user_id, User.is_active.is_(True))
        .first()
    )
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive")
    return user


def require_permission(permission: str) -> Callable:
    def _checker(user: User = Depends(get_current_user)) -> User:
        role_name = user.role.name if user.role else "viewer"
        perms = ROLE_PERMISSIONS.get(role_name, set())
        if permission not in perms:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{role_name}' lacks permission '{permission}'",
            )
        return user

    return _checker


def require_roles(*roles: str) -> Callable:
    allowed = set(roles)

    def _checker(user: User = Depends(get_current_user)) -> User:
        role_name = user.role.name if user.role else ""
        if role_name not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires one of roles: {', '.join(sorted(allowed))}",
            )
        return user

    return _checker


def record_audit_log(
    db: Session,
    *,
    action: str,
    user: Optional[User] = None,
    username: Optional[str] = None,
    role_name: Optional[str] = None,
    resource_type: str = "",
    resource_id: str = "",
    ip_address: str = "",
    details: Optional[dict] = None,
) -> AuditLog:
    entry = AuditLog(
        user_id=user.id if user else None,
        username=user.username if user else (username or "system"),
        role_name=(user.role.name if user and user.role else (role_name or "system")),
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id),
        ip_address=ip_address,
        details=details or {},
        occurred_at=datetime.now(timezone.utc),
    )
    db.add(entry)
    return entry
