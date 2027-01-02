"""Dashboard Overview & Real-time Summary endpoints backed strictly by DB rows."""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.deps import require_permission
from app.db.session import get_db
from app.models.entities import (
    Camera,
    CongestionAlert,
    Intersection,
    SignalController,
    TrafficDensityRecord,
    TrafficObservation,
    User,
)
from app.services.cv.indian_classes import VEHICLE_CLASS_KEYS
from app.services.ws_manager import ws_manager

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])


@router.get("/overview")
def get_dashboard_overview(
    db: Session = Depends(get_db),
    _user: User = Depends(require_permission("view")),
):
    settings = get_settings()
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    # Actual DB aggregates — zero hardcoded counters
    total_vehicles_today = (
        db.query(func.coalesce(func.sum(TrafficObservation.total_vehicles), 0))
        .filter(TrafficObservation.observed_at >= today_start)
        .scalar()
        or 0
    )

    total_cameras = db.query(Camera).count()
    active_cameras = (
        db.query(Camera)
        .filter(Camera.connection_status.in_(["connected", "demo_active"]))
        .count()
    )
    active_intersections = db.query(Intersection).filter(Intersection.is_active.is_(True)).count()

    density_rows = db.query(TrafficDensityRecord).all()
    congested_roads = sum(1 for r in density_rows if r.congestion_level in {"HIGH", "SEVERE"})
    severe_roads = sum(1 for r in density_rows if r.congestion_level == "SEVERE")
    avg_wait_sec = round(
        sum(r.estimated_wait_sec for r in density_rows) / max(1, len(density_rows)), 1
    )

    controllers = db.query(SignalController).all()
    total_signal_adjustments = sum(c.total_adjustments_today for c in controllers)
    fallback_controllers = sum(1 for c in controllers if c.control_mode == "fixed_fallback")
    active_alerts = db.query(CongestionAlert).filter(CongestionAlert.status == "active").count()

    # Recent 6-hour time series for live volume chart (grouped into 15-min buckets)
    six_h_ago = now - timedelta(hours=6)
    recent_obs = (
        db.query(TrafficObservation)
        .filter(TrafficObservation.observed_at >= six_h_ago)
        .order_by(TrafficObservation.observed_at.asc())
        .all()
    )
    buckets: dict[str, dict] = {}
    cat_mix = {k: 0 for k in VEHICLE_CLASS_KEYS}
    road_totals: dict[str, dict] = {}

    for o in recent_obs:
        ts = o.observed_at
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        ist = ts + timedelta(hours=5, minutes=30)
        minute_bin = (ist.minute // 15) * 15
        key = f"{ist.hour:02d}:{minute_bin:02d}"
        b = buckets.setdefault(
            key, {"time": key, "vehicles": 0, "pcu": 0.0, "cong_sum": 0.0, "count": 0}
        )
        b["vehicles"] += int(o.total_vehicles)
        b["pcu"] += float(o.pcu_total)
        b["cong_sum"] += float(o.congestion_score)
        b["count"] += 1

        cat_mix["motorcycle"] += int(o.motorcycle_count)
        cat_mix["scooter"] += int(o.scooter_count)
        cat_mix["car"] += int(o.car_count)
        cat_mix["auto_rickshaw"] += int(o.auto_rickshaw_count)
        cat_mix["bus"] += int(o.bus_count)
        cat_mix["truck"] += int(o.truck_count)
        cat_mix["bicycle"] += int(o.bicycle_count)
        cat_mix["pedestrian"] += int(o.pedestrian_count)

    for r in density_rows:
        rd = road_totals.setdefault(
            r.road_direction, {"direction": r.road_direction, "vehicles": 0, "pcu": 0.0, "cong_sum": 0.0, "count": 0}
        )
        rd["vehicles"] += int(r.total_vehicles)
        rd["pcu"] += float(r.pcu_total)
        rd["cong_sum"] += float(r.congestion_score)
        rd["count"] += 1

    volume_series = [
        {
            "time": b["time"],
            "vehicles": b["vehicles"],
            "pcu": round(b["pcu"], 1),
            "avg_congestion": round(b["cong_sum"] / max(1, b["count"]), 1),
        }
        for b in list(buckets.values())[-24:]
    ]

    signal_allocation = [
        {
            "intersection_id": c.intersection_id,
            "controller_code": c.controller_code,
            "active_road": c.active_road_direction,
            "allocated_green_sec": c.allocated_green_sec,
            "recommended_green_sec": c.recommended_green_sec,
            "control_mode": c.control_mode,
        }
        for c in controllers
    ]

    return {
        "operation_mode": settings.OPERATION_MODE,
        "physical_controller_enabled": settings.ENABLE_PHYSICAL_CONTROLLER,
        "system_status": "degraded" if fallback_controllers > 0 else "operational",
        "ws_clients": ws_manager.active_count,
        "kpis": {
            "total_vehicles_today": int(total_vehicles_today),
            "active_cameras": active_cameras,
            "total_cameras": total_cameras,
            "active_intersections": active_intersections,
            "congested_roads": congested_roads,
            "severe_roads": severe_roads,
            "avg_wait_time_sec": avg_wait_sec,
            "total_signal_adjustments": total_signal_adjustments,
            "active_alerts": active_alerts,
        },
        "volume_series": volume_series,
        "vehicle_distribution": [{"category": k, "count": v} for k, v in cat_mix.items()],
        "road_comparison": [
            {
                "direction": rd["direction"],
                "vehicles": rd["vehicles"],
                "pcu": round(rd["pcu"], 1),
                "avg_congestion": round(rd["cong_sum"] / max(1, rd["count"]), 1),
            }
            for rd in sorted(road_totals.values(), key=lambda x: x["direction"])
        ],
        "signal_allocation": signal_allocation,
        "updated_at": now.isoformat(),
    }
