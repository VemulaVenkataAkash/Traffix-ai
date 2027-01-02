"""Normalized SQLAlchemy ORM schema for TRAFFIX AI.

Covers all 18 required domain entities with indexing, foreign keys, UTC timestamps,
explicit data_mode separation ('live' vs 'demo'), and encrypted camera credentials.
"""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# 1. Roles & Users (RBAC)
# ---------------------------------------------------------------------------
class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(String(255), default="")
    permissions: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    users: Mapped[list["User"]] = relationship(back_populates="role")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(180), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    role: Mapped["Role"] = relationship(back_populates="users")


# ---------------------------------------------------------------------------
# 2. Intersections & Roads
# ---------------------------------------------------------------------------
class Intersection(Base):
    __tablename__ = "intersections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    city: Mapped[str] = mapped_column(String(80), nullable=False, default="Bengaluru")
    zone: Mapped[str] = mapped_column(String(80), nullable=False, default="Central")
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    junction_type: Mapped[str] = mapped_column(String(40), default="four_way")  # four_way | t_junction | roundabout
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    data_mode: Mapped[str] = mapped_column(String(16), default="demo", index=True)  # demo | live
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    roads: Mapped[list["Road"]] = relationship(back_populates="intersection", cascade="all, delete-orphan")
    cameras: Mapped[list["Camera"]] = relationship(back_populates="intersection", cascade="all, delete-orphan")
    controller: Mapped[Optional["SignalController"]] = relationship(
        back_populates="intersection", uselist=False, cascade="all, delete-orphan"
    )


