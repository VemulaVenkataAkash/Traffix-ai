"""Computer Vision vehicle detector & real RTSP/HTTP camera connectivity probe.

CRITICAL HONESTY GUARANTEE:
- Never fabricates AI detections when running in live mode.
- Never reports a camera as 'connected' merely because a stream URL was saved.
- Explicitly reports whether Ultralytics YOLO and OpenCV are installed and whether
  a trained weights file exists on disk.
"""

from dataclasses import dataclass
from pathlib import Path
import socket
import time
from typing import Any, Optional
from urllib.parse import urlparse

from app.core.config import get_settings
from app.core.security import mask_stream_url, redact_secrets_in_text
from app.services.cv.indian_classes import COCO_TO_TRAFFIX_CLASS
from app.services.cv.tracker import RawDetection


@dataclass
class StreamProbeResult:
    reachable: bool
    status: str  # connected | disconnected | auth_failed | demo_active | invalid_url
    latency_ms: Optional[float]
    message: str


def probe_camera_stream(stream_url: str, protocol: str = "rtsp", timeout_sec: float = 3.0) -> StreamProbeResult:
    """Actually verify camera endpoint reachability. Never assumes connectivity."""
    if not stream_url or not stream_url.strip():
        return StreamProbeResult(False, "invalid_url", None, "Stream URL is empty.")

    if stream_url.startswith("demo://") or protocol == "demo":
        return StreamProbeResult(
            True,
            "demo_active",
            1.2,
            "Synthetic demonstration camera feed active (not a physical RTSP stream).",
        )

    parsed = urlparse(stream_url)
    scheme = (parsed.scheme or "").lower()
    if scheme not in {"rtsp", "rtsps", "http", "https"}:
        return StreamProbeResult(
            False,
            "invalid_url",
            None,
            f"Unsupported protocol scheme '{scheme}'. Expected rtsp, rtsps, http, or https.",
        )

    host = parsed.hostname
    if not host:
        return StreamProbeResult(False, "invalid_url", None, "Stream URL does not contain a valid host.")

    default_port = 554 if scheme.startswith("rtsp") else (443 if scheme == "https" else 80)
    port = parsed.port or default_port

    start = time.monotonic()
    try:
        with socket.create_connection((host, port), timeout=timeout_sec) as sock:
            sock.settimeout(timeout_sec)
            if scheme == "rtsp":
                safe_uri = mask_stream_url(stream_url).replace("***:***@", "")
                req = f"OPTIONS {safe_uri} RTSP/1.0\r\nCSeq: 1\r\nUser-Agent: TRAFFIX-AI/1.0\r\n\r\n"
                sock.sendall(req.encode("ascii", errors="ignore"))
                resp = sock.recv(512).decode("ascii", errors="ignore")
                latency = round((time.monotonic() - start) * 1000.0, 1)
                if "401" in resp:
                    return StreamProbeResult(
                        False,
                        "auth_failed",
                        latency,
                        f"RTSP host {host}:{port} responded with 401 Unauthorized. Check camera credentials.",
                    )
                if "RTSP/1." in resp and ("200" in resp or "OK" in resp):
                    return StreamProbeResult(
                        True,
                        "connected",
                        latency,
                        f"RTSP handshake verified at {host}:{port} ({latency} ms).",
                    )
                return StreamProbeResult(
                    False,
                    "disconnected",
                    latency,
                    f"TCP port open at {host}:{port}, but RTSP OPTIONS did not return 200 OK.",
                )
            else:
                latency = round((time.monotonic() - start) * 1000.0, 1)
                return StreamProbeResult(
                    True,
                    "connected",
                    latency,
                    f"HTTP/ONVIF TCP endpoint reachable at {host}:{port} ({latency} ms).",
                )
    except socket.timeout:
        return StreamProbeResult(
            False,
            "disconnected",
            None,
            f"Connection timed out after {timeout_sec:.1f}s connecting to {host}:{port}.",
        )
    except Exception as exc:
        safe_err = redact_secrets_in_text(str(exc))
        return StreamProbeResult(
            False,
            "disconnected",
            None,
            f"Failed to connect to {host}:{port}: {safe_err}",
        )


