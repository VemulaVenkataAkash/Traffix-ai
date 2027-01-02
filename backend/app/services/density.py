"""Traffic Density & Congestion Classification Engine for Indian Urban Roads.

Does NOT rely on raw vehicle count alone. Combines:
1. PCU-weighted road occupancy (handles motorcycles vs buses fairly per IRC:106).
2. Estimated queue length relative to detection zone capacity.
3. Arrival rate relative to saturation flow rate.
4. Movement / speed impedance factor (when calibrated).
"""

from dataclasses import dataclass
from typing import Optional

from app.core.config import get_settings
from app.services.cv.indian_classes import VEHICLE_CLASS_KEYS, get_pcu


@dataclass
class DensityMetrics:
    total_vehicles: int
    pcu_total: float
    category_counts: dict[str, int]
    occupancy_pct: float
    queue_length_m: float
    queue_vehicle_count: int
    arrival_rate_per_min: float
    flow_rate_pcu_hr: float
    avg_speed_kmph: Optional[float]
    estimated_wait_sec: float
    congestion_score: float  # 0..100
    congestion_level: str  # LOW | MODERATE | HIGH | SEVERE
    demand_trend: str  # rising | stable | falling
    is_calibrated: bool


def classify_congestion(
    score: float,
    moderate_thresh: Optional[float] = None,
    high_thresh: Optional[float] = None,
    severe_thresh: Optional[float] = None,
) -> str:
    settings = get_settings()
    mod_t = moderate_thresh if moderate_thresh is not None else settings.CONGESTION_MODERATE_THRESHOLD
    high_t = high_thresh if high_thresh is not None else settings.CONGESTION_HIGH_THRESHOLD
    sev_t = severe_thresh if severe_thresh is not None else settings.CONGESTION_SEVERE_THRESHOLD
    if score >= sev_t:
        return "SEVERE"
    if score >= high_t:
        return "HIGH"
    if score >= mod_t:
        return "MODERATE"
    return "LOW"


def calculate_density(
    category_counts: dict[str, int],
    *,
    occupancy_pct: Optional[float] = None,
    queue_vehicle_count: Optional[int] = None,
    arrival_rate_per_min: float = 0.0,
    prev_score: Optional[float] = None,
    avg_speed_kmph: Optional[float] = None,
    effective_width_m: float = 10.5,
    detection_zone_length_m: float = 65.0,
    saturation_flow_pcu_hr: float = 3600.0,
    is_calibrated: bool = False,
    custom_pcu_weights: Optional[dict[str, float]] = None,
) -> DensityMetrics:
    """Calculate multi-factor Indian urban traffic density metrics."""
    normalized_counts = {k: max(0, int(category_counts.get(k, 0))) for k in VEHICLE_CLASS_KEYS}
    # Pedestrians contribute to crossing pressure & PCU load, excluded from motorized vehicle count
    total_vehicles = sum(v for k, v in normalized_counts.items() if k != "pedestrian")
    pcu_total = round(
        sum(count * get_pcu(cls, custom_pcu_weights) for cls, count in normalized_counts.items()),
        2,
    )

    zone_area_m2 = max(25.0, effective_width_m * detection_zone_length_m)
    if occupancy_pct is None:
        # Estimate footprint occupancy from PCU load (approx 8.5 m^2 equivalent per PCU with spacing)
        raw_occ = (pcu_total * 8.5 / zone_area_m2) * 100.0
        occupancy_pct = round(min(100.0, max(0.0, raw_occ)), 1)
    else:
        occupancy_pct = round(min(100.0, max(0.0, occupancy_pct)), 1)

    if queue_vehicle_count is None:
        queue_vehicle_count = int(round(total_vehicles * (0.45 + 0.45 * (occupancy_pct / 100.0))))

    # Effective queue length in meters (accounts for irregular tight stacking on Indian roads)
    effective_lanes = max(1.0, effective_width_m / 3.2)
    avg_spacing_m = 4.6
    est_queue_m = (pcu_total * avg_spacing_m) / effective_lanes
    queue_length_m = round(min(detection_zone_length_m * 1.35, max(0.0, est_queue_m)), 1)
    queue_ratio = min(1.0, queue_length_m / max(10.0, detection_zone_length_m))

    # Flow rate (PCU/hr) projected from arrival rate & current vehicle mix
    avg_pcu_per_veh = (pcu_total / total_vehicles) if total_vehicles > 0 else 0.9
    flow_rate_pcu_hr = round(max(0.0, arrival_rate_per_min * 60.0 * avg_pcu_per_veh), 1)
    saturation_ratio = min(1.3, flow_rate_pcu_hr / max(600.0, saturation_flow_pcu_hr))

    # Speed impedance factor (free-flow urban Indian road ~35 km/h)
    if avg_speed_kmph is not None:
        speed_impedance = max(0.0, min(1.0, 1.0 - (avg_speed_kmph / 35.0)))
    else:
        # Infer impedance from occupancy when camera lacks metric calibration
        speed_impedance = min(1.0, occupancy_pct / 90.0)

    # Composite Congestion Score (0..100)
    raw_score = (
        0.38 * occupancy_pct
        + 0.28 * (queue_ratio * 100.0)
        + 0.22 * (min(1.0, saturation_ratio) * 100.0)
        + 0.12 * (speed_impedance * 100.0)
    )
    congestion_score = round(min(100.0, max(0.0, raw_score)), 1)
    congestion_level = classify_congestion(congestion_score)

    # Estimate waiting time (Webster-inspired delay approximation in seconds)
    base_wait = 12.0 + 0.55 * congestion_score + 0.65 * queue_length_m
    if congestion_level == "SEVERE":
        base_wait += 18.0
    estimated_wait_sec = round(min(210.0, max(0.0, base_wait if total_vehicles > 0 else 0.0)), 1)

    # Demand trend vs previous cycle
    if prev_score is None:
        demand_trend = "stable"
    elif congestion_score - prev_score >= 4.0:
        demand_trend = "rising"
    elif prev_score - congestion_score >= 4.0:
        demand_trend = "falling"
    else:
        demand_trend = "stable"

    return DensityMetrics(
        total_vehicles=total_vehicles,
        pcu_total=pcu_total,
        category_counts=normalized_counts,
        occupancy_pct=occupancy_pct,
        queue_length_m=queue_length_m,
        queue_vehicle_count=queue_vehicle_count,
        arrival_rate_per_min=round(arrival_rate_per_min, 1),
        flow_rate_pcu_hr=flow_rate_pcu_hr,
        avg_speed_kmph=round(avg_speed_kmph, 1) if avg_speed_kmph is not None else None,
        estimated_wait_sec=estimated_wait_sec,
        congestion_score=congestion_score,
        congestion_level=congestion_level,
        demand_trend=demand_trend,
        is_calibrated=is_calibrated,
    )
