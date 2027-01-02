"""Historical Analytics Aggregation & PDF / CSV / Excel Export Service.

All reports are computed strictly from actual stored TrafficObservation and
SignalEvent database rows — never hardcoded values.
"""

import csv
from datetime import datetime, timedelta, timezone
import io
from typing import Optional

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.models.entities import Intersection, SignalCommandLog, TrafficObservation

CATEGORY_COLUMN_MAP = {
    "motorcycle": "motorcycle_count",
    "scooter": "scooter_count",
    "car": "car_count",
    "auto_rickshaw": "auto_rickshaw_count",
    "bus": "bus_count",
    "truck": "truck_count",
    "bicycle": "bicycle_count",
    "pedestrian": "pedestrian_count",
}


def resolve_date_range(
    preset: str = "last_7_days",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> tuple[datetime, datetime]:
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    if preset == "today":
        return today_start, now
    if preset == "yesterday":
        return today_start - timedelta(days=1), today_start
    if preset == "last_30_days":
        return now - timedelta(days=30), now
    if preset == "this_week":
        week_start = today_start - timedelta(days=today_start.weekday())
        return week_start, now
    if preset == "this_month":
        month_start = today_start.replace(day=1)
        return month_start, now
    if preset == "custom" and start_date and end_date:
        try:
            s = datetime.fromisoformat(start_date.replace("Z", "+00:00"))
            e = datetime.fromisoformat(end_date.replace("Z", "+00:00"))
            if s.tzinfo is None:
                s = s.replace(tzinfo=timezone.utc)
            if e.tzinfo is None:
                e = e.replace(tzinfo=timezone.utc)
            if e <= s:
                e = s + timedelta(days=1)
            return s, e
        except ValueError:
            pass
    # Default: last_7_days
    return now - timedelta(days=7), now


def build_report_data(
    db: Session,
    *,
    period_start: datetime,
    period_end: datetime,
    intersection_id: Optional[int] = None,
    vehicle_category: Optional[str] = None,
    report_type: str = "weekly",
) -> dict:
    query = db.query(TrafficObservation).filter(
        TrafficObservation.observed_at >= period_start,
        TrafficObservation.observed_at <= period_end,
    )
    if intersection_id:
        query = query.filter(TrafficObservation.intersection_id == intersection_id)

    observations = query.order_by(TrafficObservation.observed_at.asc()).all()
    intersections = {i.id: i.name for i in db.query(Intersection).all()}

    cmd_query = db.query(SignalCommandLog).filter(
        SignalCommandLog.requested_at >= period_start,
        SignalCommandLog.requested_at <= period_end,
    )
    if intersection_id:
        cmd_query = cmd_query.filter(SignalCommandLog.intersection_id == intersection_id)
    signal_commands_count = cmd_query.count()

    cat_col = CATEGORY_COLUMN_MAP.get(vehicle_category or "", None)

    def _obs_vol(o: TrafficObservation) -> int:
        return int(getattr(o, cat_col)) if cat_col else int(o.total_vehicles)

    # Category totals
    category_totals = {k: 0 for k in CATEGORY_COLUMN_MAP}
    daily_map: dict[str, dict] = {}
    hourly_map: dict[int, list[float]] = {h: [] for h in range(24)}
    heatmap_map: dict[tuple[int, int], list[float]] = {}  # (dow, hour) -> scores
    int_map: dict[int, dict] = {}
    road_map: dict[str, dict] = {}
    cong_freq = {"LOW": 0, "MODERATE": 0, "HIGH": 0, "SEVERE": 0}
    data_modes: set[str] = set()

    total_vol = 0
    total_pcu = 0.0
    wait_sum = 0.0
    cong_sum = 0.0

    for o in observations:
        data_modes.add(o.data_mode)
        v = _obs_vol(o)
        total_vol += v
        total_pcu += float(o.pcu_total)
        wait_sum += float(o.estimated_wait_sec)
        cong_sum += float(o.congestion_score)
        if o.congestion_level in cong_freq:
            cong_freq[o.congestion_level] += 1

        for ck, col in CATEGORY_COLUMN_MAP.items():
            category_totals[ck] += int(getattr(o, col, 0))

        ts = o.observed_at
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        ist_ts = ts + timedelta(hours=5, minutes=30)
        day_key = ist_ts.strftime("%Y-%m-%d")
        hr = ist_ts.hour
        dow = ist_ts.weekday()

        d_entry = daily_map.setdefault(
            day_key,
            {"date": day_key, "vehicles": 0, "pcu": 0.0, "wait_sum": 0.0, "cong_sum": 0.0, "count": 0},
        )
        d_entry["vehicles"] += v
        d_entry["pcu"] += float(o.pcu_total)
        d_entry["wait_sum"] += float(o.estimated_wait_sec)
        d_entry["cong_sum"] += float(o.congestion_score)
        d_entry["count"] += 1

        hourly_map[hr].append(float(v))
        heatmap_map.setdefault((dow, hr), []).append(float(o.congestion_score))

        i_entry = int_map.setdefault(
            o.intersection_id,
            {
                "intersection_id": o.intersection_id,
                "name": intersections.get(o.intersection_id, f"Intersection {o.intersection_id}"),
                "vehicles": 0,
                "cong_sum": 0.0,
                "wait_sum": 0.0,
                "severe_count": 0,
                "count": 0,
            },
        )
        i_entry["vehicles"] += v
        i_entry["cong_sum"] += float(o.congestion_score)
        i_entry["wait_sum"] += float(o.estimated_wait_sec)
        if o.congestion_level == "SEVERE":
            i_entry["severe_count"] += 1
        i_entry["count"] += 1

        r_entry = road_map.setdefault(
            o.road_direction,
            {"direction": o.road_direction, "vehicles": 0, "cong_sum": 0.0, "wait_sum": 0.0, "count": 0},
        )
        r_entry["vehicles"] += v
        r_entry["cong_sum"] += float(o.congestion_score)
        r_entry["wait_sum"] += float(o.estimated_wait_sec)
        r_entry["count"] += 1

    obs_count = len(observations)
    daily_series = [
        {
            "date": d["date"],
            "vehicles": d["vehicles"],
            "pcu_avg": round(d["pcu"] / max(1, d["count"]), 1),
            "avg_wait_sec": round(d["wait_sum"] / max(1, d["count"]), 1),
            "avg_congestion": round(d["cong_sum"] / max(1, d["count"]), 1),
        }
        for d in sorted(daily_map.values(), key=lambda x: x["date"])
    ]

    # Week-over-week grouping for monthly view
    weekly_comparison = []
    if daily_series:
        for idx in range(0, len(daily_series), 7):
            chunk = daily_series[idx : idx + 7]
            weekly_comparison.append(
                {
                    "week": f"Week {idx // 7 + 1}",
                    "start_date": chunk[0]["date"],
                    "end_date": chunk[-1]["date"],
                    "vehicles": sum(c["vehicles"] for c in chunk),
                    "avg_congestion": round(sum(c["avg_congestion"] for c in chunk) / len(chunk), 1),
                    "avg_wait_sec": round(sum(c["avg_wait_sec"] for c in chunk) / len(chunk), 1),
                }
            )

    hourly_profile = [
        {
            "hour": f"{h:02d}:00",
            "hour_num": h,
            "avg_vehicles": round(sum(vals) / len(vals), 1) if vals else 0.0,
        }
        for h, vals in sorted(hourly_map.items())
    ]
    ranked_hours = sorted(hourly_profile, key=lambda x: x["avg_vehicles"], reverse=True)
    peak_hours = [h["hour"] for h in ranked_hours[:3] if h["avg_vehicles"] > 0]
    least_hours = [h["hour"] for h in sorted(hourly_profile, key=lambda x: x["avg_vehicles"])[:3]]

    dow_labels = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    heatmap = []
    for dow in range(7):
        for hr in range(24):
            vals = heatmap_map.get((dow, hr), [])
            heatmap.append(
                {
                    "day": dow_labels[dow],
                    "day_idx": dow,
                    "hour": hr,
                    "avg_congestion": round(sum(vals) / len(vals), 1) if vals else 0.0,
                }
            )

    intersection_stats = sorted(
        [
            {
                "intersection_id": i["intersection_id"],
                "name": i["name"],
                "vehicles": i["vehicles"],
                "avg_congestion": round(i["cong_sum"] / max(1, i["count"]), 1),
                "avg_wait_sec": round(i["wait_sum"] / max(1, i["count"]), 1),
                "severe_count": i["severe_count"],
            }
            for i in int_map.values()
        ],
        key=lambda x: x["avg_congestion"],
        reverse=True,
    )

    road_comparison = sorted(
        [
            {
                "direction": r["direction"],
                "vehicles": r["vehicles"],
                "avg_congestion": round(r["cong_sum"] / max(1, r["count"]), 1),
                "avg_wait_sec": round(r["wait_sum"] / max(1, r["count"]), 1),
            }
            for r in road_map.values()
        ],
        key=lambda x: x["direction"],
    )

    # Trend calculation comparing second half vs first half of period
    growth_pct = 0.0
    if len(daily_series) >= 4:
        mid = len(daily_series) // 2
        first_half = sum(d["vehicles"] for d in daily_series[:mid])
        second_half = sum(d["vehicles"] for d in daily_series[mid:])
        if first_half > 0:
            growth_pct = round(((second_half - first_half) / first_half) * 100.0, 1)

    return {
        "report_type": report_type,
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "intersection_id": intersection_id,
        "intersection_name": intersections.get(intersection_id, "All Intersections") if intersection_id else "All Intersections",
        "vehicle_category_filter": vehicle_category or "all",
        "data_modes_present": sorted(data_modes) if data_modes else [],
        "observation_count": obs_count,
        "summary": {
            "total_vehicles": total_vol,
            "avg_pcu": round(total_pcu / max(1, obs_count), 1),
            "avg_congestion_score": round(cong_sum / max(1, obs_count), 1),
            "avg_wait_time_sec": round(wait_sum / max(1, obs_count), 1),
            "signal_adjustments": signal_commands_count,
            "traffic_growth_pct": growth_pct,
            "peak_hours": peak_hours,
            "least_congested_hours": least_hours,
            "most_congested_intersection": intersection_stats[0]["name"] if intersection_stats else "N/A",
        },
        "category_distribution": [
            {"category": k, "count": v} for k, v in category_totals.items()
        ],
        "congestion_frequency": [
            {"level": k, "count": v} for k, v in cong_freq.items()
        ],
        "daily_series": daily_series,
        "weekly_comparison": weekly_comparison,
        "hourly_profile": hourly_profile,
        "heatmap": heatmap,
        "intersection_stats": intersection_stats,
        "road_comparison": road_comparison,
    }


def export_report_csv(report: dict) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["TRAFFIX AI Traffic Analytics Report"])
    writer.writerow(["Report Type", report["report_type"]])
    writer.writerow(["Intersection", report["intersection_name"]])
    writer.writerow(["Period Start (UTC)", report["period_start"]])
    writer.writerow(["Period End (UTC)", report["period_end"]])
    writer.writerow(["Data Modes", ", ".join(report["data_modes_present"]) or "none"])
    writer.writerow(["Total Observations", report["observation_count"]])
    writer.writerow([])

    writer.writerow(["SUMMARY KPI", "VALUE"])
    for k, v in report["summary"].items():
        writer.writerow([k, ", ".join(v) if isinstance(v, list) else v])
    writer.writerow([])

    writer.writerow(["DAILY TRAFFIC TRENDS"])
    writer.writerow(["Date", "Vehicles", "Avg PCU", "Avg Wait (s)", "Avg Congestion"])
    for d in report["daily_series"]:
        writer.writerow([d["date"], d["vehicles"], d["pcu_avg"], d["avg_wait_sec"], d["avg_congestion"]])
    writer.writerow([])

    writer.writerow(["VEHICLE CATEGORY DISTRIBUTION"])
    writer.writerow(["Category", "Count"])
    for c in report["category_distribution"]:
        writer.writerow([c["category"], c["count"]])
    writer.writerow([])

    writer.writerow(["INTERSECTION PERFORMANCE"])
    writer.writerow(["Intersection", "Vehicles", "Avg Congestion", "Avg Wait (s)", "Severe Events"])
    for i in report["intersection_stats"]:
        writer.writerow([i["name"], i["vehicles"], i["avg_congestion"], i["avg_wait_sec"], i["severe_count"]])

    return buf.getvalue().encode("utf-8")


