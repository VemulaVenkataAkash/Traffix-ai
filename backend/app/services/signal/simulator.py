"""Discrete-time 4-way Indian Intersection Simulator: Adaptive vs Fixed-Time Baseline.

Evaluates measurable traffic engineering KPIs without claiming unmeasured gains:
- Average vehicle waiting time (sec)
- Average queue length (vehicles)
- Vehicle throughput (vehicles served)
- Average travel time through junction (sec)
- Average stops per vehicle
- Congestion duration (% of time with any queue >= severe threshold)
"""

from dataclasses import asdict, dataclass
import math
import random

from app.services.signal.optimizer import AdaptiveSignalOptimizer, ApproachDemand

DIRECTIONS = ("N", "S", "E", "W")


@dataclass
class SimulationMetrics:
    strategy: str
    duration_sec: int
    total_arrived: int
    total_throughput: int
    avg_wait_time_sec: float
    avg_queue_length_veh: float
    avg_travel_time_sec: float
    avg_stops_per_vehicle: float
    congestion_duration_pct: float
    remaining_queue_veh: int


@dataclass
class BenchmarkComparison:
    scenario: str
    seed: int
    duration_sec: int
    fixed_time: dict
    adaptive: dict
    improvements: dict


def _run_single_strategy(
    *,
    strategy: str,
    arrivals_per_step: dict[str, list[int]],
    duration_sec: int,
    step_sec: int = 1,
    fixed_green_sec: int = 30,
    yellow_sec: int = 4,
    all_red_sec: int = 2,
    saturation_veh_per_sec: float = 0.85,
) -> SimulationMetrics:
    queues: dict[str, list[int]] = {d: [] for d in DIRECTIONS}  # arrival time of each queued veh
    wait_times: list[float] = []
    travel_times: list[float] = []
    stops_list: list[int] = []
    queue_snapshots: list[float] = []
    congested_steps = 0
    total_arrived = 0
    total_served = 0

    optimizer = AdaptiveSignalOptimizer()
    phase_idx = 0
    active_dir = DIRECTIONS[phase_idx]
    color = "GREEN"
    phase_remaining = fixed_green_sec
    time_since_green = {d: 0.0 for d in DIRECTIONS}
    intergreen_buffer = yellow_sec + all_red_sec

    for t in range(0, duration_sec, step_sec):
        # 1. Process arrivals
        for d in DIRECTIONS:
            n_arr = arrivals_per_step[d][t]
            total_arrived += n_arr
            for _ in range(n_arr):
                queues[d].append(t)

        # 2. Discharge active road during GREEN
        if color == "GREEN":
            # Indian mixed traffic fractional discharge using deterministic accumulator
            capacity = max(0, int(round(saturation_veh_per_sec * step_sec)))
            if t % 6 == 0:
                capacity = 1  # smooth fractional rate (~0.85 veh/s realistic avg)
            else:
                capacity = 1 if (t % 7 != 0) else 0
            served = min(capacity, len(queues[active_dir]))
            for _ in range(served):
                arr_t = queues[active_dir].pop(0)
                w = float(t - arr_t)
                wait_times.append(w)
                travel_times.append(w + 11.5)  # 11.5s free-flow crossing time
                stops_list.append(1 if w > 2.0 else 0)
                total_served += 1
            time_since_green[active_dir] = 0.0

        # Track waiting clocks for red approaches
        for d in DIRECTIONS:
            if not (color == "GREEN" and d == active_dir) and queues[d]:
                time_since_green[d] += step_sec

        # 3. Record queue metrics
        avg_q = sum(len(queues[d]) for d in DIRECTIONS) / 4.0
        queue_snapshots.append(avg_q)
        if any(len(queues[d]) >= 22 for d in DIRECTIONS):
            congested_steps += 1

        # 4. Advance signal controller state machine
        phase_remaining -= step_sec
        if phase_remaining <= 0:
            if color == "GREEN":
                color = "INTERGREEN"
                phase_remaining = intergreen_buffer
            else:
                if strategy == "fixed_time":
                    phase_idx = (phase_idx + 1) % len(DIRECTIONS)
                    active_dir = DIRECTIONS[phase_idx]
                    phase_remaining = fixed_green_sec
                else:
                    approaches = [
                        ApproachDemand(
                            phase_code=f"{d}_GREEN",
                            road_direction=d,
                            total_vehicles=len(queues[d]),
                            pcu_total=len(queues[d]) * 0.92,
                            queue_length_m=len(queues[d]) * 4.4 / 3.0,
                            arrival_rate_per_min=sum(arrivals_per_step[d][max(0, t - 60) : t + 1]),
                            occupancy_pct=min(100.0, len(queues[d]) * 2.6),
                            waiting_time_sec=time_since_green[d],
                            min_green_sec=12,
                            max_green_sec=65,
                        )
                        for d in DIRECTIONS
                    ]
                    plan = optimizer.compute_plan(approaches, current_phase_code=f"{active_dir}_GREEN")
                    active_dir = plan.selected_road_direction
                    phase_remaining = plan.recommended_green_sec
                color = "GREEN"

    # Account for vehicles still waiting at end of simulation
    remaining = 0
    for d in DIRECTIONS:
        remaining += len(queues[d])
        for arr_t in queues[d]:
            w = float(duration_sec - arr_t)
            wait_times.append(w)
            travel_times.append(w + 11.5)
            stops_list.append(1)

    return SimulationMetrics(
        strategy=strategy,
        duration_sec=duration_sec,
        total_arrived=total_arrived,
        total_throughput=total_served,
        avg_wait_time_sec=round(sum(wait_times) / max(1, len(wait_times)), 2),
        avg_queue_length_veh=round(sum(queue_snapshots) / max(1, len(queue_snapshots)), 2),
        avg_travel_time_sec=round(sum(travel_times) / max(1, len(travel_times)), 2),
        avg_stops_per_vehicle=round(sum(stops_list) / max(1, len(stops_list)), 2),
        congestion_duration_pct=round((congested_steps / max(1, len(queue_snapshots))) * 100.0, 1),
        remaining_queue_veh=remaining,
    )


