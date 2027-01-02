"""TRAFFIX AI — FastAPI Application Entrypoint."""

import asyncio
from contextlib import asynccontextmanager
import os

from fastapi import Depends, FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from app.api import admin, alerts, analytics, auth, cameras, dashboard, intersections, predictions, signals
from app.core.config import get_settings
from app.core.deps import check_rate_limit
from app.core.logging import configure_logging
from app.core.security import decode_access_token
from app.db.session import SessionLocal, init_db
from app.services.demo_engine import demo_background_loop, seed_demo_data_if_empty
from app.services.ws_manager import ws_manager

logger = configure_logging()
settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info("Initializing TRAFFIX AI backend (mode=%s, physical_ctrl=%s)...", settings.OPERATION_MODE, settings.ENABLE_PHYSICAL_CONTROLLER)
    init_db()
    db = SessionLocal()
    try:
        seed_demo_data_if_empty(db)
    finally:
        db.close()

    ticker_task = None
    is_serverless = bool(os.environ.get("VERCEL"))
    if settings.ENVIRONMENT != "test" and settings.OPERATION_MODE == "demo" and not is_serverless:
        ticker_task = asyncio.create_task(demo_background_loop())

    try:
        yield
    finally:
        if ticker_task:
            ticker_task.cancel()
            try:
                await ticker_task
            except asyncio.CancelledError:
                pass
        logger.info("TRAFFIX AI backend shut down cleanly.")


app = FastAPI(
    title="TRAFFIX AI API",
    description=(
        "AI-Powered Adaptive Traffic Surveillance & Intelligent Signal Control Platform "
        "engineered for Indian urban road conditions."
    ),
    version=settings.APP_VERSION,
    lifespan=lifespan,
    dependencies=[Depends(check_rate_limit)],
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register domain routers
app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(intersections.router)
app.include_router(cameras.router)
app.include_router(signals.router)
app.include_router(analytics.router)
app.include_router(predictions.router)
app.include_router(alerts.router)
app.include_router(admin.router)


@app.get("/health", tags=["Health"])
def health_check():
    return {
        "status": "healthy",
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "operation_mode": settings.OPERATION_MODE,
        "physical_controller_enabled": settings.ENABLE_PHYSICAL_CONTROLLER,
        "ws_clients": ws_manager.active_count,
    }


@app.websocket("/ws/live")
async def websocket_live(websocket: WebSocket, token: str | None = None):
    """Real-time telemetry WebSocket stream (validates JWT when supplied)."""
    if settings.ENVIRONMENT == "production":
        payload = decode_access_token(token or "")
        if not payload:
            await websocket.close(code=1008)
            return
    elif token:
        if not decode_access_token(token):
            await websocket.close(code=1008)
            return

    await ws_manager.connect(websocket)
    try:
        await websocket.send_json(
            {
                "type": "connected",
                "data": {
                    "service": settings.APP_NAME,
                    "operation_mode": settings.OPERATION_MODE,
                    "message": "Connected to TRAFFIX AI live telemetry feed.",
                },
            }
        )
        while True:
            # Keep alive; ignore client pings gracefully
            await websocket.receive_text()
    except WebSocketDisconnect:
        await ws_manager.disconnect(websocket)
    except Exception:
        await ws_manager.disconnect(websocket)
