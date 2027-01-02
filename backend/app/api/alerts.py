"""Congestion & System Health Alerts REST API."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.deps import record_audit_log, require_permission
from app.db.session import get_db
from app.models.entities import CongestionAlert, Intersection, User
from app.schemas.api import AlertActionRequest

router = APIRouter(prefix="/api/alerts", tags=["Alerts"])


def _serialize_alert(a: CongestionAlert, int_names: dict[int, str]) -> dict:
    return {
        "id": a.id,
        "alert_code": a.alert_code,
        "intersection_id": a.intersection_id,
        "intersection_name": int_names.get(a.intersection_id, "Network") if a.intersection_id else "Network",
        "road_direction": a.road_direction,
        "category": a.category,
        "severity": a.severity,
        "title": a.title,
        "description": a.description,
        "status": a.status,
        "acknowledged_by": a.acknowledged_by,
        "resolved_by": a.resolved_by,
        "resolution_notes": a.resolution_notes,
        "data_mode": a.data_mode,
        "created_at": a.created_at.isoformat(),
        "resolved_at": a.resolved_at.isoformat() if a.resolved_at else None,
    }


@router.get("")
def list_alerts(
    status: str | None = None,
    severity: str | None = None,
    category: str | None = None,
    limit: int = 80,
    db: Session = Depends(get_db),
    _user: User = Depends(require_permission("view")),
):
    q = db.query(CongestionAlert).order_by(CongestionAlert.created_at.desc())
    if status and status != "all":
        q = q.filter(CongestionAlert.status == status)
    if severity and severity != "all":
        q = q.filter(CongestionAlert.severity == severity)
    if category and category != "all":
        q = q.filter(CongestionAlert.category == category)
    rows = q.limit(min(250, max(1, limit))).all()
    int_names = {i.id: i.name for i in db.query(Intersection).all()}
    return {
        "alerts": [_serialize_alert(a, int_names) for a in rows],
        "counts": {
            "active": db.query(CongestionAlert).filter(CongestionAlert.status == "active").count(),
            "acknowledged": db.query(CongestionAlert).filter(CongestionAlert.status == "acknowledged").count(),
            "resolved": db.query(CongestionAlert).filter(CongestionAlert.status == "resolved").count(),
        },
    }


@router.post("/{alert_id}/acknowledge")
def acknowledge_alert(
    alert_id: int,
    payload: AlertActionRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("alerts_manage")),
):
    alert = db.query(CongestionAlert).filter(CongestionAlert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    alert.status = "acknowledged"
    alert.acknowledged_by = user.username
    if payload.notes:
        alert.resolution_notes = payload.notes
    record_audit_log(
        db,
        action="alert_acknowledged",
        user=user,
        resource_type="alert",
        resource_id=alert.alert_code,
        ip_address=request.client.host if request.client else "",
    )
    db.commit()
    return {"status": "acknowledged", "alert_code": alert.alert_code}


@router.post("/{alert_id}/resolve")
def resolve_alert(
    alert_id: int,
    payload: AlertActionRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("alerts_manage")),
):
    alert = db.query(CongestionAlert).filter(CongestionAlert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    alert.status = "resolved"
    alert.resolved_by = user.username
    alert.resolved_at = datetime.now(timezone.utc)
    if payload.notes:
        alert.resolution_notes = payload.notes
    record_audit_log(
        db,
        action="alert_resolved",
        user=user,
        resource_type="alert",
        resource_id=alert.alert_code,
        ip_address=request.client.host if request.client else "",
        details={"notes": payload.notes},
    )
    db.commit()
    return {"status": "resolved", "alert_code": alert.alert_code}
