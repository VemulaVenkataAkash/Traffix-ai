"""Intelligent Alert Creation & Deduplication Service."""

from datetime import datetime, timedelta, timezone
import secrets
from typing import Optional

from sqlalchemy.orm import Session

from app.models.entities import CongestionAlert


def emit_alert(
    db: Session,
    *,
    intersection_id: Optional[int],
    road_direction: str,
    category: str,
    severity: str,
    title: str,
    description: str,
    data_mode: str = "demo",
    dedup_minutes: int = 15,
) -> Optional[CongestionAlert]:
    """Create a congestion/health alert while avoiding duplicate spam within dedup window."""
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=dedup_minutes)
    existing = (
        db.query(CongestionAlert)
        .filter(
            CongestionAlert.intersection_id == intersection_id,
            CongestionAlert.road_direction == road_direction,
            CongestionAlert.category == category,
            CongestionAlert.status == "active",
            CongestionAlert.created_at >= cutoff,
        )
        .first()
    )
    if existing:
        return None

    alert = CongestionAlert(
        alert_code=f"ALT-{secrets.token_hex(3).upper()}",
        intersection_id=intersection_id,
        road_direction=road_direction,
        category=category,
        severity=severity,
        title=title,
        description=description,
        status="active",
        data_mode=data_mode,
        created_at=datetime.now(timezone.utc),
    )
    db.add(alert)
    db.flush()
    return alert
