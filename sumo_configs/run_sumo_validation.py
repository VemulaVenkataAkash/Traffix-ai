"""SUMO TraCI Validation Harness for TRAFFIX AI Adaptive Signal Control.

Run inside a SUMO-enabled environment to compare TRAFFIX AI's deterministic weighted
optimizer against a fixed-time baseline on a 4-way Indian mixed-traffic junction
BEFORE proposing any field pilot.

Usage:
    python sumo_configs/run_sumo_validation.py --mode fixed
    python sumo_configs/run_sumo_validation.py --mode adaptive
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))

from app.services.signal.optimizer import AdaptiveSignalOptimizer, ApproachDemand  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["fixed", "adaptive"], default="adaptive")
    parser.add_argument("--steps", type=int, default=1800)
    args = parser.parse_args()

    try:
        import traci  # type: ignore[import-not-found]
    except ImportError:
        print(
            "SUMO / traci is not installed in this Python environment.\n"
            "Install Eclipse SUMO and set SUMO_HOME to run TraCI co-simulation.\n"
            "In the meantime, run the built-in discrete-time benchmark via:\n"
            "  GET /api/signals/benchmark?scenario=indian_asymmetric_peak"
        )
        return

    sumo_cmd = ["sumo", "-c", os.path.join(os.path.dirname(__file__), "indian_junction.sumocfg")]
    traci.start(sumo_cmd)
    optimizer = AdaptiveSignalOptimizer()
    tls_id = "J1"
    phase_map = {"N_GREEN": 0, "E_GREEN": 2, "S_GREEN": 4, "W_GREEN": 6}
    edge_map = {"N": "n_in", "S": "s_in", "E": "e_in", "W": "w_in"}

    waits = []
    served = 0
    for step in range(args.steps):
        traci.simulationStep()
        served += traci.simulation.getArrivedNumber()
        if step % 15 == 0 and args.mode == "adaptive":
            approaches = []
            for d, eid in edge_map.items():
                veh = traci.edge.getLastStepVehicleNumber(eid)
                q = traci.edge.getLastStepHaltingNumber(eid)
                w = traci.edge.getWaitingTime(eid)
                waits.append(w)
                approaches.append(
                    ApproachDemand(
                        phase_code=f"{d}_GREEN",
                        road_direction=d,
                        total_vehicles=veh,
                        pcu_total=veh * 0.9,
                        queue_length_m=q * 4.5,
                        arrival_rate_per_min=veh * 1.4,
                        occupancy_pct=traci.edge.getLastStepOccupancy(eid) * 100.0,
                        waiting_time_sec=w,
                    )
                )
            plan = optimizer.compute_plan(approaches)
            if plan.selected_phase_code in phase_map:
                traci.trafficlight.setPhase(tls_id, phase_map[plan.selected_phase_code])

    avg_wait = sum(waits) / max(1, len(waits))
    print(f"[SUMO {args.mode}] steps={args.steps} served={served} avg_approach_wait={avg_wait:.2f}s")
    traci.close()


if __name__ == "__main__":
    main()
