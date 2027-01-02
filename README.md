# TRAFFIX AI
### AI-Powered Adaptive Traffic Surveillance & Intelligent Signal Control System (India)

**TRAFFIX AI** is a full-stack, production-oriented smart-city traffic command centre engineered for mixed Indian urban traffic (motorcycles, scooters, auto-rickshaws, cars/SUVs, city buses, trucks/HCVs, bicycles, and pedestrians) with irregular lane discipline, configurable ROI polygons, safety-supervised adaptive signal optimization, real ML forecasting, historical reporting (PDF/CSV/Excel), and role-based administration.

---

## Key Safety & Honesty Principles

1. **Clear Separation of Demo vs Live Mode**: All seeded records are tagged `data_mode='demo'`, and demo camera previews carry a prominent `DEMO SIMULATION` watermark. In `OPERATION_MODE=live`, synthetic telemetry is disabled and live cameras never emit fabricated detections.
2. **Safety-Supervised Signal Control**: A deterministic `SignalSafetySupervisor` enforces conflict-matrix mutual exclusion, min/max green durations, pedestrian walk + clearance floors, and mandatory yellow + all-red intergreen intervals before any command reaches a controller.
3. **Physical Controller Safety Lock**: Hardware adapters (e.g., NTCIP 1202) remain locked behind `ENABLE_PHYSICAL_CONTROLLER=false` until formal traffic authority approval and hardware interlock verification are completed.
4. **Real Camera Connectivity Verification**: Cameras start as `unverified` — status updates only after a real TCP/RTSP handshake probe. Credentials are **Fernet-encrypted at rest** and never returned to the frontend or logged.
5. **Privacy-First**: Strictly aggregate vehicle/traffic analytics. No facial recognition or PII retention.

---

## Architecture

| Layer | Technology |
|---|---|
| Frontend | Next.js 15 (App Router), TypeScript, Tailwind CSS, Recharts, Leaflet, WebSockets |
| Backend API | Python 3.12, FastAPI, SQLAlchemy 2, Pydantic v2, JWT (HS256), scrypt hashing |
| Database | SQLite (zero-config local dev) / **PostgreSQL + TimescaleDB** (Docker production) |
| Cache / PubSub | In-process async hub / **Redis** (Docker production) |
| Computer Vision | Modular Ultralytics YOLO + OpenCV + `ByteTrackLite` multi-object tracker + ROI polygon analyzer |
| Traffic Density | IRC:106-adapted **PCU-weighted** occupancy, queue estimate, flow rate, and composite congestion score |
| Signal Control | Deterministic weighted demand optimizer + `SignalSafetySupervisor` + Simulated & NTCIP controller adapters |
| Forecasting | XGBoost (when installed) / Scikit-learn `GradientBoostingRegressor` trained on real DB history (+15/+30/+60m) |
| Reports | Real SQL aggregations exported to **PDF** (ReportLab), **Excel** (openpyxl), and **CSV** |

---

## Quick Start (Local Development)

### 1. Backend (FastAPI)

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

- API docs (Swagger): `http://localhost:8000/docs`
- Health endpoint: `http://localhost:8000/health`
- Default SQLite database initializes and seeds demo intersections automatically on first start.

### 2. Frontend (Next.js)

```powershell
cd frontend
npm run dev
```

Open `http://localhost:3000`.

### Demo Mode Sign-In Accounts

| Role | Username | Password |
|---|---|---|
| Super Admin | `admin` | `TraffixAdmin@2026` |
| Traffic Operator | `operator` | `TraffixOps@2026` |
| Analyst | `analyst` | `TraffixData@2026` |
| Viewer | `viewer` | `TraffixView@2026` |

---

## Docker Compose Deployment (PostgreSQL + TimescaleDB + Redis)

```bash
cp .env.example .env
# Edit SECRET_KEY and POSTGRES_PASSWORD in .env
docker compose up --build -d
```

For GPU/YOLO live camera inference, install `backend/requirements-cv.txt` and mount your fine-tuned Indian traffic checkpoint (e.g., trained on **IDD — India Driving Dataset**) at `backend/models/yolov8n.pt`.

---

## Running Automated Tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

Tests verify:
- ByteTrack duplicate-count prevention, class majority voting, ROI polygons, and calibrated speed rules
- Indian PCU density & congestion classification (`LOW`/`MODERATE`/`HIGH`/`SEVERE`)
- Signal optimizer prioritization, anti-starvation fairness, pedestrian clearance floor, emergency preemption, and unhealthy-sensor safe fallback
- Safety supervisor conflict matrix, min/max green clamping, yellow/all-red intergreen enforcement, and physical controller lock
- Paired Adaptive vs Fixed-Time simulation benchmark metrics
- Security: scrypt hashing, JWT round-trip, Fernet encryption, RTSP credential masking & log redaction
- End-to-end API, RBAC, camera registration/probe, manual override, ML forecasting, alerts, and PDF/CSV/Excel exports

---

## SUMO Validation

See `sumo_configs/run_sumo_validation.py` for the Eclipse SUMO TraCI co-simulation harness to validate adaptive control against a fixed-time baseline prior to any field pilot.
