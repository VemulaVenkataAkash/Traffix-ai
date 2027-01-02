"""Demo Data Seeder, Live Simulation Ticker & Annotated Frame Renderer.

EXPLICIT DISTINCTION:
Every database record generated here is explicitly tagged data_mode='demo' and every
synthetic camera preview frame carries a prominent 'DEMO SIMULATION' watermark.
In live mode (OPERATION_MODE='live'), this synthetic ticker does NOT run and never
fabricates vehicle counts or detections.
"""

import asyncio
from datetime import datetime, timedelta, timezone
import io
import math
import random
from typing import Any, Optional

from PIL import Image, ImageDraw
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.deps import ROLE_PERMISSIONS
from app.core.logging import configure_logging
from app.core.security import encrypt_secret, hash_password
from app.db.session import SessionLocal
from app.models.entities import (
    AuditLog,
    Camera,
    CameraHealthRecord,
    CongestionAlert,
    Intersection,
    Road,
    Role,
    SignalCommandLog,
    SignalController,
    SignalEvent,
    SignalPhase,
    SystemSetting,
    TrafficDensityRecord,
    TrafficObservation,
    User,
)
from app.services.alerts import emit_alert
from app.services.cv.indian_classes import DEFAULT_INDIAN_MIX_WEIGHTS, INDIAN_VEHICLE_CLASSES
from app.services.density import calculate_density
from app.services.prediction import generate_forecasts_for_intersection
from app.services.signal.controller_gateway import get_controller_adapter
from app.services.signal.optimizer import AdaptiveSignalOptimizer, ApproachDemand
from app.services.signal.safety_supervisor import PhaseSpec, SignalSafetySupervisor
from app.services.ws_manager import ws_manager

logger = configure_logging()

SEED_INTERSECTIONS = [
    {
        "code": "BLR-SLB-01",
        "name": "Silk Board Junction",
        "city": "Bengaluru",
        "zone": "South Corridor",
        "latitude": 12.9177,
        "longitude": 77.6238,
        "junction_type": "four_way",
        "base_demand": {"N": 34, "S": 27, "E": 19, "W": 14},
        "roads": {
            "N": ("Hosur Rd (North)", 12.5, 4),
            "S": ("Electronic City Approach", 12.0, 4),
            "E": ("Outer Ring Rd (HSR)", 11.0, 3),
            "W": ("BTM Layout Main Rd", 9.8, 3),
        },
    },
    {
        "code": "BLR-HBL-02",
        "name": "Hebbal Flyover Junction",
        "city": "Bengaluru",
        "zone": "North Airport Corridor",
        "latitude": 13.0358,
        "longitude": 77.5970,
        "junction_type": "four_way",
        "base_demand": {"N": 29, "S": 31, "E": 15, "W": 13},
        "roads": {
            "N": ("Bellary Rd (Airport)", 13.0, 4),
            "S": ("Mekhri Circle Approach", 11.5, 3),
            "E": ("Nagawara ORR", 10.5, 3),
            "W": ("BEL Circle Rd", 9.5, 3),
        },
    },
    {
        "code": "BLR-TRN-03",
        "name": "Trinity Circle (MG Road)",
        "city": "Bengaluru",
        "zone": "Central Business District",
        "latitude": 12.9728,
        "longitude": 77.6174,
        "junction_type": "four_way",
        "base_demand": {"N": 18, "S": 16, "E": 26, "W": 23},
        "roads": {
            "N": ("Ulsoor Lake Rd", 9.5, 3),
            "S": ("Trinity Church Rd", 9.0, 2),
            "E": ("Old Madras Rd", 11.0, 3),
            "W": ("MG Road (West)", 11.0, 3),
        },
    },
    {
        "code": "BLR-IND-04",
        "name": "Indiranagar 100ft & CMH",
        "city": "Bengaluru",
        "zone": "East Metro Hub",
        "latitude": 12.9784,
        "longitude": 77.6408,
        "junction_type": "four_way",
        "base_demand": {"N": 22, "S": 20, "E": 18, "W": 15},
        "roads": {
            "N": ("100 Feet Rd (North)", 10.0, 3),
            "S": ("Domlur Flyover Rd", 10.5, 3),
            "E": ("CMH Rd (Baiyappanahalli)", 9.8, 3),
            "W": ("CMH Rd (Ulsoor)", 9.5, 3),
        },
    },
]

DEMO_USERS = [
    ("admin", "admin@traffix.ai", "Arjun Nair", "TraffixAdmin@2026", "super_admin"),
    ("operator", "operator@traffix.ai", "Priya Sharma", "TraffixOps@2026", "traffic_operator"),
    ("analyst", "analyst@traffix.ai", "Rohan Kulkarni", "TraffixData@2026", "analyst"),
    ("viewer", "viewer@traffix.ai", "Meera Iyer", "TraffixView@2026", "viewer"),
]


