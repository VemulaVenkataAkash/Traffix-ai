"""Transparent, deterministic Adaptive Traffic Signal Optimization Engine.

Calculates safe, fair green phase allocations for Indian urban intersections using:
- PCU-weighted vehicle demand (never raw vehicle count alone)
- Estimated queue length
- Arrival rate (flow pressure)
- Accumulated waiting time (starvation / fairness protection)
- Pedestrian crossing minimum requirements
- Emergency vehicle preemption
- Configurable min_green / max_green safety bounds
"""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ApproachDemand:
    phase_code: str
    road_direction: str
    total_vehicles: int
    pcu_total: float
    queue_length_m: float
    arrival_rate_per_min: float
    occupancy_pct: float
    waiting_time_sec: float
    pedestrian_count: int = 0
    has_pedestrian_crossing: bool = True
    pedestrian_walk_sec: int = 7
    pedestrian_clearance_sec: int = 6
    min_green_sec: int = 12
    max_green_sec: int = 75
    priority_weight: float = 1.0
    emergency_vehicle_present: bool = False
    is_sensor_healthy: bool = True


@dataclass
class PhaseRecommendation:
    phase_code: str
    road_direction: str
    recommended_green_sec: int
    demand_score: float
    priority_rank: int
    score_breakdown: dict[str, float] = field(default_factory=dict)
    reason: str = ""
    emergency_override: bool = False


@dataclass
class OptimizationResult:
    selected_phase_code: str
    selected_road_direction: str
    recommended_green_sec: int
    next_phase_code: str
    cycle_budget_sec: int
    all_recommendations: list[PhaseRecommendation]
    rationale: str
    used_safe_fallback: bool = False