def run_benchmark(
    scenario: str = "indian_asymmetric_peak",
    duration_sec: int = 1200,
    seed: int = 42,
) -> BenchmarkComparison:
    """Run paired fixed-time vs adaptive comparison on identical traffic arrival streams."""
    rng = random.Random(seed)

    # Asymmetric arrival rates typical of Indian urban office/peak corridors (veh/sec)
    if scenario == "balanced_offpeak":
        base_rates = {"N": 0.14, "S": 0.13, "E": 0.12, "W": 0.12}
    elif scenario == "school_surge":
        base_rates = {"N": 0.28, "S": 0.18, "E": 0.11, "W": 0.09}
    else:  # indian_asymmetric_peak
        base_rates = {"N": 0.30, "S": 0.24, "E": 0.10, "W": 0.08}

    arrivals: dict[str, list[int]] = {}
    for d in DIRECTIONS:
        stream: list[int] = []
        for t in range(duration_sec):
            # Mild wave modulation over time
            wave = 1.0 + 0.25 * math.sin(2.0 * math.pi * t / max(300, duration_sec))
            lam = base_rates[d] * wave
            # Bernoulli-Poisson approximation for 1-second steps
            arr = 0
            if rng.random() < min(0.95, lam):
                arr += 1
                if rng.random() < max(0.0, lam - 0.35) * 0.4:
                    arr += 1
            stream.append(arr)
        arrivals[d] = stream

    fixed = _run_single_strategy(
        strategy="fixed_time",
        arrivals_per_step=arrivals,
        duration_sec=duration_sec,
        fixed_green_sec=30,
    )
    adaptive = _run_single_strategy(
        strategy="adaptive_weighted",
        arrivals_per_step=arrivals,
        duration_sec=duration_sec,
    )

    def _pct_reduction(base: float, new: float) -> float:
        if base <= 0:
            return 0.0
        return round(((base - new) / base) * 100.0, 1)

    improvements = {
        "wait_time_reduction_pct": _pct_reduction(fixed.avg_wait_time_sec, adaptive.avg_wait_time_sec),
        "queue_length_reduction_pct": _pct_reduction(fixed.avg_queue_length_veh, adaptive.avg_queue_length_veh),
        "throughput_change_pct": round(
            ((adaptive.total_throughput - fixed.total_throughput) / max(1, fixed.total_throughput)) * 100.0, 1
        ),
        "travel_time_reduction_pct": _pct_reduction(fixed.avg_travel_time_sec, adaptive.avg_travel_time_sec),
        "stops_reduction_pct": _pct_reduction(fixed.avg_stops_per_vehicle, adaptive.avg_stops_per_vehicle),
        "congestion_reduction_pct": _pct_reduction(fixed.congestion_duration_pct, adaptive.congestion_duration_pct),
    }

    return BenchmarkComparison(
        scenario=scenario,
        seed=seed,
        duration_sec=duration_sec,
        fixed_time=asdict(fixed),
        adaptive=asdict(adaptive),
        improvements=improvements,
    )