def _ist_demand_multiplier(ts_utc: datetime) -> tuple[float, str]:
    """Model realistic Indian urban diurnal curve (IST = UTC + 5:30)."""
    ist = ts_utc + timedelta(hours=5, minutes=30)
    hr = ist.hour + ist.minute / 60.0
    is_weekend = ist.weekday() >= 5

    # Morning school/office surge (8:00-11:00) & evening office rush (17:00-21:00)
    morning_peak = math.exp(-((hr - 9.4) ** 2) / 3.2) * (0.45 if is_weekend else 1.0)
    evening_peak = math.exp(-((hr - 18.8) ** 2) / 4.0) * (0.80 if is_weekend else 1.08)
    midday = 0.48 + 0.12 * math.sin((hr - 12.0) * 0.7)
    night_dip = 0.16 if (hr < 6.0 or hr >= 23.0) else 0.0

    if hr < 6.0 or hr >= 23.0:
        mult = 0.18 + 0.08 * math.sin(hr)
        weather = "night"
    else:
        mult = max(0.22, midday + 0.52 * morning_peak + 0.62 * evening_peak + night_dip)
        weather = "clear"

    return mult, weather


def _sample_category_counts(total_target: int, rng: random.Random, rain: bool = False) -> dict[str, int]:
    """Sample realistic mixed Indian vehicle category distribution."""
    counts = {k: 0 for k in DEFAULT_INDIAN_MIX_WEIGHTS}
    total_target = max(1, total_target)
    weights = dict(DEFAULT_INDIAN_MIX_WEIGHTS)
    if rain:
        # Rain shifts some two-wheelers toward auto-rickshaws & cars
        weights["motorcycle"] *= 0.78
        weights["auto_rickshaw"] *= 1.32
        weights["car"] *= 1.18

    keys = list(weights.keys())
    probs = [weights[k] for k in keys]
    for _ in range(total_target):
        chosen = rng.choices(keys, weights=probs, k=1)[0]
        counts[chosen] += 1
    return counts


def seed_roles_and_users(db: Session) -> None:
    """Always ensure baseline RBAC roles & initial accounts exist."""
    role_meta = {
        "super_admin": ("Super Admin", "Full platform configuration, safety overrides, and user management."),
        "traffic_operator": ("Traffic Operator", "Live surveillance, approved signal control, and alert operations."),
        "analyst": ("Analyst", "Historical analytics, forecasting, and report exports."),
        "viewer": ("Viewer", "Read-only monitoring access."),
    }
    roles: dict[str, Role] = {}
    for rname, perms in ROLE_PERMISSIONS.items():
        role = db.query(Role).filter(Role.name == rname).first()
        if not role:
            disp, desc = role_meta[rname]
            role = Role(name=rname, display_name=disp, description=desc, permissions=sorted(perms))
            db.add(role)
            db.flush()
        roles[rname] = role

    if db.query(User).count() == 0:
        for username, email, full_name, pwd, role_name in DEMO_USERS:
            db.add(
                User(
                    username=username,
                    email=email,
                    full_name=full_name,
                    password_hash=hash_password(pwd),
                    role_id=roles[role_name].id,
                    is_active=True,
                )
            )
    db.commit()


def seed_default_settings(db: Session) -> None:
    settings = get_settings()
    defaults = [
        (
            "congestion_thresholds",
            {
                "moderate": settings.CONGESTION_MODERATE_THRESHOLD,
                "high": settings.CONGESTION_HIGH_THRESHOLD,
                "severe": settings.CONGESTION_SEVERE_THRESHOLD,
            },
            "Composite congestion index (0-100) cutoffs for LOW / MODERATE / HIGH / SEVERE.",
        ),
        (
            "pcu_weights",
            settings.pcu_weights,
            "Indian Roads Congress (IRC:106) Passenger Car Unit weights per vehicle class.",
        ),
        (
            "signal_safety_defaults",
            {
                "min_green_sec": settings.DEFAULT_MIN_GREEN_SEC,
                "max_green_sec": settings.DEFAULT_MAX_GREEN_SEC,
                "yellow_sec": settings.DEFAULT_YELLOW_SEC,
                "all_red_sec": settings.DEFAULT_ALL_RED_SEC,
                "pedestrian_walk_sec": settings.DEFAULT_PEDESTRIAN_WALK_SEC,
                "pedestrian_clearance_sec": settings.DEFAULT_PEDESTRIAN_CLEARANCE_SEC,
                "physical_controller_enabled": settings.ENABLE_PHYSICAL_CONTROLLER,
            },
            "Safety interlock defaults enforced across all signal controllers.",
        ),
        (
            "cv_pipeline_defaults",
            {
                "model_path": settings.YOLO_MODEL_PATH,
                "confidence_threshold": settings.CV_DEFAULT_CONFIDENCE,
                "iou_threshold": settings.CV_DEFAULT_IOU,
                "target_fps": settings.CV_DEFAULT_FPS,
            },
            "Computer vision detection and tracking defaults.",
        ),
    ]
    for key, val, desc in defaults:
        if not db.query(SystemSetting).filter(SystemSetting.key == key).first():
            db.add(SystemSetting(key=key, value=val, description=desc, updated_by="system"))
    db.commit()


