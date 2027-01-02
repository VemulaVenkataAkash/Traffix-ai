"""Application settings and configuration for TRAFFIX AI."""

from functools import lru_cache
import os
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_NAME: str = "TRAFFIX AI"
    APP_VERSION: str = "1.0.0"
    ENVIRONMENT: str = "development"  # development | staging | production

    # Operational Mode
    # demo: explicitly labeled synthetic Indian traffic simulation engine for pilot evaluation
    # live: real RTSP camera ingestion + YOLO inference only (never fabricates detections)
    OPERATION_MODE: str = "demo"
    DEMO_SEED_ON_EMPTY: bool = True

    # Safety Gate: MUST stay False until authority approval & hardware safety sign-off
    ENABLE_PHYSICAL_CONTROLLER: bool = False
    CONTROLLER_COMM_TIMEOUT_SEC: float = 3.0
    MAX_STALE_SENSOR_SEC: float = 30.0

    # Security
    SECRET_KEY: str = "traffix-ai-dev-secret-change-in-production-32chars-min"
    CREDENTIAL_ENCRYPTION_KEY: str = ""  # Optional explicit Fernet key; derived from SECRET_KEY if blank
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480
    RATE_LIMIT_REQUESTS_PER_MINUTE: int = 240

    # Database & Cache
    # Production: postgresql+psycopg://traffix:password@db:5432/traffix_ai
    # On Vercel serverless without Postgres attached, fall back to writable /tmp SQLite
    DATABASE_URL: str = (
        "sqlite:////tmp/traffix_ai.db" if os.environ.get("VERCEL") else "sqlite:///./traffix_ai.db"
    )
    REDIS_URL: str = ""  # Optional redis://redis:6379/0

    # CORS
    CORS_ORIGINS: List[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:3001",
    ]

    # Computer Vision Defaults
    YOLO_MODEL_PATH: str = "models/yolov8n.pt"
    CV_DEFAULT_CONFIDENCE: float = 0.35
    CV_DEFAULT_IOU: float = 0.45
    CV_DEFAULT_FPS: float = 5.0
    CV_RECONNECT_BACKOFF_SEC: float = 5.0

    # Indian Traffic PCU (Passenger Car Unit) Weights (IRC:106-1990 adapted for urban junctions)
    PCU_MOTORCYCLE: float = 0.5
    PCU_SCOOTER: float = 0.5
    PCU_BICYCLE: float = 0.5
    PCU_AUTO_RICKSHAW: float = 1.0
    PCU_CAR: float = 1.0
    PCU_BUS: float = 3.0
    PCU_TRUCK: float = 3.0
    PCU_PEDESTRIAN: float = 0.2

    # Density Classification Thresholds (Composite Congestion Index 0..100)
    CONGESTION_MODERATE_THRESHOLD: float = 30.0
    CONGESTION_HIGH_THRESHOLD: float = 58.0
    CONGESTION_SEVERE_THRESHOLD: float = 80.0

    # Adaptive Signal Timing Safety Defaults (seconds)
    DEFAULT_MIN_GREEN_SEC: int = 12
    DEFAULT_MAX_GREEN_SEC: int = 75
    DEFAULT_YELLOW_SEC: int = 4
    DEFAULT_ALL_RED_SEC: int = 2
    DEFAULT_PEDESTRIAN_WALK_SEC: int = 7
    DEFAULT_PEDESTRIAN_CLEARANCE_SEC: int = 6

    # Demo Engine Tick Interval
    DEMO_TICK_INTERVAL_SEC: float = 3.0

    @property
    def pcu_weights(self) -> dict[str, float]:
        return {
            "motorcycle": self.PCU_MOTORCYCLE,
            "scooter": self.PCU_SCOOTER,
            "car": self.PCU_CAR,
            "auto_rickshaw": self.PCU_AUTO_RICKSHAW,
            "bus": self.PCU_BUS,
            "truck": self.PCU_TRUCK,
            "bicycle": self.PCU_BICYCLE,
            "pedestrian": self.PCU_PEDESTRIAN,
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()
