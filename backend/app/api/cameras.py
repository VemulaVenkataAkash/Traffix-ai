"""Camera Management REST API with encrypted credentials & real connectivity probes.

SECURITY & HONESTY GUARANTEES:
- RTSP credentials are Fernet-encrypted at rest and NEVER returned in any response.
- Cameras default to connection_status='unverified' until actually probed via /test.
- Live camera snapshots never show fabricated vehicle detections.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.core.deps import record_audit_log, require_permission
from app.core.security import decrypt_secret, encrypt_secret, mask_stream_url
from app.db.session import get_db
from app.models.entities import (
    Camera,
    CameraHealthRecord,
    Intersection,
    Road,
    SignalController,
    TrafficDensityRecord,
    User,
)
from app.schemas.api import CameraCreateRequest, CameraUpdateRequest
from app.services.alerts import emit_alert
from app.services.cv.detector import probe_camera_stream
from app.services.demo_engine import render_demo_annotated_frame

router = APIRouter(prefix="/api/cameras", tags=["Cameras"])


def _serialize_camera(db: Session, cam: Camera) -> dict:
    inter = db.query(Intersection).filter(Intersection.id == cam.intersection_id).first()
    return {
        "id": cam.id,
        "camera_code": cam.camera_code,
        "name": cam.name,
        "intersection_id": cam.intersection_id,
        "intersection_name": inter.name if inter else "Unknown",
        "road_direction": cam.road_direction,
        "protocol": cam.protocol,
        "stream_url_masked": cam.stream_url_masked,  # NEVER return raw or decrypted URL!
        "has_credentials": bool(cam.username_encrypted or cam.password_encrypted),
        "onvif_host": cam.onvif_host,
        "onvif_port": cam.onvif_port,
        "data_mode": cam.data_mode,
        "connection_status": cam.connection_status,
        "processing_status": cam.processing_status,
        "last_error": cam.last_error,
        "last_frame_at": cam.last_frame_at.isoformat() if cam.last_frame_at else None,
        "last_verified_at": cam.last_verified_at.isoformat() if cam.last_verified_at else None,
        "avg_confidence": cam.avg_confidence,
        "measured_latency_ms": cam.measured_latency_ms,
        "target_fps": cam.target_fps,
        "confidence_threshold": cam.confidence_threshold,
        "iou_threshold": cam.iou_threshold,
        "roi_polygon": cam.roi_polygon,
        "stop_line": cam.stop_line,
        "auto_reconnect": cam.auto_reconnect,
        "is_enabled": cam.is_enabled,
    }


@router.get("")
def list_cameras(
    intersection_id: int | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(require_permission("view")),
):
    q = db.query(Camera).order_by(Camera.id.asc())
    if intersection_id:
        q = q.filter(Camera.intersection_id == intersection_id)
    return {"cameras": [_serialize_camera(db, c) for c in q.all()]}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_camera(
    payload: CameraCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("cameras_manage")),
):
    inter = db.query(Intersection).filter(Intersection.id == payload.intersection_id).first()
    if not inter:
        raise HTTPException(status_code=404, detail="Intersection not found")
    if db.query(Camera).filter(Camera.camera_code == payload.camera_code.strip().upper()).first():
        raise HTTPException(status_code=409, detail="Camera code already exists")

    road = (
        db.query(Road)
        .filter(Road.intersection_id == inter.id, Road.direction == payload.road_direction)
        .first()
    )
    data_mode = "demo" if payload.protocol == "demo" or payload.stream_url.startswith("demo://") else "live"

    cam = Camera(
        camera_code=payload.camera_code.strip().upper(),
        name=payload.name.strip(),
        intersection_id=inter.id,
        road_id=road.id if road else None,
        road_direction=payload.road_direction,
        protocol=payload.protocol,
        stream_url_encrypted=encrypt_secret(payload.stream_url.strip()),
        stream_url_masked=mask_stream_url(payload.stream_url.strip()),
        username_encrypted=encrypt_secret(payload.username) if payload.username else "",
        password_encrypted=encrypt_secret(payload.password) if payload.password else "",
        onvif_host=payload.onvif_host.strip(),
        onvif_port=payload.onvif_port,
        data_mode=data_mode,
        # Honest default: NEVER assume connected before probing!
        connection_status="unverified",
        processing_status="idle",
        target_fps=payload.target_fps,
        confidence_threshold=payload.confidence_threshold,
        auto_reconnect=payload.auto_reconnect,
        roi_polygon=payload.roi_polygon or [[0.18, 0.25], [0.82, 0.25], [0.96, 0.92], [0.04, 0.92]],
        stop_line=payload.stop_line or [[0.08, 0.72], [0.92, 0.72]],
    )
    db.add(cam)
    db.flush()
    record_audit_log(
        db,
        action="camera_registered",
        user=user,
        resource_type="camera",
        resource_id=cam.camera_code,
        ip_address=request.client.host if request.client else "",
        details={"stream_masked": cam.stream_url_masked, "protocol": cam.protocol, "data_mode": data_mode},
    )
    db.commit()
    return _serialize_camera(db, cam)


@router.put("/{camera_id}")
def update_camera(
    camera_id: int,
    payload: CameraUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("cameras_manage")),
):
    cam = db.query(Camera).filter(Camera.id == camera_id).first()
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")

    if payload.name is not None:
        cam.name = payload.name.strip()
    if payload.road_direction is not None:
        cam.road_direction = payload.road_direction
    if payload.stream_url is not None:
        cam.stream_url_encrypted = encrypt_secret(payload.stream_url.strip())
        cam.stream_url_masked = mask_stream_url(payload.stream_url.strip())
        # URL changed -> must re-verify connectivity!
        cam.connection_status = "unverified"
        cam.last_verified_at = None
    if payload.username is not None:
        cam.username_encrypted = encrypt_secret(payload.username) if payload.username else ""
    if payload.password is not None:
        cam.password_encrypted = encrypt_secret(payload.password) if payload.password else ""
    if payload.target_fps is not None:
        cam.target_fps = payload.target_fps
    if payload.confidence_threshold is not None:
        cam.confidence_threshold = payload.confidence_threshold
    if payload.iou_threshold is not None:
        cam.iou_threshold = payload.iou_threshold
    if payload.auto_reconnect is not None:
        cam.auto_reconnect = payload.auto_reconnect
    if payload.is_enabled is not None:
        cam.is_enabled = payload.is_enabled
    if payload.roi_polygon is not None:
        cam.roi_polygon = payload.roi_polygon
    if payload.stop_line is not None:
        cam.stop_line = payload.stop_line

    record_audit_log(
        db,
        action="camera_updated",
        user=user,
        resource_type="camera",
        resource_id=cam.camera_code,
        ip_address=request.client.host if request.client else "",
        details={"updated_fields": sorted(payload.model_dump(exclude_none=True, exclude={"password", "stream_url", "username"}).keys())},
    )
    db.commit()
    return _serialize_camera(db, cam)


@router.post("/{camera_id}/test")
def test_camera_connection(
    camera_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("cameras_manage")),
):
    """Execute a genuine TCP/RTSP connectivity probe against the encrypted stream URL."""
    cam = db.query(Camera).filter(Camera.id == camera_id).first()
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")

    raw_url = decrypt_secret(cam.stream_url_encrypted)
    result = probe_camera_stream(raw_url, protocol=cam.protocol, timeout_sec=3.0)
    now = datetime.now(timezone.utc)

    cam.connection_status = result.status
    cam.last_verified_at = now
    cam.measured_latency_ms = result.latency_ms
    cam.last_error = "" if result.reachable else result.message
    if result.reachable:
        cam.last_frame_at = now
        cam.processing_status = "demo_active" if cam.data_mode == "demo" else "ready"
    else:
        cam.processing_status = "error"
        emit_alert(
            db,
            intersection_id=cam.intersection_id,
            road_direction=cam.road_direction,
            category="camera_disconnect",
            severity="high",
            title=f"Camera Unreachable — {cam.camera_code}",
            description=result.message,
            data_mode=cam.data_mode,
        )

    db.add(
        CameraHealthRecord(
            camera_id=cam.id,
            status=result.status,
            latency_ms=result.latency_ms,
            fps_actual=cam.target_fps if result.reachable else 0.0,
            message=result.message[:250],
            checked_at=now,
        )
    )
    record_audit_log(
        db,
        action="camera_connection_tested",
        user=user,
        resource_type="camera",
        resource_id=cam.camera_code,
        ip_address=request.client.host if request.client else "",
        details={"reachable": result.reachable, "status": result.status, "latency_ms": result.latency_ms},
    )
    db.commit()

    return {
        "camera_id": cam.id,
        "camera_code": cam.camera_code,
        "reachable": result.reachable,
        "status": result.status,
        "latency_ms": result.latency_ms,
        "message": result.message,
        "checked_at": now.isoformat(),
    }


@router.get("/{camera_id}/health")
def get_camera_health_history(
    camera_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(require_permission("view")),
):
    records = (
        db.query(CameraHealthRecord)
        .filter(CameraHealthRecord.camera_id == camera_id)
        .order_by(CameraHealthRecord.checked_at.desc())
        .limit(40)
        .all()
    )
    return {
        "history": [
            {
                "id": r.id,
                "status": r.status,
                "latency_ms": r.latency_ms,
                "fps_actual": r.fps_actual,
                "message": r.message,
                "checked_at": r.checked_at.isoformat(),
            }
            for r in records
        ]
    }


@router.get("/{camera_id}/snapshot")
def get_camera_snapshot(
    camera_id: int,
    db: Session = Depends(get_db),
):
    """Return JPEG preview frame for a camera.

    For demo cameras: returns a clearly watermarked 'DEMO SIMULATION' annotated frame
    reflecting real DB counts. For live cameras: returns 503 unless live capture exists.
    """
    cam = db.query(Camera).filter(Camera.id == camera_id).first()
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")

    if cam.data_mode != "demo":
        raise HTTPException(
            status_code=503,
            detail=(
                "Live RTSP frame capture requires OpenCV + reachable physical camera stream "
                "and deployed YOLO weights. Never returning synthetic frames for live cameras."
            ),
        )

    density = (
        db.query(TrafficDensityRecord)
        .filter(
            TrafficDensityRecord.intersection_id == cam.intersection_id,
            TrafficDensityRecord.road_direction == cam.road_direction,
        )
        .first()
    )
    ctrl = db.query(SignalController).filter(SignalController.intersection_id == cam.intersection_id).first()
    sig_color = "RED"
    if ctrl and ctrl.active_road_direction == cam.road_direction:
        sig_color = ctrl.signal_color

    frame_bytes = render_demo_annotated_frame(
        camera_name=cam.name,
        road_direction=cam.road_direction,
        signal_color=sig_color,
        roi_polygon=cam.roi_polygon or [],
        category_counts=(density.category_breakdown if density else {}) or {},
        congestion_level=density.congestion_level if density else "LOW",
        congestion_score=density.congestion_score if density else 0.0,
        confidence_threshold=cam.confidence_threshold,
    )
    return Response(
        content=frame_bytes,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store, max-age=0", "X-Traffix-Data-Mode": "demo"},
    )


@router.delete("/{camera_id}")
def delete_camera(
    camera_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("cameras_manage")),
):
    cam = db.query(Camera).filter(Camera.id == camera_id).first()
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")
    code = cam.camera_code
    db.delete(cam)
    record_audit_log(
        db,
        action="camera_deleted",
        user=user,
        resource_type="camera",
        resource_id=code,
        ip_address=request.client.host if request.client else "",
    )
    db.commit()
    return {"status": "deleted", "camera_code": code}