def seed_demo_data_if_empty(db: Session) -> None:
    """Seed realistic Indian smart-city traffic dataset strictly tagged data_mode='demo'."""
    settings = get_settings()
    seed_roles_and_users(db)
    seed_default_settings(db)

    if not settings.DEMO_SEED_ON_EMPTY or db.query(Intersection).count() > 0:
        return

    logger.info("Seeding TRAFFIX AI demonstration dataset (explicitly tagged data_mode='demo')...")
    rng = random.Random(2026)
    now = datetime.now(timezone.utc)
    created_intersections: list[tuple[Intersection, dict]] = []

    for idx, spec in enumerate(SEED_INTERSECTIONS):
        inter = Intersection(
            code=spec["code"],
            name=spec["name"],
            city=spec["city"],
            zone=spec["zone"],
            latitude=spec["latitude"],
            longitude=spec["longitude"],
            junction_type=spec["junction_type"],
            is_active=True,
            data_mode="demo",
            notes="Demonstration Indian urban corridor dataset (not connected to physical field hardware).",
        )
        db.add(inter)
        db.flush()

        road_objs: dict[str, Road] = {}
        for direction, (rname, width_m, lanes) in spec["roads"].items():
            road = Road(
                intersection_id=inter.id,
                name=rname,
                direction=direction,
                effective_width_m=width_m,
                nominal_lanes=lanes,
                detection_zone_length_m=65.0,
                saturation_flow_pcu_hr=lanes * 1250.0,
                min_green_sec=12,
                max_green_sec=75,
                has_pedestrian_crossing=True,
                pedestrian_walk_sec=7,
                pedestrian_clearance_sec=6,
                pixels_per_meter=None,  # Honest: uncalibrated in demo mode
            )
            db.add(road)
            db.flush()
            road_objs[direction] = road

            demo_url = f"demo://{spec['code'].lower()}/{direction.lower()}"
            cam = Camera(
                camera_code=f"CAM-{idx + 1:02d}-{direction}",
                name=f"{spec['name']} — {direction} Approach",
                intersection_id=inter.id,
                road_id=road.id,
                road_direction=direction,
                protocol="demo",
                stream_url_encrypted=encrypt_secret(demo_url),
                stream_url_masked=demo_url,
                data_mode="demo",
                connection_status="demo_active",
                processing_status="demo_active",
                last_frame_at=now,
                last_verified_at=now,
                avg_confidence=round(rng.uniform(0.76, 0.89), 2),
                measured_latency_ms=round(rng.uniform(18.0, 42.0), 1),
                target_fps=5.0,
                confidence_threshold=0.35,
            )
            db.add(cam)
            db.flush()
            db.add(
                CameraHealthRecord(
                    camera_id=cam.id,
                    status="demo_active",
                    latency_ms=cam.measured_latency_ms,
                    fps_actual=5.0,
                    message="Synthetic demonstration feed active.",
                    checked_at=now,
                )
            )

        # Signal controller (simulated ONLY, physical_enabled=False)
        dirs = ["N", "S", "E", "W"]
        ctrl = SignalController(
            controller_code=f"CTRL-{spec['code']}",
            intersection_id=inter.id,
            protocol="simulated",
            endpoint_masked="internal://simulator",
            control_mode="adaptive",
            physical_enabled=False,
            comm_status="simulated_online",
            active_phase_code="N_GREEN",
            active_road_direction="N",
            signal_color="GREEN",
            remaining_sec=28 - idx * 4,
            allocated_green_sec=34,
            recommended_phase_code="S_GREEN",
            recommended_green_sec=28,
            next_phase_code="S_GREEN",
            last_command_at=now - timedelta(seconds=12),
            last_ack_at=now - timedelta(seconds=12),
            last_heartbeat_at=now,
            total_adjustments_today=rng.randint(145, 290),
        )
        db.add(ctrl)
        db.flush()

        for order, d in enumerate(dirs):
            pcode = f"{d}_GREEN"
            conflicts = [f"{od}_GREEN" for od in dirs if od != d]
            db.add(
                SignalPhase(
                    controller_id=ctrl.id,
                    phase_code=pcode,
                    road_directions=[d],
                    conflicts_with=conflicts,
                    min_green_sec=12,
                    max_green_sec=75,
                    default_green_sec=30,
                    yellow_sec=4,
                    all_red_sec=2,
                    pedestrian_walk_sec=7,
                    pedestrian_clearance_sec=6,
                    sequence_order=order,
                )
            )

        db.add(
            SignalCommandLog(
                intersection_id=inter.id,
                controller_id=ctrl.id,
                actor_identity="adaptive_optimizer",
                actor_role="system",
                command_type="adaptive_adjust",
                action_classification="simulated",
                previous_state={"phase_code": "W_GREEN", "green_sec": 22},
                requested_state={"phase_code": "N_GREEN", "green_sec": 34},
                safety_passed=True,
                safety_notes="Conflict matrix verified; intergreen 4s Y + 2s AR enforced.",
                controller_ack=True,
                ack_status="simulated_ack",
                ack_latency_ms=26.4,
                reason="Peak approach demand on North corridor (demo mode).",
                requested_at=now - timedelta(seconds=15),
            )
        )
        db.add(
            SignalEvent(
                intersection_id=inter.id,
                controller_id=ctrl.id,
                phase_code="N_GREEN",
                road_direction="N",
                state="GREEN",
                duration_sec=34,
                reason="Adaptive weighted demand allocation (simulated).",
                action_origin="simulated",
                occurred_at=now - timedelta(seconds=15),
            )
        )
        created_intersections.append((inter, {"spec": spec, "roads": road_objs}))

    # Seed 30 days of historical hourly observations (4 intersections × 4 dirs × 720h would be 11.5k;
    # use 2-hour bins for days 4..30 and 15-min bins for last 36 hours for fast seeding + sharp ML forecasting!)
    obs_batch: list[TrafficObservation] = []
    # Older history: 30 days ago to 36 hours ago at 2-hour cadence
    t_cursor = now - timedelta(days=30)
    cutoff_recent = now - timedelta(hours=36)
    while t_cursor < cutoff_recent:
        mult, weather = _ist_demand_multiplier(t_cursor)
        is_rain = rng.random() < 0.08
        if is_rain:
            weather = "rain"
        for inter, meta in created_intersections:
            for d, base in meta["spec"]["base_demand"].items():
                road = meta["roads"][d]
                target = max(2, int(round(base * mult * rng.uniform(0.82, 1.24))))
                counts = _sample_category_counts(target, rng, rain=is_rain)
                metrics = calculate_density(
                    counts,
                    arrival_rate_per_min=max(2.0, target * rng.uniform(0.55, 0.85)),
                    effective_width_m=road.effective_width_m,
                    detection_zone_length_m=road.detection_zone_length_m,
                    saturation_flow_pcu_hr=road.saturation_flow_pcu_hr,
                    is_calibrated=False,
                )
                obs_batch.append(
                    TrafficObservation(
                        intersection_id=inter.id,
                        road_id=road.id,
                        road_direction=d,
                        observed_at=t_cursor,
                        motorcycle_count=counts["motorcycle"],
                        scooter_count=counts["scooter"],
                        car_count=counts["car"],
                        auto_rickshaw_count=counts["auto_rickshaw"],
                        bus_count=counts["bus"],
                        truck_count=counts["truck"],
                        bicycle_count=counts["bicycle"],
                        pedestrian_count=counts["pedestrian"],
                        total_vehicles=metrics.total_vehicles,
                        pcu_total=metrics.pcu_total,
                        occupancy_pct=metrics.occupancy_pct,
                        queue_length_m=metrics.queue_length_m,
                        queue_vehicle_count=metrics.queue_vehicle_count,
                        arrival_rate_per_min=metrics.arrival_rate_per_min,
                        flow_rate_pcu_hr=metrics.flow_rate_pcu_hr,
                        avg_speed_kmph=None,
                        estimated_wait_sec=metrics.estimated_wait_sec,
                        congestion_score=metrics.congestion_score,
                        congestion_level=metrics.congestion_level,
                        demand_trend=metrics.demand_trend,
                        weather_condition=weather,
                        is_calibrated=False,
                        data_mode="demo",
                    )
                )
        t_cursor += timedelta(hours=2)

    # Recent 36 hours at 15-minute cadence for accurate ML lag features & smooth charts
    t_cursor = cutoff_recent
    while t_cursor <= now:
        mult, weather = _ist_demand_multiplier(t_cursor)
        for inter, meta in created_intersections:
            for d, base in meta["spec"]["base_demand"].items():
                road = meta["roads"][d]
                target = max(3, int(round(base * mult * rng.uniform(0.86, 1.18))))
                counts = _sample_category_counts(target, rng, rain=False)
                metrics = calculate_density(
                    counts,
                    arrival_rate_per_min=max(2.0, target * rng.uniform(0.58, 0.88)),
                    effective_width_m=road.effective_width_m,
                    detection_zone_length_m=road.detection_zone_length_m,
                    saturation_flow_pcu_hr=road.saturation_flow_pcu_hr,
                    is_calibrated=False,
                )
                obs_batch.append(
                    TrafficObservation(
                        intersection_id=inter.id,
                        road_id=road.id,
                        road_direction=d,
                        observed_at=t_cursor,
                        motorcycle_count=counts["motorcycle"],
                        scooter_count=counts["scooter"],
                        car_count=counts["car"],
                        auto_rickshaw_count=counts["auto_rickshaw"],
                        bus_count=counts["bus"],
                        truck_count=counts["truck"],
                        bicycle_count=counts["bicycle"],
                        pedestrian_count=counts["pedestrian"],
                        total_vehicles=metrics.total_vehicles,
                        pcu_total=metrics.pcu_total,
                        occupancy_pct=metrics.occupancy_pct,
                        queue_length_m=metrics.queue_length_m,
                        queue_vehicle_count=metrics.queue_vehicle_count,
                        arrival_rate_per_min=metrics.arrival_rate_per_min,
                        flow_rate_pcu_hr=metrics.flow_rate_pcu_hr,
                        avg_speed_kmph=None,
                        estimated_wait_sec=metrics.estimated_wait_sec,
                        congestion_score=metrics.congestion_score,
                        congestion_level=metrics.congestion_level,
                        demand_trend=metrics.demand_trend,
                        weather_condition=weather,
                        is_calibrated=False,
                        data_mode="demo",
                    )
                )
        t_cursor += timedelta(minutes=15)

    db.bulk_save_objects(obs_batch)
    db.flush()

    # Materialize current TrafficDensityRecord per intersection/direction
    for inter, meta in created_intersections:
        for d, base in meta["spec"]["base_demand"].items():
            road = meta["roads"][d]
            target = max(4, int(round(base * rng.uniform(0.9, 1.3))))
            counts = _sample_category_counts(target, rng)
            metrics = calculate_density(
                counts,
                arrival_rate_per_min=max(3.0, target * 0.72),
                effective_width_m=road.effective_width_m,
                detection_zone_length_m=road.detection_zone_length_m,
                saturation_flow_pcu_hr=road.saturation_flow_pcu_hr,
                is_calibrated=False,
            )
            db.add(
                TrafficDensityRecord(
                    intersection_id=inter.id,
                    road_direction=d,
                    total_vehicles=metrics.total_vehicles,
                    count_last_1m=max(2, int(round(metrics.arrival_rate_per_min))),
                    count_last_5m=max(8, int(round(metrics.arrival_rate_per_min * 5))),
                    pcu_total=metrics.pcu_total,
                    category_breakdown=metrics.category_counts,
                    occupancy_pct=metrics.occupancy_pct,
                    queue_length_m=metrics.queue_length_m,
                    arrival_rate_per_min=metrics.arrival_rate_per_min,
                    flow_rate_pcu_hr=metrics.flow_rate_pcu_hr,
                    avg_speed_kmph=None,
                    estimated_wait_sec=metrics.estimated_wait_sec,
                    congestion_score=metrics.congestion_score,
                    congestion_level=metrics.congestion_level,
                    demand_trend=metrics.demand_trend,
                    data_mode="demo",
                    updated_at=now,
                )
            )

    # Seed realistic initial operational alerts
    first_inter = created_intersections[0][0]
    second_inter = created_intersections[1][0]
    emit_alert(
        db,
        intersection_id=first_inter.id,
        road_direction="N",
        category="severe_congestion",
        severity="high",
        title="Heavy Queue Build-up — Hosur Rd (North)",
        description="PCU-weighted density elevated at Silk Board North approach. Adaptive optimizer increased green ceiling allocation (simulated).",
        data_mode="demo",
    )
    emit_alert(
        db,
        intersection_id=second_inter.id,
        road_direction="S",
        category="abnormal_pattern",
        severity="warning",
        title="Sustained Arrival Surge — Mekhri Circle Approach",
        description="Arrival rate running 22% above rolling baseline for this hour. Monitoring queue overflow beyond ROI polygon.",
        data_mode="demo",
    )

    db.add(
        AuditLog(
            username="system",
            role_name="system",
            action="demo_seed_completed",
            resource_type="system",
            resource_id="bootstrap",
            details={"intersections": len(created_intersections), "observations": len(obs_batch), "data_mode": "demo"},
        )
    )
    db.commit()

    # Train initial ML forecast models from actual seeded observations
    for inter, _ in created_intersections:
        try:
            generate_forecasts_for_intersection(db, inter.id, persist=True)
        except Exception as exc:
            logger.warning("Initial forecast generation skipped for %s: %s", inter.name, exc)

    logger.info("Seeded %d intersections and %d historical observations.", len(created_intersections), len(obs_batch))


