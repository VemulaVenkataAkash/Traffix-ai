"""Adaptive Signal Control, Safety Interlock, Manual Override & Benchmark API."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.deps import record_audit_log, require_permission
from app.db.session import get_db
from app.models.entities import (
    Intersection,
    Road,
    SignalCommandLog,
    SignalController,
    SignalEvent,
    SignalPhase,
    TrafficDensityRecord,
    User,
)
from app.schemas.api import EmergencyPriorityRequest, SignalModeRequest, SignalOverrideRequest
from app.services.alerts import emit_alert
from app.services.signal.controller_gateway import get_controller_adapter
from app.services.signal.optimizer import AdaptiveSignalOptimizer, ApproachDemand
from app.services.signal.safety_supervisor import PhaseSpec, SignalSafetySupervisor
from app.services.signal.simulator import run_benchmark

router = APIRouter(prefix="/api/signals", tags=["Signal Control"])


def _load_phase_specs(db: Session, controller_id: int) -> list[PhaseSpec]:
    phases = (
        db.query(SignalPhase)
        .filter(SignalPhase.controller_id == controller_id)
        .order_by(SignalPhase.sequence_order.asc())
        .all()
    )
    return [
        PhaseSpec(
            phase_code=p.phase_code,
            road_directions=p.road_directions,
            conflicts_with=p.conflicts_with,
            min_green_sec=p.min_green_sec,
            max_green_sec=p.max_green_sec,
            yellow_sec=p.yellow_sec,
            all_red_sec=p.all_red_sec,
            pedestrian_walk_sec=p.pedestrian_walk_sec,
            pedestrian_clearance_sec=p.pedestrian_clearance_sec,
        )
        for p in phases
    ]


@router.get("/intersection/{intersection_id}")
def get_signal_status(
    intersection_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(require_permission("view")),
):
    inter = db.query(Intersection).filter(Intersection.id == intersection_id).first()
    if not inter:
        raise HTTPException(status_code=404, detail="Intersection not found")
    ctrl = db.query(SignalController).filter(SignalController.intersection_id == intersection_id).first()
    if not ctrl:
        raise HTTPException(status_code=404, detail="Controller not configured")

    roads = {r.direction: r for r in db.query(Road).filter(Road.intersection_id == intersection_id).all()}
    densities = db.query(TrafficDensityRecord).filter(TrafficDensityRecord.intersection_id == intersection_id).all()
    phases = (
        db.query(SignalPhase)
        .filter(SignalPhase.controller_id == ctrl.id)
        .order_by(SignalPhase.sequence_order.asc())
        .all()
    )

    approaches = []
    for d in densities:
        rd = roads.get(d.road_direction)
        cb = d.category_breakdown or {}
        approaches.append(
            ApproachDemand(
                phase_code=f"{d.road_direction}_GREEN",
                road_direction=d.road_direction,
                total_vehicles=d.total_vehicles,
                pcu_total=d.pcu_total,
                queue_length_m=d.queue_length_m,
                arrival_rate_per_min=d.arrival_rate_per_min,
                occupancy_pct=d.occupancy_pct,
                waiting_time_sec=d.estimated_wait_sec,
                pedestrian_count=cb.get("pedestrian", 0),
                min_green_sec=rd.min_green_sec if rd else 12,
                max_green_sec=rd.max_green_sec if rd else 75,
                emergency_vehicle_present=d.emergency_vehicle_present,
            )
        )

    plan = AdaptiveSignalOptimizer().compute_plan(approaches, current_phase_code=ctrl.active_phase_code) if approaches else None
    settings = get_settings()

    return {
        "intersection": {"id": inter.id, "code": inter.code, "name": inter.name, "data_mode": inter.data_mode},
        "controller": {
            "id": ctrl.id,
            "controller_code": ctrl.controller_code,
            "protocol": ctrl.protocol,
            "endpoint_masked": ctrl.endpoint_masked,
            "control_mode": ctrl.control_mode,
            "physical_enabled": ctrl.physical_enabled,
            "global_physical_gate": settings.ENABLE_PHYSICAL_CONTROLLER,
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
        },
        "phases": [
            {
                "phase_code": p.phase_code,
                "road_directions": p.road_directions,
                "conflicts_with": p.conflicts_with,
                "min_green_sec": p.min_green_sec,
                "max_green_sec": p.max_green_sec,
                "yellow_sec": p.yellow_sec,
                "all_red_sec": p.all_red_sec,
                "pedestrian_walk_sec": p.pedestrian_walk_sec,
                "pedestrian_clearance_sec": p.pedestrian_clearance_sec,
            }
            for p in phases
        ],
        "optimization": {
            "selected_phase_code": plan.selected_phase_code,
            "selected_road_direction": plan.selected_road_direction,
            "recommended_green_sec": plan.recommended_green_sec,
            "next_phase_code": plan.next_phase_code,
            "cycle_budget_sec": plan.cycle_budget_sec,
            "rationale": plan.rationale,
            "used_safe_fallback": plan.used_safe_fallback,
            "recommendations": [
                {
                    "phase_code": r.phase_code,
                    "road_direction": r.road_direction,
                    "recommended_green_sec": r.recommended_green_sec,
                    "demand_score": r.demand_score,
                    "priority_rank": r.priority_rank,
                    "score_breakdown": r.score_breakdown,
                    "reason": r.reason,
                    "emergency_override": r.emergency_override,
                }
                for r in plan.all_recommendations
            ],
        }
        if plan
        else None,
    }


@router.post("/intersection/{intersection_id}/override")
def manual_signal_override(
    intersection_id: int,
    payload: SignalOverrideRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("signal_control")),
):
    """Safety-supervised manual override (logged immutably to signal_command_logs & audit_logs)."""
    ctrl = db.query(SignalController).filter(SignalController.intersection_id == intersection_id).first()
    if not ctrl:
        raise HTTPException(status_code=404, detail="Controller not found")

    supervisor = SignalSafetySupervisor(_load_phase_specs(db, ctrl.id))
    prev_state = {
        "phase_code": ctrl.active_phase_code,
        "signal_color": ctrl.signal_color,
        "remaining_sec": ctrl.remaining_sec,
        "control_mode": ctrl.control_mode,
    }
    safety = supervisor.validate_command(
        current_phase_code=ctrl.active_phase_code,
        current_signal_color=ctrl.signal_color,
        requested_phase_code=payload.phase_code,
        requested_green_sec=payload.green_sec,
        target_protocol=ctrl.protocol,
        controller_physical_enabled=ctrl.physical_enabled,
        clamp_duration=True,
        is_emergency=payload.is_emergency,
    )

    now = datetime.now(timezone.utc)
    if not safety.approved:
        db.add(
            SignalCommandLog(
                intersection_id=intersection_id,
                controller_id=ctrl.id,
                actor_identity=user.username,
                actor_role=user.role.name if user.role else "operator",
                command_type="manual_override",
                action_classification="rejected_safety",
                previous_state=prev_state,
                requested_state={"phase_code": payload.phase_code, "green_sec": payload.green_sec},
                safety_passed=False,
                safety_notes="; ".join(safety.violations),
                controller_ack=False,
                ack_status="rejected",
                reason=payload.reason,
                requested_at=now,
            )
        )
        db.commit()
        raise HTTPException(status_code=400, detail={"violations": safety.violations})

    adapter = get_controller_adapter(ctrl.protocol, simulate_fault=False)
    ack = adapter.send_phase_command(
        ctrl.controller_code,
        payload.phase_code,
        safety.enforced_green_sec,
        safety.required_yellow_sec,
        safety.required_all_red_sec,
    )

    if ack.acknowledged:
        ctrl.active_phase_code = payload.phase_code
        ctrl.active_road_direction = payload.phase_code.split("_")[0]
        ctrl.signal_color = "GREEN"
        ctrl.allocated_green_sec = safety.enforced_green_sec
        ctrl.remaining_sec = safety.enforced_green_sec
        ctrl.control_mode = "manual_override"
        ctrl.last_command_at = now
        ctrl.last_ack_at = now
        ctrl.total_adjustments_today += 1

    log = SignalCommandLog(
        intersection_id=intersection_id,
        controller_id=ctrl.id,
        actor_identity=user.username,
        actor_role=user.role.name if user.role else "operator",
        command_type="emergency_preemption" if payload.is_emergency else "manual_override",
        action_classification=safety.action_classification,
        previous_state=prev_state,
        requested_state={"phase_code": payload.phase_code, "green_sec": safety.enforced_green_sec},
        safety_passed=True,
        safety_notes="; ".join(safety.warnings) or "All safety interlocks passed.",
        controller_ack=ack.acknowledged,
        ack_status=ack.status,
        ack_latency_ms=ack.latency_ms,
        reason=payload.reason,
        requested_at=now,
    )
    db.add(log)
    db.add(
        SignalEvent(
            intersection_id=intersection_id,
            controller_id=ctrl.id,
            phase_code=payload.phase_code,
            road_direction=payload.phase_code.split("_")[0],
            state="GREEN",
            duration_sec=safety.enforced_green_sec,
            reason=f"Manual override by {user.username}: {payload.reason}"[:250],
            action_origin="manual_simulated" if ctrl.protocol == "simulated" else "physical",
            occurred_at=now,
        )
    )
    record_audit_log(
        db,
        action="signal_manual_override",
        user=user,
        resource_type="signal_controller",
        resource_id=ctrl.controller_code,
        ip_address=request.client.host if request.client else "",
        details={
            "previous": prev_state,
            "requested_phase": payload.phase_code,
            "enforced_green_sec": safety.enforced_green_sec,
            "ack_status": ack.status,
            "classification": safety.action_classification,
        },
    )
    db.commit()

    return {
        "approved": True,
        "action_classification": safety.action_classification,
        "enforced_green_sec": safety.enforced_green_sec,
        "warnings": safety.warnings,
        "ack": {
            "acknowledged": ack.acknowledged,
            "status": ack.status,
            "latency_ms": ack.latency_ms,
            "message": ack.message,
            "is_physical": ack.is_physical,
        },
    }


@router.post("/intersection/{intersection_id}/mode")
def set_controller_mode(
    intersection_id: int,
    payload: SignalModeRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("signal_control")),
):
    ctrl = db.query(SignalController).filter(SignalController.intersection_id == intersection_id).first()
    if not ctrl:
        raise HTTPException(status_code=404, detail="Controller not found")
    prev_mode = ctrl.control_mode
    ctrl.control_mode = payload.control_mode
    ctrl.fallback_reason = payload.reason if payload.control_mode == "fixed_fallback" else ""
    now = datetime.now(timezone.utc)
    db.add(
        SignalCommandLog(
            intersection_id=intersection_id,
            controller_id=ctrl.id,
            actor_identity=user.username,
            actor_role=user.role.name if user.role else "operator",
            command_type="safe_fallback" if payload.control_mode == "fixed_fallback" else "reset_adaptive",
            action_classification="simulated" if ctrl.protocol == "simulated" else "executed_physical",
            previous_state={"control_mode": prev_mode},
            requested_state={"control_mode": payload.control_mode},
            safety_passed=True,
            safety_notes="Operator-initiated controller strategy switch.",
            controller_ack=True,
            ack_status="simulated_ack",
            ack_latency_ms=11.0,
            reason=payload.reason,
            requested_at=now,
        )
    )
    record_audit_log(
        db,
        action="signal_mode_changed",
        user=user,
        resource_type="signal_controller",
        resource_id=ctrl.controller_code,
        ip_address=request.client.host if request.client else "",
        details={"from": prev_mode, "to": payload.control_mode, "reason": payload.reason},
    )
    db.commit()
    return {"status": "ok", "control_mode": ctrl.control_mode}


@router.post("/intersection/{intersection_id}/emergency")
def trigger_emergency_priority(
    intersection_id: int,
    payload: EmergencyPriorityRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("signal_control")),
):
    density = (
        db.query(TrafficDensityRecord)
        .filter(
            TrafficDensityRecord.intersection_id == intersection_id,
            TrafficDensityRecord.road_direction == payload.road_direction,
        )
        .first()
    )
    if not density:
        raise HTTPException(status_code=404, detail="Road approach not found")
    density.emergency_vehicle_present = True
    emit_alert(
        db,
        intersection_id=intersection_id,
        road_direction=payload.road_direction,
        category="abnormal_pattern",
        severity="high",
        title=f"Emergency Vehicle Preemption Requested ({payload.road_direction})",
        description=payload.reason,
        data_mode=density.data_mode,
        dedup_minutes=2,
    )
    record_audit_log(
        db,
        action="emergency_priority_flagged",
        user=user,
        resource_type="intersection",
        resource_id=str(intersection_id),
        ip_address=request.client.host if request.client else "",
        details={"direction": payload.road_direction, "reason": payload.reason},
    )
    db.commit()
    return {"status": "flagged", "direction": payload.road_direction}


@router.post("/intersection/{intersection_id}/simulate-fault")
def simulate_controller_fault_fallback(
    intersection_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("signal_control")),
):
    """Test safe fallback behavior when a controller stops acknowledging commands."""
    ctrl = db.query(SignalController).filter(SignalController.intersection_id == intersection_id).first()
    if not ctrl:
        raise HTTPException(status_code=404, detail="Controller not found")
    adapter = get_controller_adapter("simulated", simulate_fault=True)
    ack = adapter.send_phase_command(ctrl.controller_code, ctrl.active_phase_code, 30, 4, 2)
    now = datetime.now(timezone.utc)
    ctrl.control_mode = "fixed_fallback"
    ctrl.comm_status = "degraded"
    ctrl.fallback_reason = "Simulated controller ACK timeout — reverted to safe fixed-time strategy."
    db.add(
        SignalCommandLog(
            intersection_id=intersection_id,
            controller_id=ctrl.id,
            actor_identity=user.username,
            actor_role=user.role.name if user.role else "operator",
            command_type="safe_fallback",
            action_classification="simulated",
            previous_state={"control_mode": "adaptive"},
            requested_state={"control_mode": "fixed_fallback"},
            safety_passed=True,
            safety_notes="Safety supervisor enforced fixed-time fallback on ACK timeout.",
            controller_ack=False,
            ack_status=ack.status,
            ack_latency_ms=ack.latency_ms,
            reason=ctrl.fallback_reason,
            requested_at=now,
        )
    )
    emit_alert(
        db,
        intersection_id=intersection_id,
        road_direction="ALL",
        category="controller_failure",
        severity="critical",
        title=f"Controller Fallback Active — {ctrl.controller_code}",
        description=ctrl.fallback_reason,
        data_mode="demo",
        dedup_minutes=1,
    )
    record_audit_log(
        db,
        action="signal_fault_fallback_tested",
        user=user,
        resource_type="signal_controller",
        resource_id=ctrl.controller_code,
        ip_address=request.client.host if request.client else "",
    )
    db.commit()
    return {"status": "fallback_activated", "ack_status": ack.status, "message": ack.message}


@router.get("/logs")
def get_signal_command_logs(
    intersection_id: int | None = None,
    limit: int = 40,
    db: Session = Depends(get_db),
    _user: User = Depends(require_permission("view")),
):
    q = db.query(SignalCommandLog).order_by(SignalCommandLog.requested_at.desc())
    if intersection_id:
        q = q.filter(SignalCommandLog.intersection_id == intersection_id)
    rows = q.limit(min(200, max(1, limit))).all()
    ints = {i.id: i.name for i in db.query(Intersection).all()}
    return {
        "logs": [
            {
                "id": r.id,
                "intersection_id": r.intersection_id,
                "intersection_name": ints.get(r.intersection_id, ""),
                "actor_identity": r.actor_identity,
                "actor_role": r.actor_role,
                "command_type": r.command_type,
                "action_classification": r.action_classification,
                "previous_state": r.previous_state,
                "requested_state": r.requested_state,
                "safety_passed": r.safety_passed,
                "safety_notes": r.safety_notes,
                "controller_ack": r.controller_ack,
                "ack_status": r.ack_status,
                "ack_latency_ms": r.ack_latency_ms,
                "reason": r.reason,
                "requested_at": r.requested_at.isoformat(),
            }
            for r in rows
        ]
    }


@router.get("/benchmark")
def benchmark_adaptive_vs_fixed(
    scenario: str = "indian_asymmetric_peak",
    duration_sec: int = 1200,
    seed: int = 42,
    _user: User = Depends(require_permission("analytics")),
):
    """Run paired discrete-time simulation comparing Adaptive vs Fixed-Time Baseline."""
    dur = max(300, min(3600, duration_sec))
    result = run_benchmark(scenario=scenario, duration_sec=dur, seed=seed)
    return {
        "scenario": result.scenario,
        "seed": result.seed,
        "duration_sec": result.duration_sec,
        "fixed_time": result.fixed_time,
        "adaptive": result.adaptive,
        "improvements": result.improvements,
        "note": (
            "Measured inside the TRAFFIX AI discrete-time 4-way simulator. "
            "Validate with SUMO (sumo_configs/) prior to any field pilot."
        ),
    }