class AdaptiveSignalOptimizer:
    """Weighted demand-based deterministic optimizer with fairness & pedestrian guarantees."""

    def __init__(
        self,
        *,
        weight_pcu: float = 0.34,
        weight_queue: float = 0.24,
        weight_arrival: float = 0.18,
        weight_wait_fairness: float = 0.20,
        weight_pedestrian: float = 0.04,
        max_wait_starvation_sec: float = 110.0,
    ) -> None:
        self.weight_pcu = weight_pcu
        self.weight_queue = weight_queue
        self.weight_arrival = weight_arrival
        self.weight_wait_fairness = weight_wait_fairness
        self.weight_pedestrian = weight_pedestrian
        self.max_wait_starvation_sec = max_wait_starvation_sec

    def compute_plan(
        self,
        approaches: list[ApproachDemand],
        current_phase_code: Optional[str] = None,
        total_yellow_allred_per_phase: int = 6,
    ) -> OptimizationResult:
        if not approaches:
            raise ValueError("Cannot optimize signal timing without at least one road approach.")

        # Check sensor health across approaches — fall back safely if >50% sensors unreliable
        unhealthy_count = sum(1 for a in approaches if not a.is_sensor_healthy)
        if unhealthy_count > len(approaches) / 2:
            fallback_order = sorted(approaches, key=lambda a: a.phase_code)
            curr_idx = next(
                (i for i, a in enumerate(fallback_order) if a.phase_code == current_phase_code),
                -1,
            )
            sel = fallback_order[(curr_idx + 1) % len(fallback_order)]
            nxt = fallback_order[(curr_idx + 2) % len(fallback_order)]
            recs = [
                PhaseRecommendation(
                    phase_code=a.phase_code,
                    road_direction=a.road_direction,
                    recommended_green_sec=max(a.min_green_sec, min(a.max_green_sec, 30)),
                    demand_score=0.0,
                    priority_rank=idx + 1,
                    reason="Safe fixed-time fallback due to unreliable sensor data.",
                )
                for idx, a in enumerate(fallback_order)
            ]
            return OptimizationResult(
                selected_phase_code=sel.phase_code,
                selected_road_direction=sel.road_direction,
                recommended_green_sec=max(sel.min_green_sec, min(sel.max_green_sec, 30)),
                next_phase_code=nxt.phase_code,
                cycle_budget_sec=len(fallback_order) * (30 + total_yellow_allred_per_phase),
                all_recommendations=recs,
                rationale=(
                    f"Fallback active: {unhealthy_count}/{len(approaches)} approach sensors unhealthy. "
                    "Reverting to safe equal fixed-time allocation (30s green)."
                ),
                used_safe_fallback=True,
            )

        # Compute normalized composite demand scores
        scored: list[tuple[ApproachDemand, float, dict[str, float], bool]] = []
        for a in approaches:
            pcu_norm = min(1.0, a.pcu_total / 45.0)
            queue_norm = min(1.0, a.queue_length_m / 65.0)
            arrival_norm = min(1.0, a.arrival_rate_per_min / 35.0)
            wait_norm = min(1.5, a.waiting_time_sec / max(30.0, self.max_wait_starvation_sec))
            ped_norm = min(1.0, a.pedestrian_count / 20.0) if a.has_pedestrian_crossing else 0.0

            base_score = (
                self.weight_pcu * pcu_norm
                + self.weight_queue * queue_norm
                + self.weight_arrival * arrival_norm
                + self.weight_wait_fairness * wait_norm
                + self.weight_pedestrian * ped_norm
            ) * max(0.5, a.priority_weight)

            # Anti-starvation boost if waiting time exceeds threshold
            starvation_boost = 0.35 if a.waiting_time_sec >= self.max_wait_starvation_sec else 0.0
            # Emergency vehicle preemption gets highest deterministic priority
            emg_boost = 2.0 if a.emergency_vehicle_present else 0.0

            total_score = round((base_score + starvation_boost + emg_boost) * 100.0, 1)
            breakdown = {
                "pcu_component": round(self.weight_pcu * pcu_norm * 100.0, 1),
                "queue_component": round(self.weight_queue * queue_norm * 100.0, 1),
                "arrival_component": round(self.weight_arrival * arrival_norm * 100.0, 1),
                "fairness_component": round((self.weight_wait_fairness * wait_norm + starvation_boost) * 100.0, 1),
                "pedestrian_component": round(self.weight_pedestrian * ped_norm * 100.0, 1),
                "emergency_boost": round(emg_boost * 100.0, 1),
            }
            scored.append((a, total_score, breakdown, a.emergency_vehicle_present))

        # Sort descending by demand score
        scored.sort(key=lambda item: item[1], reverse=True)

        # Webster-inspired cycle length clamped to realistic urban range (60..180s)
        total_demand = sum(max(5.0, s[1] - (200.0 if s[3] else 0.0)) for s in scored)
        lost_time = len(approaches) * total_yellow_allred_per_phase
        effective_green_pool = max(
            sum(a.min_green_sec for a in approaches),
            min(156, int(round(48 + total_demand * 0.42))),
        )

        recs: list[PhaseRecommendation] = []
        for rank, (a, score, breakdown, is_emg) in enumerate(scored, start=1):
            ped_floor = (a.pedestrian_walk_sec + a.pedestrian_clearance_sec) if a.has_pedestrian_crossing else 0
            effective_min = max(a.min_green_sec, ped_floor)

            share = max(5.0, score - (200.0 if is_emg else 0.0)) / max(1.0, total_demand)
            raw_green = int(round(share * effective_green_pool))
            if is_emg:
                raw_green = max(raw_green, min(a.max_green_sec, 45))
            green_sec = max(effective_min, min(a.max_green_sec, raw_green))

            reasons = []
            if is_emg:
                reasons.append("Emergency vehicle priority active")
            if a.waiting_time_sec >= self.max_wait_starvation_sec:
                reasons.append(f"Fairness boost (wait {a.waiting_time_sec:.0f}s)")
            if a.pcu_total >= 25:
                reasons.append(f"Heavy PCU load ({a.pcu_total:.1f} PCU)")
            if a.queue_length_m >= 35:
                reasons.append(f"Deep queue ({a.queue_length_m:.0f}m)")
            if green_sec == effective_min and ped_floor > a.min_green_sec:
                reasons.append(f"Pedestrian clearance floor ({ped_floor}s)")
            if not reasons:
                reasons.append(f"Balanced demand ({a.total_vehicles} veh, {a.pcu_total:.1f} PCU)")

            recs.append(
                PhaseRecommendation(
                    phase_code=a.phase_code,
                    road_direction=a.road_direction,
                    recommended_green_sec=green_sec,
                    demand_score=score,
                    priority_rank=rank,
                    score_breakdown=breakdown,
                    reason="; ".join(reasons),
                    emergency_override=is_emg,
                )
            )

        selected = recs[0]
        # Avoid immediately starving the second-highest approach if current phase just finished
        if (
            current_phase_code
            and selected.phase_code == current_phase_code
            and not selected.emergency_override
            and len(recs) > 1
        ):
            # Keep current only if no other road has emergency or starvation waiting
            other_urgent = any(
                (r.emergency_override or next(a for a in approaches if a.phase_code == r.phase_code).waiting_time_sec >= self.max_wait_starvation_sec)
                for r in recs[1:]
            )
            if other_urgent:
                selected = recs[1]

        next_rec = next((r for r in recs if r.phase_code != selected.phase_code), recs[0])
        cycle_budget = sum(r.recommended_green_sec for r in recs) + lost_time

        rationale = (
            f"Prioritizing {selected.road_direction} ({selected.phase_code}) for {selected.recommended_green_sec}s "
            f"[score {selected.demand_score:.1f}] — {selected.reason}. "
            f"Next queued phase: {next_rec.road_direction} ({next_rec.recommended_green_sec}s)."
        )

        return OptimizationResult(
            selected_phase_code=selected.phase_code,
            selected_road_direction=selected.road_direction,
            recommended_green_sec=selected.recommended_green_sec,
            next_phase_code=next_rec.phase_code,
            cycle_budget_sec=cycle_budget,
            all_recommendations=recs,
            rationale=rationale,
            used_safe_fallback=False,
        )
