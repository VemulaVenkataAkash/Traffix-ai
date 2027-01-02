"""End-to-end API, Security, RBAC, Forecasting & Report Export Tests."""

import os
import tempfile

os.environ["ENVIRONMENT"] = "test"
os.environ["OPERATION_MODE"] = "demo"
_tmp_db = os.path.join(tempfile.gettempdir(), "traffix_ai_test.db")
if os.path.exists(_tmp_db):
    os.remove(_tmp_db)
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db}"

from fastapi.testclient import TestClient  # noqa: E402

from app.core.security import (  # noqa: E402
    decrypt_secret,
    encrypt_secret,
    hash_password,
    mask_stream_url,
    redact_secrets_in_text,
    verify_password,
)
from app.main import app  # noqa: E402


def test_security_helpers():
    pw = "SuperSecret@123"
    h = hash_password(pw)
    assert verify_password(pw, h) is True
    assert verify_password("wrong", h) is False

    raw = "rtsp://admin:MyP@ss@10.0.1.50:554/stream1"
    enc = encrypt_secret(raw)
    assert enc != raw
    assert decrypt_secret(enc) == raw
    masked = mask_stream_url("rtsp://admin:secretpass@10.0.1.50:554/live?token=abc")
    assert "secretpass" not in masked
    assert "token=" not in masked
    redacted = redact_secrets_in_text("Error opening rtsp://cam:pw123@192.168.1.9:554/ch1")
    assert "pw123" not in redacted


def test_full_api_flow_rbac_cameras_signals_reports_exports():
    with TestClient(app) as client:
        # 1. Health check
        h = client.get("/health")
        assert h.status_code == 200
        assert h.json()["physical_controller_enabled"] is False

        # 2. Unauthenticated access blocked
        assert client.get("/api/dashboard/overview").status_code == 401

        # 3. Admin login
        login_res = client.post("/api/auth/login", json={"username": "admin", "password": "TraffixAdmin@2026"})
        assert login_res.status_code == 200
        admin_headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

        # 4. Viewer RBAC enforcement (cannot override signals or manage users)
        viewer_res = client.post("/api/auth/login", json={"username": "viewer", "password": "TraffixView@2026"})
        viewer_headers = {"Authorization": f"Bearer {viewer_res.json()['access_token']}"}
        assert client.get("/api/dashboard/overview", headers=viewer_headers).status_code == 200
        assert client.get("/api/admin/users", headers=viewer_headers).status_code == 403
        assert (
            client.post(
                "/api/signals/intersection/1/override",
                json={"phase_code": "N_GREEN", "green_sec": 30, "reason": "test"},
                headers=viewer_headers,
            ).status_code
            == 403
        )

        # 5. Dashboard & Intersections backed by seeded DB
        ov = client.get("/api/dashboard/overview", headers=admin_headers).json()
        assert ov["kpis"]["active_intersections"] == 4
        assert ov["kpis"]["total_cameras"] == 16
        assert ov["operation_mode"] == "demo"

        ints = client.get("/api/intersections", headers=admin_headers).json()["intersections"]
        first_int_id = ints[0]["id"]

        # 6. Camera registration starts as UNVERIFIED & never leaks password
        cam_res = client.post(
            "/api/cameras",
            json={
                "camera_code": "CAM-TEST-99",
                "name": "Test RTSP Gantry",
                "intersection_id": first_int_id,
                "road_direction": "N",
                "protocol": "rtsp",
                "stream_url": "rtsp://admin:TopSecretPwd@127.0.0.1:55999/h264",
                "username": "admin",
                "password": "TopSecretPwd",
            },
            headers=admin_headers,
        )
        assert cam_res.status_code == 201
        cam = cam_res.json()
        assert cam["connection_status"] == "unverified"
        assert "TopSecretPwd" not in str(cam)

        # Real probe against closed local port must honestly return disconnected
        probe_res = client.post(f"/api/cameras/{cam['id']}/test", headers=admin_headers)
        assert probe_res.status_code == 200
        assert probe_res.json()["reachable"] is False
        assert probe_res.json()["status"] == "disconnected"

        # Live camera snapshot must NOT fabricate synthetic frames
        assert client.get(f"/api/cameras/{cam['id']}/snapshot").status_code == 503

        # Cleanup test camera
        assert client.delete(f"/api/cameras/{cam['id']}", headers=admin_headers).status_code == 200

        # 7. Demo camera snapshot returns real JPEG watermarked preview
        demo_cam = client.get("/api/cameras", headers=admin_headers).json()["cameras"][0]
        snap = client.get(f"/api/cameras/{demo_cam['id']}/snapshot")
        assert snap.status_code == 200
        assert snap.headers["content-type"] == "image/jpeg"
        assert snap.headers.get("x-traffix-data-mode") == "demo"

        # 8. Safety-supervised manual override & fault fallback test
        ov_res = client.post(
            f"/api/signals/intersection/{first_int_id}/override",
            json={"phase_code": "E_GREEN", "green_sec": 5, "reason": "Test floor clamping"},
            headers=admin_headers,
        )
        assert ov_res.status_code == 200
        assert ov_res.json()["enforced_green_sec"] == 13  # clamped to pedestrian clearance floor
        assert ov_res.json()["action_classification"] == "simulated"

        fault_res = client.post(
            f"/api/signals/intersection/{first_int_id}/simulate-fault",
            headers=admin_headers,
        )
        assert fault_res.status_code == 200
        assert fault_res.json()["status"] == "fallback_activated"

        # 9. Benchmark endpoint
        bench = client.get("/api/signals/benchmark?duration_sec=300", headers=admin_headers)
        assert bench.status_code == 200
        assert "improvements" in bench.json()

        # 10. Real ML Predictions
        preds = client.get("/api/predictions", headers=admin_headers).json()
        assert len(preds["predictions"]) == 4

        # 11. Weekly & Monthly Reports + PDF / CSV / Excel exports
        rep = client.get("/api/analytics/report?preset=last_7_days&report_type=weekly", headers=admin_headers)
        assert rep.status_code == 200
        assert rep.json()["observation_count"] > 0

        csv_exp = client.get("/api/analytics/report/export?fmt=csv&preset=last_7_days", headers=admin_headers)
        assert csv_exp.status_code == 200
        assert b"TRAFFIX AI" in csv_exp.content

        xlsx_exp = client.get("/api/analytics/report/export?fmt=xlsx&preset=last_7_days", headers=admin_headers)
        assert xlsx_exp.status_code == 200
        assert xlsx_exp.content[:2] == b"PK"  # valid ZIP/XLSX magic bytes

        pdf_exp = client.get("/api/analytics/report/export?fmt=pdf&preset=last_7_days", headers=admin_headers)
        assert pdf_exp.status_code == 200
        assert pdf_exp.content[:4] == b"%PDF"

        # 12. Audit logs populated
        audits = client.get("/api/admin/audit-logs", headers=admin_headers)
        assert audits.status_code == 200
        assert len(audits.json()["logs"]) >= 3
