"""Multi-Intersection Management REST API."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.deps import record_audit_log, require_permission
from app.db.session import get_db
from app.models.entities import (
    Camera,
    Intersection,
    Road,
    SignalController,
    SignalPhase,
    TrafficDensityRecord,
    User,
)
from app.schemas.api import IntersectionCreateRequest

router = APIRouter(prefix="/api/intersections", tags=["Intersections"])


def _serialize_intersection(db: Session, inter: Intersection) -> dict:
    roads = db.query(Road).filter(Road.intersection_id == inter.id).all()
    densities = {
        d.road_direction: d
        for d in db.query(TrafficDensityRecord).filter(TrafficDensityRecord.intersection_id == inter.id).all()
    }
    cameras = db.query(Camera).filter(Camera.intersection_id == inter.id).all()
    ctrl = db.query(SignalController).filter(SignalController.intersection_id == inter.id).first()

    road_list = []
    worst_score = 0.0
    total_veh = 0
    for r in sorted(roads, key=lambda x: x.direction):
        d = densities.get(r.direction)
        score = d.congestion_score if d else 0.0
        veh = d.total_vehicles if d else 0
        worst_score = max(worst_score, score)
        total_veh += veh
        road_list.append(
            {
                "id": r.id,
                "name": r.name,
                "direction": r.direction,
                "effective_width_m": r.effective_width_m,
                "nominal_lanes": r.nominal_lanes,
                "detection_zone_length_m": r.detection_zone_length_m,
                "min_green_sec": r.min_green_sec,
                "max_green_sec": r.max_green_sec,
                "pixels_per_meter": r.pixels_per_meter,
                "total_vehicles": veh,
                "pcu_total": d.pcu_total if d else 0.0,
                "occupancy_pct": d.occupancy_pct if d else 0.0,
                "queue_length_m": d.queue_length_m if d else 0.0,
                "arrival_rate_per_min": d.arrival_rate_per_min if d else 0.0,
                "flow_rate_pcu_hr": d.flow_rate_pcu_hr if d else 0.0,
                "avg_speed_kmph": d.avg_speed_kmph if d else None,
                "estimated_wait_sec": d.estimated_wait_sec if d else 0.0,
                "congestion_score": score,
                "congestion_level": d.congestion_level if d else "LOW",
                "demand_trend": d.demand_trend if d else "stable",
                "category_breakdown": d.category_breakdown if d else {},
                "emergency_vehicle_present": d.emergency_vehicle_present if d else False,
            }
        )

    avg_score = round(sum(r["congestion_score"] for r in road_list) / max(1, len(road_list)), 1)
    overall_level = (
        "SEVERE" if worst_score >= 80 else "HIGH" if worst_score >= 58 else "MODERATE" if worst_score >= 30 else "LOW"
    )

    return {
        "id": inter.id,
        "code": inter.code,
        "name": inter.name,
        "city": inter.city,
        "zone": inter.zone,
        "latitude": inter.latitude,
        "longitude": inter.longitude,
        "junction_type": inter.junction_type,
        "is_active": inter.is_active,
        "data_mode": inter.data_mode,
        "notes": inter.notes,
        "total_vehicles": total_veh,
        "avg_congestion_score": avg_score,
        "peak_congestion_score": round(worst_score, 1),
        "congestion_level": overall_level,
        "camera_count": len(cameras),
        "connected_cameras": sum(1 for c in cameras if c.connection_status in {"connected", "demo_active"}),
        "controller": {
            "id": ctrl.id,
            "controller_code": ctrl.controller_code,
            "protocol": ctrl.protocol,
            "control_mode": ctrl.control_mode,
            "physical_enabled": ctrl.physical_enabled,
            "comm_status": ctrl.comm_status,
            "active_phase_code": ctrl.active_phase_code,
            "active_road_direction": ctrl.active_road_direction,
            "signal_color": ctrl.signal_color,
            "remaining_sec": ctrl.remaining_sec,
            "allocated_green_sec": ctrl.allocated_green_sec,
            "recommended_phase_code": ctrl.recommended_phase_code,
            "recommended_green_sec": ctrl.recommended_green_sec,
            "next_phase_code": ctrl.next_phase_code,
            "last_command_at": ctrl.last_command_at.isoformat() if ctrl.last_command_at else None,
            "last_ack_at": ctrl.last_ack_at.isoformat() if ctrl.last_ack_at else None,
            "total_adjustments_today": ctrl.total_adjustments_today,
            "fallback_reason": ctrl.fallback_reason,
        }
        if ctrl
        else None,
        "roads": road_list,
    }


@router.get("")
def list_intersections(
    db: Session = Depends(get_db),
    _user: User = Depends(require_permission("view")),
):
    items = db.query(Intersection).order_by(Intersection.id.asc()).all()
    return {"intersections": [_serialize_intersection(db, i) for i in items]}


@router.get("/{intersection_id}")
def get_intersection(
    intersection_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(require_permission("view")),
):
    inter = db.query(Intersection).filter(Intersection.id == intersection_id).first()
    if not inter:
        raise HTTPException(status_code=404, detail="Intersection not found")
    return _serialize_intersection(db, inter)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_intersection(
    payload: IntersectionCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("intersections_manage")),
):
    if db.query(Intersection).filter(Intersection.code == payload.code.strip().upper()).first():
        raise HTTPException(status_code=409, detail="Intersection code already exists")

    inter = Intersection(
        code=payload.code.strip().upper(),
        name=payload.name.strip(),
        city=payload.city.strip(),
        zone=payload.zone.strip(),
        latitude=payload.latitude,
        longitude=payload.longitude,
        junction_type=payload.junction_type,
        data_mode=payload.data_mode,
        notes=payload.notes,
        is_active=True,
    )
    db.add(inter)
    db.flush()

    roads_to_add = payload.roads or []
    dirs = [r.direction for r in roads_to_add] or ["N", "S", "E", "W"]
    if not roads_to_add:
        for d in dirs:
            db.add(Road(intersection_id=inter.id, name=f"{d} Approach Road", direction=d))
    else:
        for r in roads_to_add:
            db.add(
                Road(
                    intersection_id=inter.id,
                    name=r.name,
                    direction=r.direction,
                    effective_width_m=r.effective_width_m,
                    nominal_lanes=r.nominal_lanes,
                    detection_zone_length_m=r.detection_zone_length_m,
                    min_green_sec=r.min_green_sec,
                    max_green_sec=r.max_green_sec,
                    pixels_per_meter=r.pixels_per_meter,
                )
            )
    db.flush()

    for d in dirs:
        db.add(
            TrafficDensityRecord(
                intersection_id=inter.id,
                road_direction=d,
                data_mode=payload.data_mode,
                congestion_level="LOW",
            )
        )

    ctrl = SignalController(
        controller_code=f"CTRL-{inter.code}",
        intersection_id=inter.id,
        protocol="simulated",
        endpoint_masked="internal://simulator",
        physical_enabled=False,
        comm_status="simulated_online",
        active_phase_code=f"{dirs[0]}_GREEN",
        active_road_direction=dirs[0],
        next_phase_code=f"{dirs[1 % len(dirs)]}_GREEN",
    )
    db.add(ctrl)
    db.flush()

    for idx, d in enumerate(dirs):
        pcode = f"{d}_GREEN"
        db.add(
            SignalPhase(
                controller_id=ctrl.id,
                phase_code=pcode,
                road_directions=[d],
                conflicts_with=[f"{od}_GREEN" for od in dirs if od != d],
                sequence_order=idx,
            )
        )

    record_audit_log(
        db,
        action="intersection_created",
        user=user,
        resource_type="intersection",
        resource_id=inter.code,
        ip_address=request.client.host if request.client else "",
        details={"name": inter.name, "data_mode": inter.data_mode},
    )
    db.commit()
    return _serialize_intersection(db, inter)


@router.delete("/{intersection_id}")
def delete_intersection(
    intersection_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("intersections_manage")),
):
    inter = db.query(Intersection).filter(Intersection.id == intersection_id).first()
    if not inter:
        raise HTTPException(status_code=404, detail="Intersection not found")
    code = inter.code
    db.delete(inter)
    record_audit_log(
        db,
        action="intersection_deleted",
        user=user,
        resource_type="intersection",
        resource_id=code,
        ip_address=request.client.host if request.client else "",
    )
    db.commit()
    return {"status": "deleted", "code": code}
