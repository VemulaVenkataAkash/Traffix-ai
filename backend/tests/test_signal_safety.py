"""Tests for adaptive signal optimizer, safety interlocks, fallback, and benchmark."""

from app.services.signal.controller_gateway import get_controller_adapter
from app.services.signal.optimizer import AdaptiveSignalOptimizer, ApproachDemand
from app.services.signal.safety_supervisor import PhaseSpec, SignalSafetySupervisor
from app.services.signal.simulator import run_benchmark


def _four_way_phases() -> list[PhaseSpec]:
    dirs = ["N", "S", "E", "W"]
    return [
        PhaseSpec(
            phase_code=f"{d}_GREEN",
            road_directions=[d],
            conflicts_with=[f"{o}_GREEN" for o in dirs if o != d],
            min_green_sec=12,
            max_green_sec=75,
            yellow_sec=4,
            all_red_sec=2,
            pedestrian_walk_sec=7,
            pedestrian_clearance_sec=6,
        )
        for d in dirs
    ]


def test_optimizer_prioritizes_heavier_indian_pcu_demand():
    opt = AdaptiveSignalOptimizer()
    approaches = [
        ApproachDemand("N_GREEN", "N", 35, 38.0, 48.0, 28.0, 74.0, 45.0),
        ApproachDemand("S_GREEN", "S", 28, 26.0, 32.0, 21.0, 56.0, 38.0),
        ApproachDemand("E_GREEN", "E", 12, 9.0, 12.0, 9.0, 24.0, 20.0),
        ApproachDemand("W_GREEN", "W", 8, 6.0, 8.0, 6.0, 16.0, 15.0),
    ]
    plan = opt.compute_plan(approaches)
    assert plan.selected_road_direction == "N"
    assert plan.used_safe_fallback is False
    n_green = next(r.recommended_green_sec for r in plan.all_recommendations if r.road_direction == "N")
    w_green = next(r.recommended_green_sec for r in plan.all_recommendations if r.road_direction == "W")
    assert n_green > w_green
    assert 13 <= w_green <= 75  # respects pedestrian walk+clearance floor (7+6=13s)


def test_optimizer_emergency_preemption_wins():
    opt = AdaptiveSignalOptimizer()
    approaches = [
        ApproachDemand("N_GREEN", "N", 40, 42.0, 52.0, 30.0, 80.0, 60.0),
        ApproachDemand("E_GREEN", "E", 6, 6.0, 8.0, 4.0, 15.0, 12.0, emergency_vehicle_present=True),
    ]
    plan = opt.compute_plan(approaches)
    assert plan.selected_road_direction == "E"
    assert plan.recommended_green_sec >= 45


def test_optimizer_safe_fallback_when_sensors_unhealthy():
    opt = AdaptiveSignalOptimizer()
    approaches = [
        ApproachDemand("N_GREEN", "N", 30, 30.0, 40.0, 20.0, 60.0, 40.0, is_sensor_healthy=False),
        ApproachDemand("S_GREEN", "S", 20, 20.0, 25.0, 15.0, 45.0, 30.0, is_sensor_healthy=False),
        ApproachDemand("E_GREEN", "E", 10, 10.0, 12.0, 8.0, 20.0, 15.0, is_sensor_healthy=False),
        ApproachDemand("W_GREEN", "W", 5, 5.0, 6.0, 4.0, 12.0, 10.0, is_sensor_healthy=True),
    ]
    plan = opt.compute_plan(approaches, current_phase_code="N_GREEN")
    assert plan.used_safe_fallback is True
    assert plan.recommended_green_sec == 30


def test_safety_supervisor_blocks_conflicting_greens():
    sup = SignalSafetySupervisor(_four_way_phases())
    ok, violations = sup.validate_simultaneous_greens(["N_GREEN", "E_GREEN"])
    assert ok is False
    assert any("CONFLICT" in v for v in violations)

    res = sup.validate_command(
        current_phase_code="N_GREEN",
        current_signal_color="GREEN",
        requested_phase_code="E_GREEN",
        requested_green_sec=30,
        concurrent_greens=["N_GREEN", "E_GREEN"],
    )
    assert res.approved is False
    assert res.action_classification == "rejected_safety"


def test_safety_supervisor_enforces_pedestrian_floor_and_max_green():
    sup = SignalSafetySupervisor(_four_way_phases())
    low_res = sup.validate_command(
        current_phase_code="N_GREEN",
        current_signal_color="ALL_RED",
        requested_phase_code="S_GREEN",
        requested_green_sec=4,
        clamp_duration=True,
    )
    assert low_res.approved is True
    assert low_res.enforced_green_sec == 13  # 7s walk + 6s clearance
    assert low_res.required_yellow_sec == 4
    assert low_res.required_all_red_sec == 2

    high_res = sup.validate_command(
        current_phase_code="N_GREEN",
        current_signal_color="ALL_RED",
        requested_phase_code="S_GREEN",
        requested_green_sec=200,
        clamp_duration=True,
    )
    assert high_res.approved is True
    assert high_res.enforced_green_sec == 75


def test_physical_controller_locked_by_default():
    sup = SignalSafetySupervisor(_four_way_phases())
    res = sup.validate_command(
        current_phase_code="N_GREEN",
        current_signal_color="ALL_RED",
        requested_phase_code="S_GREEN",
        requested_green_sec=30,
        target_protocol="ntcip",
        controller_physical_enabled=True,
    )
    assert res.approved is False
    assert any("LOCKED" in v for v in res.violations)

    adapter = get_controller_adapter("ntcip")
    ack = adapter.send_phase_command("CTRL-1", "N_GREEN", 30, 4, 2)
    assert ack.acknowledged is False
    assert ack.status == "disabled"


def test_simulated_controller_fault_and_benchmark():
    fault_adapter = get_controller_adapter("simulated", simulate_fault=True)
    ack = fault_adapter.send_phase_command("CTRL-SIM", "N_GREEN", 30, 4, 2)
    assert ack.acknowledged is False
    assert ack.status == "timeout"

    bench = run_benchmark(scenario="indian_asymmetric_peak", duration_sec=600, seed=42)
    assert bench.fixed_time["total_arrived"] == bench.adaptive["total_arrived"]
    assert bench.adaptive["total_throughput"] > 0
    assert bench.fixed_time["avg_wait_time_sec"] > 0
