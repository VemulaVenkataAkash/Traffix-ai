"""Pydantic schemas for TRAFFIX AI REST API validation."""

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator


# --- Auth & Users ---
class LoginRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=4, max_length=128)


class UserCreateRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    email: str = Field(min_length=5, max_length=180)
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    role_name: str = Field(pattern="^(super_admin|traffic_operator|analyst|viewer)$")


class UserUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    role_name: Optional[str] = Field(default=None, pattern="^(super_admin|traffic_operator|analyst|viewer)$")
    is_active: Optional[bool] = None
    password: Optional[str] = Field(default=None, min_length=8, max_length=128)


# --- Intersections & Roads ---
class RoadCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    direction: str = Field(pattern="^(N|S|E|W|NE|NW|SE|SW)$")
    effective_width_m: float = Field(default=10.5, ge=3.0, le=40.0)
    nominal_lanes: int = Field(default=3, ge=1, le=8)
    detection_zone_length_m: float = Field(default=65.0, ge=15.0, le=200.0)
    min_green_sec: int = Field(default=12, ge=7, le=60)
    max_green_sec: int = Field(default=75, ge=20, le=180)
    pixels_per_meter: Optional[float] = Field(default=None, gt=0.1, le=200.0)


class IntersectionCreateRequest(BaseModel):
    code: str = Field(min_length=3, max_length=32)
    name: str = Field(min_length=3, max_length=140)
    city: str = Field(default="Bengaluru", max_length=80)
    zone: str = Field(default="Central", max_length=80)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    junction_type: str = Field(default="four_way", pattern="^(four_way|t_junction|roundabout)$")
    data_mode: str = Field(default="demo", pattern="^(demo|live)$")
    notes: str = ""
    roads: list[RoadCreate] = Field(default_factory=list)


# --- Cameras ---
class CameraCreateRequest(BaseModel):
    camera_code: str = Field(min_length=3, max_length=40)
    name: str = Field(min_length=3, max_length=140)
    intersection_id: int
    road_direction: str = Field(pattern="^(N|S|E|W|NE|NW|SE|SW)$")
    protocol: str = Field(default="rtsp", pattern="^(rtsp|onvif|http|demo)$")
    stream_url: str = Field(min_length=5, max_length=512)
    username: str = ""
    password: str = ""
    onvif_host: str = ""
    onvif_port: int = Field(default=80, ge=1, le=65535)
    target_fps: float = Field(default=5.0, ge=0.5, le=30.0)
    confidence_threshold: float = Field(default=0.35, ge=0.1, le=0.95)
    auto_reconnect: bool = True
    roi_polygon: Optional[list[list[float]]] = None
    stop_line: Optional[list[list[float]]] = None

    @field_validator("roi_polygon")
    @classmethod
    def validate_roi(cls, v):
        if v is None:
            return v
        if len(v) < 3 or len(v) > 12:
            raise ValueError("ROI polygon must have between 3 and 12 vertices.")
        for pt in v:
            if len(pt) != 2 or not (0.0 <= pt[0] <= 1.0 and 0.0 <= pt[1] <= 1.0):
                raise ValueError("ROI vertices must be normalized [x, y] pairs in [0, 1].")
        return v


class CameraUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=3, max_length=140)
    road_direction: Optional[str] = Field(default=None, pattern="^(N|S|E|W|NE|NW|SE|SW)$")
    stream_url: Optional[str] = Field(default=None, min_length=5, max_length=512)
    username: Optional[str] = None
    password: Optional[str] = None
    target_fps: Optional[float] = Field(default=None, ge=0.5, le=30.0)
    confidence_threshold: Optional[float] = Field(default=None, ge=0.1, le=0.95)
    iou_threshold: Optional[float] = Field(default=None, ge=0.1, le=0.95)
    auto_reconnect: Optional[bool] = None
    is_enabled: Optional[bool] = None
    roi_polygon: Optional[list[list[float]]] = None
    stop_line: Optional[list[list[float]]] = None


# --- Signal Control ---
class SignalOverrideRequest(BaseModel):
    phase_code: str = Field(min_length=2, max_length=24)
    green_sec: int = Field(ge=5, le=180)
    reason: str = Field(min_length=3, max_length=255)
    is_emergency: bool = False


class SignalModeRequest(BaseModel):
    control_mode: str = Field(pattern="^(adaptive|fixed_fallback)$")
    reason: str = Field(default="Operator requested mode change.", max_length=255)


class EmergencyPriorityRequest(BaseModel):
    road_direction: str = Field(pattern="^(N|S|E|W|NE|NW|SE|SW)$")
    reason: str = Field(default="Emergency vehicle detected on approach.", max_length=255)


# --- Alerts ---
class AlertActionRequest(BaseModel):
    notes: str = Field(default="", max_length=500)


# --- System Settings ---
class SystemSettingUpdateRequest(BaseModel):
    value: dict[str, Any]
    description: Optional[str] = None
