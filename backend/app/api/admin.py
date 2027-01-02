"""Administration API: Users, RBAC, Audit Logs, System Settings & Diagnostics."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.deps import ROLE_PERMISSIONS, record_audit_log, require_permission
from app.core.security import hash_password
from app.db.session import get_db
from app.models.entities import AuditLog, Role, SystemSetting, User
from app.schemas.api import SystemSettingUpdateRequest, UserCreateRequest, UserUpdateRequest
from app.services.cv.detector import YOLOVehicleDetector

router = APIRouter(prefix="/api/admin", tags=["Administration"])


def _serialize_user(u: User) -> dict:
    rname = u.role.name if u.role else "viewer"
    return {
        "id": u.id,
        "username": u.username,
        "email": u.email,
        "full_name": u.full_name,
        "role": rname,
        "role_display": u.role.display_name if u.role else rname,
        "is_active": u.is_active,
        "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
        "created_at": u.created_at.isoformat(),
    }


@router.get("/users")
def list_users(
    db: Session = Depends(get_db),
    _user: User = Depends(require_permission("users_manage")),
):
    users = db.query(User).options(joinedload(User.role)).order_by(User.id.asc()).all()
    roles = db.query(Role).order_by(Role.id.asc()).all()
    return {
        "users": [_serialize_user(u) for u in users],
        "roles": [
            {
                "name": r.name,
                "display_name": r.display_name,
                "description": r.description,
                "permissions": sorted(ROLE_PERMISSIONS.get(r.name, set())),
            }
            for r in roles
        ],
    }


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_permission("users_manage")),
):
    if db.query(User).filter((User.username == payload.username.strip()) | (User.email == payload.email.strip())).first():
        raise HTTPException(status_code=409, detail="Username or email already exists")
    role = db.query(Role).filter(Role.name == payload.role_name).first()
    if not role:
        raise HTTPException(status_code=400, detail="Unknown role")
    u = User(
        username=payload.username.strip(),
        email=payload.email.strip(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role_id=role.id,
        is_active=True,
    )
    db.add(u)
    db.flush()
    record_audit_log(
        db,
        action="user_created",
        user=admin,
        resource_type="user",
        resource_id=u.username,
        ip_address=request.client.host if request.client else "",
        details={"role": payload.role_name},
    )
    db.commit()
    db.refresh(u)
    u.role = role
    return _serialize_user(u)


@router.put("/users/{user_id}")
def update_user(
    user_id: int,
    payload: UserUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_permission("users_manage")),
):
    u = db.query(User).options(joinedload(User.role)).filter(User.id == user_id).first()
    if not u:
        raise HTTPException(status_code=404, detail="User not found")
    if payload.full_name is not None:
        u.full_name = payload.full_name.strip()
    if payload.is_active is not None:
        if u.id == admin.id and not payload.is_active:
            raise HTTPException(status_code=400, detail="Cannot deactivate your own active account")
        u.is_active = payload.is_active
    if payload.role_name is not None:
        role = db.query(Role).filter(Role.name == payload.role_name).first()
        if role:
            u.role_id = role.id
            u.role = role
    if payload.password:
        u.password_hash = hash_password(payload.password)

    record_audit_log(
        db,
        action="user_updated",
        user=admin,
        resource_type="user",
        resource_id=u.username,
        ip_address=request.client.host if request.client else "",
        details={"updated_fields": sorted(payload.model_dump(exclude_none=True, exclude={"password"}).keys())},
    )
    db.commit()
    return _serialize_user(u)


@router.get("/audit-logs")
def get_audit_logs(
    action: str | None = None,
    limit: int = 100,
    db: Session = Depends(get_db),
    _user: User = Depends(require_permission("users_manage")),
):
    q = db.query(AuditLog).order_by(AuditLog.occurred_at.desc())
    if action:
        q = q.filter(AuditLog.action.contains(action))
    rows = q.limit(min(300, max(1, limit))).all()
    return {
        "logs": [
            {
                "id": r.id,
                "username": r.username,
                "role_name": r.role_name,
                "action": r.action,
                "resource_type": r.resource_type,
                "resource_id": r.resource_id,
                "ip_address": r.ip_address,
                "details": r.details,
                "occurred_at": r.occurred_at.isoformat(),
            }
            for r in rows
        ]
    }


@router.get("/settings")
def get_system_settings(
    db: Session = Depends(get_db),
    _user: User = Depends(require_permission("view")),
):
    settings = get_settings()
    rows = db.query(SystemSetting).order_by(SystemSetting.key.asc()).all()
    detector_diag = YOLOVehicleDetector().get_diagnostics()
    return {
        "settings": [
            {
                "key": r.key,
                "value": r.value,
                "description": r.description,
                "updated_by": r.updated_by,
                "updated_at": r.updated_at.isoformat() if r.updated_at else None,
            }
            for r in rows
        ],
        "runtime": {
            "app_name": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "environment": settings.ENVIRONMENT,
            "operation_mode": settings.OPERATION_MODE,
            "physical_controller_enabled": settings.ENABLE_PHYSICAL_CONTROLLER,
            "database_backend": "PostgreSQL" if "postgres" in settings.DATABASE_URL else "SQLite (local dev)",
            "redis_configured": bool(settings.REDIS_URL),
            "credential_encryption": "Fernet AES-128-CBC + HMAC-SHA256",
            "privacy_policy": "Aggregate traffic analytics only. No facial recognition or PII retention.",
            "cv_diagnostics": detector_diag,
        },
    }


@router.put("/settings/{key}")
def update_system_setting(
    key: str,
    payload: SystemSettingUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_permission("settings_manage")),
):
    row = db.query(SystemSetting).filter(SystemSetting.key == key).first()
    if not row:
        row = SystemSetting(
            key=key,
            value=payload.value,
            description=payload.description or "",
            updated_by=admin.username,
        )
        db.add(row)
    else:
        # Safety: never allow turning on physical controller hardware purely from UI settings API
        clean_val = dict(payload.value)
        if key == "signal_safety_defaults" and clean_val.get("physical_controller_enabled") is True:
            clean_val["physical_controller_enabled"] = False
        row.value = clean_val
        if payload.description is not None:
            row.description = payload.description
        row.updated_by = admin.username

    record_audit_log(
        db,
        action="system_setting_updated",
        user=admin,
        resource_type="setting",
        resource_id=key,
        ip_address=request.client.host if request.client else "",
        details={"value": row.value},
    )
    db.commit()
    return {"status": "updated", "key": key, "value": row.value}