class Road(Base):
    __tablename__ = "roads"
    __table_args__ = (UniqueConstraint("intersection_id", "direction", name="uq_road_intersection_dir"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    intersection_id: Mapped[int] = mapped_column(ForeignKey("intersections.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)  # N, S, E, W, NE, ...
    effective_width_m: Mapped[float] = mapped_column(Float, default=10.5)
    nominal_lanes: Mapped[int] = mapped_column(Integer, default=3)
    detection_zone_length_m: Mapped[float] = mapped_column(Float, default=65.0)
    saturation_flow_pcu_hr: Mapped[float] = mapped_column(Float, default=3600.0)
    min_green_sec: Mapped[int] = mapped_column(Integer, default=12)
    max_green_sec: Mapped[int] = mapped_column(Integer, default=75)
    has_pedestrian_crossing: Mapped[bool] = mapped_column(Boolean, default=True)
    pedestrian_walk_sec: Mapped[int] = mapped_column(Integer, default=7)
    pedestrian_clearance_sec: Mapped[int] = mapped_column(Integer, default=6)
    priority_weight: Mapped[float] = mapped_column(Float, default=1.0)
    pixels_per_meter: Mapped[Optional[float]] = mapped_column(Float, nullable=True)  # Only set when calibrated
    stop_line_y_norm: Mapped[float] = mapped_column(Float, default=0.72)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    intersection: Mapped["Intersection"] = relationship(back_populates="roads")
    cameras: Mapped[list["Camera"]] = relationship(back_populates="road")


# ---------------------------------------------------------------------------
# 3. Cameras & Health Records (credentials encrypted at rest!)
# ---------------------------------------------------------------------------
class Camera(Base):
    __tablename__ = "cameras"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    camera_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    intersection_id: Mapped[int] = mapped_column(ForeignKey("intersections.id", ondelete="CASCADE"), nullable=False, index=True)
    road_id: Mapped[Optional[int]] = mapped_column(ForeignKey("roads.id", ondelete="SET NULL"), nullable=True, index=True)
    road_direction: Mapped[str] = mapped_column(String(16), nullable=False, default="N")
    protocol: Mapped[str] = mapped_column(String(20), default="rtsp")  # rtsp | onvif | http | demo
    stream_url_encrypted: Mapped[str] = mapped_column(Text, default="")
    stream_url_masked: Mapped[str] = mapped_column(String(255), default="")
    onvif_host: Mapped[str] = mapped_column(String(120), default="")
    onvif_port: Mapped[int] = mapped_column(Integer, default=80)
    username_encrypted: Mapped[str] = mapped_column(Text, default="")
    password_encrypted: Mapped[str] = mapped_column(Text, default="")
    data_mode: Mapped[str] = mapped_column(String(16), default="live", index=True)  # live | demo

    # Status — NEVER assumed connected just because a URL was saved
    connection_status: Mapped[str] = mapped_column(String(32), default="unverified", index=True)
    # unverified | connected | degraded | disconnected | demo_active | auth_failed
    processing_status: Mapped[str] = mapped_column(String(32), default="idle")
    # idle | running | paused | model_unavailable | error | demo_active
    last_error: Mapped[str] = mapped_column(Text, default="")
    last_frame_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    avg_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    measured_latency_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Processing configuration
    target_fps: Mapped[float] = mapped_column(Float, default=5.0)
    confidence_threshold: Mapped[float] = mapped_column(Float, default=0.35)
    iou_threshold: Mapped[float] = mapped_column(Float, default=0.45)
    roi_polygon: Mapped[list] = mapped_column(
        JSON,
        default=lambda: [[0.18, 0.25], [0.82, 0.25], [0.96, 0.92], [0.04, 0.92]],
    )
    stop_line: Mapped[list] = mapped_column(
        JSON,
        default=lambda: [[0.08, 0.72], [0.92, 0.72]],
    )
    auto_reconnect: Mapped[bool] = mapped_column(Boolean, default=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    intersection: Mapped["Intersection"] = relationship(back_populates="cameras")
    road: Mapped[Optional["Road"]] = relationship(back_populates="cameras")
    health_records: Mapped[list["CameraHealthRecord"]] = relationship(
        back_populates="camera", cascade="all, delete-orphan"
    )


class CameraHealthRecord(Base):
    __tablename__ = "camera_health_records"
    __table_args__ = (Index("ix_cam_health_cam_ts", "camera_id", "checked_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    camera_id: Mapped[int] = mapped_column(ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    latency_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    fps_actual: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    message: Mapped[str] = mapped_column(String(255), default="")
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    camera: Mapped["Camera"] = relationship(back_populates="health_records")


# ---------------------------------------------------------------------------
# 4. Computer Vision Detections & Traffic Time-Series Observations
# ---------------------------------------------------------------------------
class VehicleDetection(Base):
    __tablename__ = "vehicle_detections"
    __table_args__ = (Index("ix_veh_det_cam_ts", "camera_id", "detected_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    camera_id: Mapped[int] = mapped_column(ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False)
    intersection_id: Mapped[int] = mapped_column(ForeignKey("intersections.id", ondelete="CASCADE"), nullable=False, index=True)
    road_direction: Mapped[str] = mapped_column(String(16), nullable=False)
    track_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    vehicle_class: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    bbox: Mapped[list] = mapped_column(JSON, default=list)  # [x1, y1, x2, y2] normalized 0..1
    movement_direction: Mapped[str] = mapped_column(String(24), default="approaching")
    speed_kmph: Mapped[Optional[float]] = mapped_column(Float, nullable=True)  # Only if calibrated
    in_roi: Mapped[bool] = mapped_column(Boolean, default=True)
    data_mode: Mapped[str] = mapped_column(String(16), default="live", index=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class TrafficObservation(Base):
    """Aggregated road-level observation (ideal TimescaleDB hypertable in PostgreSQL)."""

    __tablename__ = "traffic_observations"
    __table_args__ = (
        Index("ix_obs_int_dir_ts", "intersection_id", "road_direction", "observed_at"),
        Index("ix_obs_mode_ts", "data_mode", "observed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    intersection_id: Mapped[int] = mapped_column(ForeignKey("intersections.id", ondelete="CASCADE"), nullable=False)
    road_id: Mapped[Optional[int]] = mapped_column(ForeignKey("roads.id", ondelete="SET NULL"), nullable=True)
    road_direction: Mapped[str] = mapped_column(String(16), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    # Counts by Indian road class
    motorcycle_count: Mapped[int] = mapped_column(Integer, default=0)
    scooter_count: Mapped[int] = mapped_column(Integer, default=0)
    car_count: Mapped[int] = mapped_column(Integer, default=0)
    auto_rickshaw_count: Mapped[int] = mapped_column(Integer, default=0)
    bus_count: Mapped[int] = mapped_column(Integer, default=0)
    truck_count: Mapped[int] = mapped_column(Integer, default=0)
    bicycle_count: Mapped[int] = mapped_column(Integer, default=0)
    pedestrian_count: Mapped[int] = mapped_column(Integer, default=0)
    total_vehicles: Mapped[int] = mapped_column(Integer, default=0)
    pcu_total: Mapped[float] = mapped_column(Float, default=0.0)

    # Derived density metrics
    occupancy_pct: Mapped[float] = mapped_column(Float, default=0.0)
    queue_length_m: Mapped[float] = mapped_column(Float, default=0.0)
    queue_vehicle_count: Mapped[int] = mapped_column(Integer, default=0)
    arrival_rate_per_min: Mapped[float] = mapped_column(Float, default=0.0)
    flow_rate_pcu_hr: Mapped[float] = mapped_column(Float, default=0.0)
    avg_speed_kmph: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    estimated_wait_sec: Mapped[float] = mapped_column(Float, default=0.0)
    congestion_score: Mapped[float] = mapped_column(Float, default=0.0)  # 0..100 composite index
    congestion_level: Mapped[str] = mapped_column(String(16), default="LOW", index=True)
    demand_trend: Mapped[str] = mapped_column(String(16), default="stable")  # rising | stable | falling
    weather_condition: Mapped[str] = mapped_column(String(32), default="clear")  # clear | rain | fog | night
    emergency_vehicle_present: Mapped[bool] = mapped_column(Boolean, default=False)
    is_calibrated: Mapped[bool] = mapped_column(Boolean, default=False)
    data_mode: Mapped[str] = mapped_column(String(16), default="demo")


class TrafficDensityRecord(Base):
    """Latest materialized road density snapshot for fast command-centre queries."""

    __tablename__ = "traffic_density_records"
    __table_args__ = (UniqueConstraint("intersection_id", "road_direction", name="uq_density_int_dir"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    intersection_id: Mapped[int] = mapped_column(ForeignKey("intersections.id", ondelete="CASCADE"), nullable=False, index=True)
    road_direction: Mapped[str] = mapped_column(String(16), nullable=False)
    total_vehicles: Mapped[int] = mapped_column(Integer, default=0)
    count_last_1m: Mapped[int] = mapped_column(Integer, default=0)
    count_last_5m: Mapped[int] = mapped_column(Integer, default=0)
    pcu_total: Mapped[float] = mapped_column(Float, default=0.0)
    category_breakdown: Mapped[dict] = mapped_column(JSON, default=dict)
    occupancy_pct: Mapped[float] = mapped_column(Float, default=0.0)
    queue_length_m: Mapped[float] = mapped_column(Float, default=0.0)
    arrival_rate_per_min: Mapped[float] = mapped_column(Float, default=0.0)
    flow_rate_pcu_hr: Mapped[float] = mapped_column(Float, default=0.0)
    avg_speed_kmph: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    estimated_wait_sec: Mapped[float] = mapped_column(Float, default=0.0)
    congestion_score: Mapped[float] = mapped_column(Float, default=0.0)
    congestion_level: Mapped[str] = mapped_column(String(16), default="LOW")
    demand_trend: Mapped[str] = mapped_column(String(16), default="stable")
    emergency_vehicle_present: Mapped[bool] = mapped_column(Boolean, default=False)
    data_mode: Mapped[str] = mapped_column(String(16), default="demo")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


# ---------------------------------------------------------------------------
# 5. Signal Controllers, Phases, Events & Command Audit Logs
# ---------------------------------------------------------------------------
class SignalController(Base):
    __tablename__ = "signal_controllers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    controller_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    intersection_id: Mapped[int] = mapped_column(
        ForeignKey("intersections.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    protocol: Mapped[str] = mapped_column(String(32), default="simulated")  # simulated | ntcip | rest_authorized
    endpoint_masked: Mapped[str] = mapped_column(String(255), default="internal://simulator")
    endpoint_encrypted: Mapped[str] = mapped_column(Text, default="")
    control_mode: Mapped[str] = mapped_column(String(24), default="adaptive")
    # adaptive | fixed_fallback | manual_override | offline
    physical_enabled: Mapped[bool] = mapped_column(Boolean, default=False)  # Always False until authority sign-off
    comm_status: Mapped[str] = mapped_column(String(24), default="simulated_online")
    # simulated_online | online | degraded | fault | disconnected | disabled
    active_phase_code: Mapped[str] = mapped_column(String(24), default="N_GREEN")
    active_road_direction: Mapped[str] = mapped_column(String(16), default="N")
    signal_color: Mapped[str] = mapped_column(String(16), default="GREEN")  # GREEN | YELLOW | ALL_RED
    remaining_sec: Mapped[int] = mapped_column(Integer, default=30)
    allocated_green_sec: Mapped[int] = mapped_column(Integer, default=30)
    recommended_phase_code: Mapped[str] = mapped_column(String(24), default="E_GREEN")
    recommended_green_sec: Mapped[int] = mapped_column(Integer, default=25)
    next_phase_code: Mapped[str] = mapped_column(String(24), default="E_GREEN")
    last_command_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_ack_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_heartbeat_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), default=utcnow)
    total_adjustments_today: Mapped[int] = mapped_column(Integer, default=0)
    fallback_reason: Mapped[str] = mapped_column(String(255), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    intersection: Mapped["Intersection"] = relationship(back_populates="controller")
    phases: Mapped[list["SignalPhase"]] = relationship(back_populates="controller", cascade="all, delete-orphan")


class SignalPhase(Base):
    __tablename__ = "signal_phases"
    __table_args__ = (UniqueConstraint("controller_id", "phase_code", name="uq_phase_ctrl_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    controller_id: Mapped[int] = mapped_column(ForeignKey("signal_controllers.id", ondelete="CASCADE"), nullable=False, index=True)
    phase_code: Mapped[str] = mapped_column(String(24), nullable=False)  # N_GREEN, S_GREEN, E_GREEN, W_GREEN
    road_directions: Mapped[list] = mapped_column(JSON, default=list)  # e.g. ["N"]
    conflicts_with: Mapped[list] = mapped_column(JSON, default=list)  # phases that may NEVER be green concurrently
    min_green_sec: Mapped[int] = mapped_column(Integer, default=12)
    max_green_sec: Mapped[int] = mapped_column(Integer, default=75)
    default_green_sec: Mapped[int] = mapped_column(Integer, default=30)
    yellow_sec: Mapped[int] = mapped_column(Integer, default=4)
    all_red_sec: Mapped[int] = mapped_column(Integer, default=2)
    pedestrian_walk_sec: Mapped[int] = mapped_column(Integer, default=7)
    pedestrian_clearance_sec: Mapped[int] = mapped_column(Integer, default=6)
    sequence_order: Mapped[int] = mapped_column(Integer, default=0)

    controller: Mapped["SignalController"] = relationship(back_populates="phases")


class SignalEvent(Base):
    __tablename__ = "signal_events"
    __table_args__ = (Index("ix_sig_evt_int_ts", "intersection_id", "occurred_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    intersection_id: Mapped[int] = mapped_column(ForeignKey("intersections.id", ondelete="CASCADE"), nullable=False)
    controller_id: Mapped[int] = mapped_column(ForeignKey("signal_controllers.id", ondelete="CASCADE"), nullable=False)
    phase_code: Mapped[str] = mapped_column(String(24), nullable=False)
    road_direction: Mapped[str] = mapped_column(String(16), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)  # GREEN | YELLOW | ALL_RED | FALLBACK
    duration_sec: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(255), default="")
    action_origin: Mapped[str] = mapped_column(String(24), default="simulated")  # simulated | recommended | physical | manual_simulated
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class SignalCommandLog(Base):
    """Immutable audit trail of every adaptive recommendation, override, and controller ACK."""

    __tablename__ = "signal_command_logs"
    __table_args__ = (Index("ix_sig_cmd_int_ts", "intersection_id", "requested_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    intersection_id: Mapped[int] = mapped_column(ForeignKey("intersections.id", ondelete="CASCADE"), nullable=False)
    controller_id: Mapped[int] = mapped_column(ForeignKey("signal_controllers.id", ondelete="CASCADE"), nullable=False)
    actor_identity: Mapped[str] = mapped_column(String(120), nullable=False)  # username or 'adaptive_optimizer'
    actor_role: Mapped[str] = mapped_column(String(40), default="system")
    command_type: Mapped[str] = mapped_column(String(32), nullable=False)
    # adaptive_adjust | manual_override | emergency_preemption | safe_fallback | reset_adaptive
    action_classification: Mapped[str] = mapped_column(String(24), default="simulated")
    # simulated | recommended | executed_physical | rejected_safety
    previous_state: Mapped[dict] = mapped_column(JSON, default=dict)
    requested_state: Mapped[dict] = mapped_column(JSON, default=dict)
    safety_passed: Mapped[bool] = mapped_column(Boolean, default=True)
    safety_notes: Mapped[str] = mapped_column(Text, default="")
    controller_ack: Mapped[bool] = mapped_column(Boolean, default=False)
    ack_status: Mapped[str] = mapped_column(String(32), default="pending")  # acknowledged | rejected | timeout | simulated_ack
    ack_latency_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    reason: Mapped[str] = mapped_column(String(255), default="")
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


# ---------------------------------------------------------------------------
# 6. Alerts, Predictions & Historical Reports
# ---------------------------------------------------------------------------
class CongestionAlert(Base):
    __tablename__ = "congestion_alerts"
    __table_args__ = (Index("ix_alerts_status_ts", "status", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    alert_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    intersection_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("intersections.id", ondelete="SET NULL"), nullable=True, index=True
    )
    road_direction: Mapped[str] = mapped_column(String(16), default="ALL")
    category: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    # severe_congestion | unusual_accumulation | camera_disconnect | controller_failure
    # unexpected_signal_state | model_failure | road_blockage | abnormal_pattern
    severity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)  # info | warning | high | critical
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="active", index=True)  # active | acknowledged | resolved
    acknowledged_by: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    resolved_by: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    resolution_notes: Mapped[str] = mapped_column(Text, default="")
    data_mode: Mapped[str] = mapped_column(String(16), default="demo")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class PredictionRecord(Base):
    __tablename__ = "prediction_records"
    __table_args__ = (Index("ix_pred_int_target", "intersection_id", "target_timestamp"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    intersection_id: Mapped[int] = mapped_column(ForeignKey("intersections.id", ondelete="CASCADE"), nullable=False)
    road_direction: Mapped[str] = mapped_column(String(16), default="ALL")
    horizon_minutes: Mapped[int] = mapped_column(Integer, nullable=False)  # 15 | 30 | 60
    predicted_volume: Mapped[float] = mapped_column(Float, nullable=False)
    lower_bound: Mapped[float] = mapped_column(Float, nullable=False)
    upper_bound: Mapped[float] = mapped_column(Float, nullable=False)
    predicted_congestion_score: Mapped[float] = mapped_column(Float, nullable=False)
    predicted_congestion_level: Mapped[str] = mapped_column(String(16), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)  # 0..1
    model_name: Mapped[str] = mapped_column(String(64), nullable=False)
    model_mae: Mapped[float] = mapped_column(Float, default=0.0)
    model_rmse: Mapped[float] = mapped_column(Float, default=0.0)
    model_r2: Mapped[float] = mapped_column(Float, default=0.0)
    training_samples: Mapped[int] = mapped_column(Integer, default=0)
    data_mode: Mapped[str] = mapped_column(String(16), default="demo")
    target_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class WeeklyReport(Base):
    __tablename__ = "weekly_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    report_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    intersection_id: Mapped[Optional[int]] = mapped_column(ForeignKey("intersections.id", ondelete="SET NULL"), nullable=True)
    summary_data: Mapped[dict] = mapped_column(JSON, default=dict)
    generated_by: Mapped[str] = mapped_column(String(120), default="system")
    data_mode: Mapped[str] = mapped_column(String(16), default="demo")
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class MonthlyReport(Base):
    __tablename__ = "monthly_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    report_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    intersection_id: Mapped[Optional[int]] = mapped_column(ForeignKey("intersections.id", ondelete="SET NULL"), nullable=True)
    summary_data: Mapped[dict] = mapped_column(JSON, default=dict)
    generated_by: Mapped[str] = mapped_column(String(120), default="system")
    data_mode: Mapped[str] = mapped_column(String(16), default="demo")
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ---------------------------------------------------------------------------
# 7. Audit Logs & System Settings
# ---------------------------------------------------------------------------
class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_ts_action", "occurred_at", "action"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    username: Mapped[str] = mapped_column(String(120), default="system")
    role_name: Mapped[str] = mapped_column(String(40), default="system")
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(64), default="")
    resource_id: Mapped[str] = mapped_column(String(64), default="")
    ip_address: Mapped[str] = mapped_column(String(64), default="")
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class SystemSetting(Base):
    __tablename__ = "system_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)
    description: Mapped[str] = mapped_column(String(255), default="")
    updated_by: Mapped[str] = mapped_column(String(120), default="system")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
