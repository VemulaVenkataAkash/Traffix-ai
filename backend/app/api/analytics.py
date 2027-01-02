"""Historical Analytics & Weekly/Monthly Report Export API (PDF / CSV / Excel)."""

from datetime import datetime, timezone
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.core.deps import record_audit_log, require_permission
from app.db.session import get_db
from app.models.entities import MonthlyReport, User, WeeklyReport
from app.services.reports import (
    build_report_data,
    export_report_csv,
    export_report_excel,
    export_report_pdf,
    resolve_date_range,
)

router = APIRouter(prefix="/api/analytics", tags=["Analytics & Reports"])


@router.get("/report")
def get_analytics_report(
    preset: str = "last_7_days",
    report_type: str = "weekly",
    intersection_id: int | None = None,
    vehicle_category: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(require_permission("analytics")),
):
    p_start, p_end = resolve_date_range(preset, start_date, end_date)
    data = build_report_data(
        db,
        period_start=p_start,
        period_end=p_end,
        intersection_id=intersection_id,
        vehicle_category=vehicle_category,
        report_type=report_type,
    )
    return data


@router.post("/report/save")
def save_report_snapshot(
    request: Request,
    report_type: str = "weekly",
    preset: str = "last_7_days",
    intersection_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("reports_export")),
):
    p_start, p_end = resolve_date_range(preset)
    data = build_report_data(
        db,
        period_start=p_start,
        period_end=p_end,
        intersection_id=intersection_id,
        report_type=report_type,
    )
    mode = data["data_modes_present"][0] if data["data_modes_present"] else "demo"
    code = f"{'WK' if report_type == 'weekly' else 'MO'}-{secrets.token_hex(3).upper()}"
    if report_type == "monthly":
        row = MonthlyReport(
            report_code=code,
            period_start=p_start,
            period_end=p_end,
            intersection_id=intersection_id,
            summary_data=data["summary"],
            generated_by=user.username,
            data_mode=mode,
            generated_at=datetime.now(timezone.utc),
        )
    else:
        row = WeeklyReport(
            report_code=code,
            period_start=p_start,
            period_end=p_end,
            intersection_id=intersection_id,
            summary_data=data["summary"],
            generated_by=user.username,
            data_mode=mode,
            generated_at=datetime.now(timezone.utc),
        )
    db.add(row)
    record_audit_log(
        db,
        action="report_saved",
        user=user,
        resource_type=f"{report_type}_report",
        resource_id=code,
        ip_address=request.client.host if request.client else "",
    )
    db.commit()
    return {"status": "saved", "report_code": code, "report_type": report_type}


@router.get("/report/export")
def export_analytics_report(
    request: Request,
    fmt: str = "csv",
    preset: str = "last_7_days",
    report_type: str = "weekly",
    intersection_id: int | None = None,
    vehicle_category: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("reports_export")),
):
    fmt = fmt.lower().strip()
    if fmt not in {"csv", "excel", "xlsx", "pdf"}:
        raise HTTPException(status_code=400, detail="Unsupported export format. Use csv, excel, or pdf.")

    p_start, p_end = resolve_date_range(preset, start_date, end_date)
    data = build_report_data(
        db,
        period_start=p_start,
        period_end=p_end,
        intersection_id=intersection_id,
        vehicle_category=vehicle_category,
        report_type=report_type,
    )
    record_audit_log(
        db,
        action="report_exported",
        user=user,
        resource_type="report",
        resource_id=f"{report_type}_{fmt}",
        ip_address=request.client.host if request.client else "",
        details={"preset": preset, "intersection_id": intersection_id, "observations": data["observation_count"]},
    )
    db.commit()

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    if fmt == "csv":
        content = export_report_csv(data)
        return Response(
            content=content,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="traffix_ai_{report_type}_{stamp}.csv"'},
        )
    if fmt in {"excel", "xlsx"}:
        content = export_report_excel(data)
        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="traffix_ai_{report_type}_{stamp}.xlsx"'},
        )
    content = export_report_pdf(data)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="traffix_ai_{report_type}_{stamp}.pdf"'},
    )