# ---------------------------------------------------------------------------
# Live Demo Telemetry Ticker (runs ONLY when OPERATION_MODE == 'demo')
# ---------------------------------------------------------------------------
_tick_counter = 0


def run_demo_simulation_tick(db: Session) -> dict[str, Any]:
    """Advance simulated traffic density & safety-supervised adaptive signal controllers."""
    global _tick_counter
    _tick_counter += 1
    now = datetime.now(timezone.utc)
    rng = random.Random()
    mult, weather = _ist_demand_multiplier(now)
    optimizer = AdaptiveSignalOptimizer()
    payload_intersections: list[dict[str, Any]] = []

    intersections = db.query(Intersection).filter(Intersection.is_active.is_(True), Intersection.data_mode == "demo").all()
    for inter in intersections:
        roads = {r.direction: r for r in db.query(Road).filter(Road.intersection_id == inter.id).all()}
        densities = {
            d.road_direction: d
            for d in db.query(TrafficDensityRecord).filter(TrafficDensityRecord.intersection_id == inter.id).all()
        }
        ctrl = db.query(SignalController).filter(SignalController.intersection_id == inter.id).first()
        if not ctrl or not densities:
            continue

        # Smoothly nudge vehicle counts per direction
        approaches: list[ApproachDemand] = []
        road_payloads: list[dict[str, Any]] = []
        for d, rec in sorted(densities.items()):
            road = roads.get(d)
            delta = rng.randint(-3, 4)
            # Active green road drains slightly faster
            if ctrl.signal_color == "GREEN" and ctrl.active_road_direction == d:
                delta -= rng.randint(1, 3)
            new_target = max(4, min(68, int(round(rec.total_vehicles + delta + (mult - 0.65) * 1.5))))
            counts = _sample_category_counts(new_target, rng)
            metrics = calculate_density(
                counts,
                arrival_rate_per_min=max(2.0, new_target * rng.uniform(0.58, 0.85)),
                prev_score=rec.congestion_score,
                effective_width_m=road.effective_width_m if road else 10.5,
                detection_zone_length_m=road.detection_zone_length_m if road else 65.0,
                saturation_flow_pcu_hr=road.saturation_flow_pcu_hr if road else 3600.0,
                is_calibrated=False,
            )
            rec.total_vehicles = metrics.total_vehicles
            rec.count_last_1m = max(1, int(round(metrics.arrival_rate_per_min)))
            rec.count_last_5m = max(6, int(round(metrics.arrival_rate_per_min * 5)))
            rec.pcu_total = metrics.pcu_total
            rec.category_breakdown = metrics.category_counts
            rec.occupancy_pct = metrics.occupancy_pct
            rec.queue_length_m = metrics.queue_length_m
            rec.arrival_rate_per_min = metrics.arrival_rate_per_min
            rec.flow_rate_pcu_hr = metrics.flow_rate_pcu_hr
            rec.estimated_wait_sec = metrics.estimated_wait_sec
            rec.congestion_score = metrics.congestion_score
            rec.congestion_level = metrics.congestion_level
            rec.demand_trend = metrics.demand_trend
            rec.updated_at = now

            if metrics.congestion_level == "SEVERE":
                emit_alert(
                    db,
                    intersection_id=inter.id,
                    road_direction=d,
                    category="severe_congestion",
                    severity="critical",
                    title=f"Severe Congestion — {inter.name} ({d})",
                    description=(
                        f"Composite congestion index reached {metrics.congestion_score:.1f}/100 "
                        f"({metrics.total_vehicles} veh, {metrics.pcu_total:.1f} PCU, queue {metrics.queue_length_m:.0f}m)."
                    ),
                    data_mode="demo",
                    dedup_minutes=20,
                )

            approaches.append(
                ApproachDemand(
                    phase_code=f"{d}_GREEN",
                    road_direction=d,
                    total_vehicles=metrics.total_vehicles,
                    pcu_total=metrics.pcu_total,
                    queue_length_m=metrics.queue_length_m,
                    arrival_rate_per_min=metrics.arrival_rate_per_min,
                    occupancy_pct=metrics.occupancy_pct,
                    waiting_time_sec=metrics.estimated_wait_sec,
                    pedestrian_count=counts.get("pedestrian", 0),
                    min_green_sec=road.min_green_sec if road else 12,
                    max_green_sec=road.max_green_sec if road else 75,
                    emergency_vehicle_present=rec.emergency_vehicle_present,
                )
            )
            road_payloads.append(
                {
                    "direction": d,
                    "total_vehicles": metrics.total_vehicles,
                    "pcu_total": metrics.pcu_total,
                    "occupancy_pct": metrics.occupancy_pct,
                    "queue_length_m": metrics.queue_length_m,
                    "estimated_wait_sec": metrics.estimated_wait_sec,
                    "congestion_score": metrics.congestion_score,
                    "congestion_level": metrics.congestion_level,
                    "demand_trend": metrics.demand_trend,
                    "category_breakdown": metrics.category_counts,
                }
            )

        # Persist periodic observation snapshot every ~10 ticks (~30s)
        if _tick_counter % 10 == 0:
            for d, rec in densities.items():
                cb = rec.category_breakdown or {}
                db.add(
                    TrafficObservation(
                        intersection_id=inter.id,
                        road_id=roads[d].id if d in roads else None,
                        road_direction=d,
                        observed_at=now,
                        motorcycle_count=cb.get("motorcycle", 0),
                        scooter_count=cb.get("scooter", 0),
                        car_count=cb.get("car", 0),
                        auto_rickshaw_count=cb.get("auto_rickshaw", 0),
                        bus_count=cb.get("bus", 0),
                        truck_count=cb.get("truck", 0),
                        bicycle_count=cb.get("bicycle", 0),
                        pedestrian_count=cb.get("pedestrian", 0),
                        total_vehicles=rec.total_vehicles,
                        pcu_total=rec.pcu_total,
                        occupancy_pct=rec.occupancy_pct,
                        queue_length_m=rec.queue_length_m,
                        queue_vehicle_count=max(0, int(rec.total_vehicles * 0.7)),
                        arrival_rate_per_min=rec.arrival_rate_per_min,
                        flow_rate_pcu_hr=rec.flow_rate_pcu_hr,
                        estimated_wait_sec=rec.estimated_wait_sec,
                        congestion_score=rec.congestion_score,
                        congestion_level=rec.congestion_level,
                        demand_trend=rec.demand_trend,
                        weather_condition=weather,
                        data_mode="demo",
                    )
                )

        # Advance signal controller state machine (respects manual_override & fixed_fallback)
        ctrl.last_heartbeat_at = now
        ctrl.remaining_sec = max(0, ctrl.remaining_sec - 3)
        plan = optimizer.compute_plan(approaches, current_phase_code=ctrl.active_phase_code)
        ctrl.recommended_phase_code = plan.selected_phase_code
        ctrl.recommended_green_sec = plan.recommended_green_sec
        if ctrl.control_mode != "fixed_fallback":
            ctrl.next_phase_code = plan.selected_phase_code if plan.selected_phase_code != ctrl.active_phase_code else plan.next_phase_code

        if ctrl.remaining_sec <= 0:
            phases = db.query(SignalPhase).filter(SignalPhase.controller_id == ctrl.id).order_by(SignalPhase.sequence_order).all()
            phase_specs = [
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
            supervisor = SignalSafetySupervisor(phase_specs)

            if ctrl.signal_color == "GREEN":
                ctrl.signal_color = "YELLOW"
                ctrl.remaining_sec = 4
            elif ctrl.signal_color == "YELLOW":
                ctrl.signal_color = "ALL_RED"
                ctrl.remaining_sec = 2
            else:
                # ALL_RED finished -> select next approved phase
                if ctrl.control_mode == "fixed_fallback":
                    codes = [p.phase_code for p in phases]
                    nxt_idx = (codes.index(ctrl.active_phase_code) + 1) % len(codes) if ctrl.active_phase_code in codes else 0
                    target_phase = codes[nxt_idx]
                    target_green = 30
                    cmd_type = "safe_fallback"
                    reason = "Fixed-time safe fallback cycling."
                elif ctrl.control_mode == "manual_override":
                    # After serving manual phase, return smoothly to adaptive
                    ctrl.control_mode = "adaptive"
                    target_phase = plan.selected_phase_code
                    target_green = plan.recommended_green_sec
                    cmd_type = "adaptive_adjust"
                    reason = plan.rationale
                else:
                    target_phase = plan.selected_phase_code
                    target_green = plan.recommended_green_sec
                    cmd_type = "adaptive_adjust"
                    reason = plan.rationale

                prev_state = {"phase_code": ctrl.active_phase_code, "green_sec": ctrl.allocated_green_sec}
                safety = supervisor.validate_command(
                    current_phase_code=ctrl.active_phase_code,
                    current_signal_color="ALL_RED",
                    requested_phase_code=target_phase,
                    requested_green_sec=target_green,
                    target_protocol="simulated",
                    controller_physical_enabled=False,
                )
                if safety.approved:
                    adapter = get_controller_adapter("simulated", simulate_fault=False)
                    ack = adapter.send_phase_command(
                        ctrl.controller_code,
                        target_phase,
                        safety.enforced_green_sec,
                        safety.required_yellow_sec,
                        safety.required_all_red_sec,
                    )
                    ctrl.active_phase_code = target_phase
                    ctrl.active_road_direction = target_phase.split("_")[0]
                    ctrl.signal_color = "GREEN"
                    ctrl.allocated_green_sec = safety.enforced_green_sec
                    ctrl.remaining_sec = safety.enforced_green_sec
                    ctrl.last_command_at = now
                    ctrl.last_ack_at = now
                    ctrl.total_adjustments_today += 1
                    # Clear emergency flag on served approach
                    if ctrl.active_road_direction in densities:
                        densities[ctrl.active_road_direction].emergency_vehicle_present = False

                    db.add(
                        SignalCommandLog(
                            intersection_id=inter.id,
                            controller_id=ctrl.id,
                            actor_identity="adaptive_optimizer" if cmd_type == "adaptive_adjust" else "safety_fallback",
                            actor_role="system",
                            command_type=cmd_type,
                            action_classification="simulated",
                            previous_state=prev_state,
                            requested_state={"phase_code": target_phase, "green_sec": safety.enforced_green_sec},
                            safety_passed=True,
                            safety_notes="; ".join(safety.warnings) or "All safety interlocks passed.",
                            controller_ack=ack.acknowledged,
                            ack_status=ack.status,
                            ack_latency_ms=ack.latency_ms,
                            reason=reason[:250],
                            requested_at=now,
                        )
                    )
                    db.add(
                        SignalEvent(
                            intersection_id=inter.id,
                            controller_id=ctrl.id,
                            phase_code=target_phase,
                            road_direction=ctrl.active_road_direction,
                            state="GREEN",
                            duration_sec=safety.enforced_green_sec,
                            reason=reason[:250],
                            action_origin="simulated",
                            occurred_at=now,
                        )
                    )

        # Keep demo camera heartbeat fresh
        for cam in db.query(Camera).filter(Camera.intersection_id == inter.id, Camera.protocol == "demo").all():
            cam.last_frame_at = now

        payload_intersections.append(
            {
                "id": inter.id,
                "code": inter.code,
                "name": inter.name,
                "data_mode": inter.data_mode,
                "signal": {
                    "control_mode": ctrl.control_mode,
                    "comm_status": ctrl.comm_status,
                    "active_phase_code": ctrl.active_phase_code,
                    "active_road_direction": ctrl.active_road_direction,
                    "signal_color": ctrl.signal_color,
                    "remaining_sec": ctrl.remaining_sec,
                    "allocated_green_sec": ctrl.allocated_green_sec,
                    "recommended_phase_code": ctrl.recommended_phase_code,
                    "recommended_green_sec": ctrl.recommended_green_sec,
                    "next_phase_code": ctrl.next_phase_code,
                    "total_adjustments_today": ctrl.total_adjustments_today,
                },
                "roads": road_payloads,
            }
        )

    db.commit()
    return {"timestamp": now.isoformat(), "mode": "demo", "intersections": payload_intersections}


async def demo_background_loop() -> None:
    """Async background loop driving real-time WebSocket updates in demo mode."""
    settings = get_settings()
    if settings.OPERATION_MODE != "demo":
        logger.info("OPERATION_MODE=%s — synthetic demo ticker disabled.", settings.OPERATION_MODE)
        return

    logger.info("Starting TRAFFIX AI demo telemetry ticker (interval=%.1fs).", settings.DEMO_TICK_INTERVAL_SEC)
    while True:
        try:
            await asyncio.sleep(settings.DEMO_TICK_INTERVAL_SEC)
            db = SessionLocal()
            try:
                snapshot = run_demo_simulation_tick(db)
            finally:
                db.close()
            await ws_manager.broadcast("telemetry_update", snapshot)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Demo ticker error: %s", exc)
            await asyncio.sleep(5.0)


def render_demo_annotated_frame(
    camera_name: str,
    road_direction: str,
    signal_color: str,
    roi_polygon: list[list[float]],
    category_counts: dict[str, int],
    congestion_level: str,
    congestion_score: float,
    confidence_threshold: float = 0.35,
) -> bytes:
    """Render an annotated synthetic surveillance preview frame (explicitly watermarked DEMO)."""
    w, h = 640, 360
    img = Image.new("RGB", (w, h), (19, 25, 34))
    draw = ImageDraw.Draw(img, "RGBA")

    # Road asphalt surface (perspective trapezoid representing Indian urban approach)
    draw.polygon([(205, 65), (435, 65), (610, 360), (30, 360)], fill=(38, 44, 54))
    # Shoulders / footpaths
    draw.polygon([(0, 360), (30, 360), (205, 65), (170, 65)], fill=(50, 56, 66))
    draw.polygon([(640, 360), (610, 360), (435, 65), (470, 65)], fill=(50, 56, 66))
    # Faint irregular Indian lane markings (dashed)
    for y in range(85, 350, 36):
        t = (y - 65) / 295.0
        for frac in (0.34, 0.66):
            lx = int((205 + (30 - 205) * t) + ((435 + (610 - 435) * t) - (205 + (30 - 205) * t)) * frac)
            draw.line([(lx, y), (lx, min(355, y + 18))], fill=(148, 163, 184, 90), width=2)

    # Stop line
    draw.line([(92, 265), (548, 265)], fill=(241, 245, 249, 200), width=4)

    # ROI Detection Polygon overlay
    if roi_polygon and len(roi_polygon) >= 3:
        pts = [(int(p[0] * w), int(p[1] * h)) for p in roi_polygon]
        draw.polygon(pts, fill=(0, 113, 227, 28), outline=(56, 189, 248, 190))

    # Draw representative vehicle bounding boxes reflecting ACTUAL DB counts
    rng = random.Random(int(sum(category_counts.values()) * 17 + len(camera_name)))
    draw_list: list[str] = []
    for cls, cnt in category_counts.items():
        if cls == "pedestrian":
            continue
        draw_list.extend([cls] * min(cnt, 7))
    draw_list = draw_list[:18]

    t_offset = (datetime.now(timezone.utc).timestamp() % 10.0) / 10.0
    for idx, cls in enumerate(draw_list):
        spec = INDIAN_VEHICLE_CLASSES.get(cls)
        if not spec:
            continue
        row_t = 0.12 + ((idx / max(1, len(draw_list))) * 0.78)
        if signal_color == "GREEN":
            row_t = (row_t + t_offset * 0.18) % 0.90 + 0.06
        y_center = int(95 + row_t * 215)
        left_edge = int(210 + (60 - 210) * row_t)
        right_edge = int(430 + (580 - 430) * row_t)
        x_center = int(left_edge + (right_edge - left_edge) * rng.uniform(0.10, 0.90))

        scale = 0.52 + 0.72 * row_t
        bw = int((18 if cls in {"motorcycle", "scooter", "bicycle"} else 34 if cls == "auto_rickshaw" else 42 if cls == "car" else 64) * scale)
        bh = int((24 if cls in {"motorcycle", "scooter", "bicycle"} else 36 if cls == "auto_rickshaw" else 34 if cls == "car" else 60) * scale)
        x1, y1 = max(8, x_center - bw // 2), max(45, y_center - bh // 2)
        x2, y2 = min(w - 8, x_center + bw // 2), min(h - 10, y_center + bh // 2)

        conf = round(rng.uniform(max(0.55, confidence_threshold), 0.94), 2)
        hex_c = spec.color_hex.lstrip("#")
        rgb = tuple(int(hex_c[i : i + 2], 16) for i in (0, 2, 4))

        draw.rectangle([x1, y1, x2, y2], fill=(*rgb, 48), outline=(*rgb, 235), width=2)
        label = f"#{101 + idx} {cls[:5].upper()} {conf:.2f}"
        draw.rectangle([x1, max(0, y1 - 14), x1 + len(label) * 6 + 6, y1], fill=(*rgb, 220))
        draw.text((x1 + 3, max(0, y1 - 13)), label, fill=(10, 14, 20))

    # Top overlay HUD
    draw.rectangle([0, 0, w, 34], fill=(9, 13, 20, 215))
    draw.text((12, 10), f"{camera_name} [{road_direction}]", fill=(241, 245, 249))
    sig_rgb = {"GREEN": (16, 185, 129), "YELLOW": (245, 158, 11)}.get(signal_color, (239, 68, 68))
    draw.ellipse([w - 220, 11, w - 208, 23], fill=sig_rgb)
    draw.text((w - 202, 10), f"SIG: {signal_color}", fill=(226, 232, 240))
    # Prominent honest DEMO watermark
    draw.rectangle([w - 118, 6, w - 8, 28], fill=(245, 158, 11, 230))
    draw.text((w - 110, 11), "DEMO SIMULATION", fill=(15, 23, 42))

    # Bottom HUD bar
    draw.rectangle([0, h - 28, w, h], fill=(9, 13, 20, 215))
    cong_rgb = {
        "LOW": (16, 185, 129),
        "MODERATE": (245, 158, 11),
        "HIGH": (249, 115, 22),
        "SEVERE": (239, 68, 68),
    }.get(congestion_level, (148, 163, 184))
    draw.text(
        (12, h - 20),
        f"ROI Active | Vehicles: {sum(v for k, v in category_counts.items() if k != 'pedestrian')} | "
        f"Density: {congestion_score:.1f}/100 ({congestion_level})",
        fill=cong_rgb,
    )
    draw.text((w - 178, h - 20), "SYNTHETIC PREVIEW ONLY", fill=(148, 163, 184))

    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=82)
    return buf.getvalue()