def export_report_excel(report: dict) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"

    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    ws.append(["TRAFFIX AI — Traffic Analytics Report"])
    ws["A1"].font = Font(size=14, bold=True)
    ws.append(["Report Type", report["report_type"].title()])
    ws.append(["Intersection", report["intersection_name"]])
    ws.append(["Period Start", report["period_start"]])
    ws.append(["Period End", report["period_end"]])
    ws.append(["Data Modes", ", ".join(report["data_modes_present"]) or "none"])
    ws.append([])
    ws.append(["KPI Metric", "Value"])
    for cell in ws[ws.max_row]:
        cell.fill = header_fill
        cell.font = header_font
    for k, v in report["summary"].items():
        ws.append([k.replace("_", " ").title(), ", ".join(v) if isinstance(v, list) else v])

    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["B"].width = 38

    ws_daily = wb.create_sheet("Daily Trends")
    ws_daily.append(["Date", "Vehicles", "Avg PCU", "Avg Wait (sec)", "Avg Congestion (0-100)"])
    for cell in ws_daily[1]:
        cell.fill = header_fill
        cell.font = header_font
    for d in report["daily_series"]:
        ws_daily.append([d["date"], d["vehicles"], d["pcu_avg"], d["avg_wait_sec"], d["avg_congestion"]])

    ws_cat = wb.create_sheet("Vehicle Categories")
    ws_cat.append(["Vehicle Class", "Count"])
    for cell in ws_cat[1]:
        cell.fill = header_fill
        cell.font = header_font
    for c in report["category_distribution"]:
        ws_cat.append([c["category"].replace("_", " ").title(), c["count"]])

    ws_int = wb.create_sheet("Intersections")
    ws_int.append(["Intersection", "Vehicles", "Avg Congestion", "Avg Wait (sec)", "Severe Events"])
    for cell in ws_int[1]:
        cell.fill = header_fill
        cell.font = header_font
    for i in report["intersection_stats"]:
        ws_int.append([i["name"], i["vehicles"], i["avg_congestion"], i["avg_wait_sec"], i["severe_count"]])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_report_pdf(report: dict) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, topMargin=1.8 * cm, bottomMargin=1.8 * cm)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("TitleDark", parent=styles["Title"], textColor=colors.HexColor("#0f172a"))
    h2 = ParagraphStyle("H2Dark", parent=styles["Heading2"], textColor=colors.HexColor("#1e293b"))

    story = [
        Paragraph("TRAFFIX AI — Traffic Analytics Report", title_style),
        Paragraph(
            f"Type: <b>{report['report_type'].title()}</b> | Intersection: <b>{report['intersection_name']}</b><br/>"
            f"Period: {report['period_start'][:10]} to {report['period_end'][:10]} | "
            f"Source Mode: <b>{', '.join(report['data_modes_present']) or 'none'}</b> | "
            f"Observations: {report['observation_count']}",
            styles["Normal"],
        ),
        Spacer(1, 0.5 * cm),
        Paragraph("Executive Summary", h2),
    ]

    summary_rows = [["Metric", "Value"]]
    for k, v in report["summary"].items():
        summary_rows.append([k.replace("_", " ").title(), ", ".join(v) if isinstance(v, list) else str(v)])

    t_sum = Table(summary_rows, colWidths=[8.5 * cm, 7.5 * cm])
    t_sum.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#f8fafc"), colors.white]),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(t_sum)
    story.append(Spacer(1, 0.6 * cm))

    if report["intersection_stats"]:
        story.append(Paragraph("Intersection Performance", h2))
        int_rows = [["Intersection", "Vehicles", "Avg Congestion", "Avg Wait (s)", "Severe"]]
        for i in report["intersection_stats"][:12]:
            int_rows.append(
                [i["name"], str(i["vehicles"]), str(i["avg_congestion"]), str(i["avg_wait_sec"]), str(i["severe_count"])]
            )
        t_int = Table(int_rows, colWidths=[6.2 * cm, 2.4 * cm, 2.8 * cm, 2.5 * cm, 2.1 * cm])
        t_int.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                    ("PADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(t_int)
        story.append(Spacer(1, 0.6 * cm))

    story.append(Paragraph("Vehicle Category Breakdown", h2))
    cat_rows = [["Vehicle Class", "Count"]] + [
        [c["category"].replace("_", " ").title(), str(c["count"])] for c in report["category_distribution"]
    ]
    t_cat = Table(cat_rows, colWidths=[8.5 * cm, 7.5 * cm])
    t_cat.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0071e3")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(t_cat)

    doc.build(story)
    return buf.getvalue()