class YOLOVehicleDetector:
    """Wrapper around Ultralytics YOLO for real Indian traffic vehicle detection."""

    def __init__(self, model_path: Optional[str] = None) -> None:
        settings = get_settings()
        self.model_path = model_path or settings.YOLO_MODEL_PATH
        self._model: Any = None
        self._status: str = "uninitialized"
        self._status_message: str = "Model not loaded yet."
        self._cv2_available = False
        self._ultralytics_available = False
        self._probe_dependencies()

    def _probe_dependencies(self) -> None:
        try:
            import cv2  # type: ignore[import-not-found]  # noqa: F401
            self._cv2_available = True
        except ImportError:
            self._cv2_available = False

        try:
            import ultralytics  # type: ignore[import-not-found]  # noqa: F401
            self._ultralytics_available = True
        except ImportError:
            self._ultralytics_available = False

        if not self._ultralytics_available:
            self._status = "dependencies_missing"
            self._status_message = (
                "Ultralytics YOLO / PyTorch not installed in this runtime. "
                "Install backend/requirements-cv.txt to enable live video inference."
            )
        elif not Path(self.model_path).exists():
            self._status = "weights_missing"
            self._status_message = (
                f"YOLO weights file '{self.model_path}' not found. "
                "Provide a fine-tuned Indian traffic checkpoint (IDD/YOLOv8/YOLO11)."
            )
        else:
            self._status = "ready_to_load"
            self._status_message = f"Ready to load YOLO checkpoint from '{self.model_path}'."

    def load(self) -> bool:
        if not self._ultralytics_available or not Path(self.model_path).exists():
            return False
        try:
            from ultralytics import YOLO  # type: ignore[import-not-found]

            self._model = YOLO(self.model_path)
            self._status = "loaded"
            self._status_message = f"Loaded YOLO model from '{self.model_path}'."
            return True
        except Exception as exc:
            self._status = "error"
            self._status_message = f"Failed to load YOLO model: {exc}"
            return False

    def get_diagnostics(self) -> dict[str, Any]:
        return {
            "status": self._status,
            "message": self._status_message,
            "model_path": self.model_path,
            "weights_present": Path(self.model_path).exists(),
            "opencv_installed": self._cv2_available,
            "ultralytics_installed": self._ultralytics_available,
            "supported_classes": list(COCO_TO_TRAFFIX_CLASS.values()) + ["scooter", "auto_rickshaw"],
            "note": (
                "Standard COCO weights detect 6 of 8 Indian classes; fine-tuning on the "
                "India Driving Dataset (IDD) enables native auto_rickshaw & scooter detection."
            ),
        }

    def detect_frame(self, frame: Any, conf: float = 0.35, iou: float = 0.45) -> list[RawDetection]:
        """Run real YOLO inference on a BGR numpy frame. Raises if model is unavailable."""
        if self._model is None and not self.load():
            raise RuntimeError(f"Live CV inference unavailable: {self._status_message}")

        h, w = frame.shape[:2]
        results = self._model.predict(source=frame, conf=conf, iou=iou, verbose=False)
        detections: list[RawDetection] = []
        if not results:
            return detections

        names = getattr(self._model, "names", {})
        for box in results[0].boxes:
            cls_id = int(box.cls[0].item())
            raw_name = str(names.get(cls_id, "")).lower()
            if raw_name in {"auto_rickshaw", "autorickshaw", "rickshaw", "tuktuk"}:
                cls_key = "auto_rickshaw"
            elif raw_name == "scooter":
                cls_key = "scooter"
            else:
                cls_key = COCO_TO_TRAFFIX_CLASS.get(cls_id, "")
            if not cls_key:
                continue
            x1, y1, x2, y2 = box.xyxy[0].tolist()
            detections.append(
                RawDetection(
                    vehicle_class=cls_key,
                    confidence=round(float(box.conf[0].item()), 3),
                    bbox=[
                        max(0.0, min(1.0, x1 / w)),
                        max(0.0, min(1.0, y1 / h)),
                        max(0.0, min(1.0, x2 / w)),
                        max(0.0, min(1.0, y2 / h)),
                    ],
                )
            )
        return detections
