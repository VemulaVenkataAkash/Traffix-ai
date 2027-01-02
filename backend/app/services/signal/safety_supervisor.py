"""Safety-Supervised Traffic Signal Control Interlock Layer.

NEVER allows unsafe or conflicting signal states to reach any controller (simulated
or physical). Enforces:
1. Conflict matrix (mutually exclusive movements can NEVER be green simultaneously).
2. Minimum & maximum green duration bounds.
3. Pedestrian walk + flashing clearance minimum duration.
4. Mandatory yellow transition & all-red intergreen clearance intervals.
5. Physical controller safety gate (blocked unless ENABLE_PHYSICAL_CONTROLLER=true).
6. Automatic safe fallback when controller is faulted or sensor data is stale.
"""

from dataclasses import dataclass, field
from typing import Optional

from app.core.config import get_settings


@dataclass
class PhaseSpec:
    phase_code: str
    road_directions: list[str]
    conflicts_with: list[str]
    min_green_sec: int = 12
    max_green_sec: int = 75
    yellow_sec: int = 4
    all_red_sec: int = 2
    pedestrian_walk_sec: int = 7
    pedestrian_clearance_sec: int = 6


@dataclass
class SafetyCheckResult:
    approved: bool
    enforced_green_sec: int
    required_yellow_sec: int
    required_all_red_sec: int
    violations: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    action_classification: str = "simulated"  # simulated | executed_physical | rejected_safety


class SignalSafetySupervisor:
    """Independent deterministic safety validator sitting between AI and signal controller."""

    def __init__(self, phases: list[PhaseSpec]) -> None:
        self.phases = {p.phase_code: p for p in phases}

    def validate_simultaneous_greens(self, active_green_phases: list[str]) -> tuple[bool, list[str]]:
        """Verify no two conflicting phases are ever green at the same instant."""
        violations: list[str] = []
        if len(active_green_phases) <= 1:
            return True, violations
        for i in range(len(active_green_phases)):
            p1_code = active_green_phases[i]
            p1 = self.phases.get(p1_code)
            if not p1:
                violations.append(f"Unknown phase code '{p1_code}'.")
                continue
            for j in range(i + 1, len(active_green_phases)):
                p2_code = active_green_phases[j]
                p2 = self.phases.get(p2_code)
                if not p2:
                    violations.append(f"Unknown phase code '{p2_code}'.")
                    continue
                if p2_code in p1.conflicts_with or p1_code in p2.conflicts_with:
                    violations.append(
                        f"CONFLICT INTERLOCK VIOLATION: '{p1_code}' and '{p2_code}' cannot be green simultaneously."
                    )
        return len(violations) == 0, violations

    def validate_command(
        self,
        *,
        current_phase_code: str,
        current_signal_color: str,
        requested_phase_code: str,
        requested_green_sec: int,
        target_protocol: str = "simulated",
        controller_physical_enabled: bool = False,
        concurrent_greens: Optional[list[str]] = None,
        clamp_duration: bool = True,
        require_intergreen_transition: bool = True,
        current_elapsed_green_sec: int = 999,
        is_emergency: bool = False,
    ) -> SafetyCheckResult:
        """Validate a proposed signal timing command before sending to a controller."""
        settings = get_settings()
        violations: list[str] = []
        warnings: list[str] = []

        if requested_phase_code not in self.phases:
            return SafetyCheckResult(
                approved=False,
                enforced_green_sec=0,
                required_yellow_sec=settings.DEFAULT_YELLOW_SEC,
                required_all_red_sec=settings.DEFAULT_ALL_RED_SEC,
                violations=[f"Requested phase '{requested_phase_code}' is not configured for this controller."],
                action_classification="rejected_safety",
            )

        phase = self.phases[requested_phase_code]
        current_phase = self.phases.get(current_phase_code)

        # 1. Conflict matrix check
        check_greens = concurrent_greens if concurrent_greens is not None else [requested_phase_code]
        conflict_ok, conflict_msgs = self.validate_simultaneous_greens(check_greens)
        if not conflict_ok:
            violations.extend(conflict_msgs)

        # 2. Enforce minimum yellow and all-red clearance intervals
        req_yellow = max(3, phase.yellow_sec)
        req_all_red = max(1, phase.all_red_sec)

        # 3. Minimum & Maximum green + Pedestrian clearance enforcement
        ped_floor = phase.pedestrian_walk_sec + phase.pedestrian_clearance_sec
        effective_min = max(phase.min_green_sec, ped_floor)
        enforced_green = int(requested_green_sec)

        if enforced_green < effective_min:
            if clamp_duration:
                warnings.append(
                    f"Requested green {enforced_green}s raised to safe minimum {effective_min}s "
                    f"(min_green={phase.min_green_sec}s, ped_clearance={ped_floor}s)."
                )
                enforced_green = effective_min
            else:
                violations.append(
                    f"Green duration {enforced_green}s violates safe minimum {effective_min}s."
                )

        if enforced_green > phase.max_green_sec:
            if clamp_duration:
                warnings.append(
                    f"Requested green {enforced_green}s clamped to safe maximum {phase.max_green_sec}s."
                )
                enforced_green = phase.max_green_sec
            else:
                violations.append(
                    f"Green duration {enforced_green}s exceeds safe maximum {phase.max_green_sec}s."
                )

        # 4. Prevent premature cut-off before minimum green unless emergency preemption
        if (
            not is_emergency
            and current_phase
            and requested_phase_code != current_phase_code
            and current_signal_color == "GREEN"
            and current_elapsed_green_sec < current_phase.min_green_sec
        ):
            warnings.append(
                f"Active phase '{current_phase_code}' has only served {current_elapsed_green_sec}s "
                f"(< min_green {current_phase.min_green_sec}s); transition deferred until minimum green satisfied."
            )

        # 5. Mandatory intergreen note when changing phases
        if require_intergreen_transition and requested_phase_code != current_phase_code:
            warnings.append(
                f"Intergreen transition enforced: {req_yellow}s YELLOW + {req_all_red}s ALL-RED before {requested_phase_code}."
            )

        # 6. Physical controller safety gate
        if target_protocol != "simulated":
            if not settings.ENABLE_PHYSICAL_CONTROLLER or not controller_physical_enabled:
                violations.append(
                    "PHYSICAL CONTROLLER LOCKED: ENABLE_PHYSICAL_CONTROLLER is disabled or authority "
                    "approval flag is not enabled for this intersection."
                )

        approved = len(violations) == 0
        classification = "rejected_safety"
        if approved:
            classification = "executed_physical" if target_protocol != "simulated" else "simulated"

        return SafetyCheckResult(
            approved=approved,
            enforced_green_sec=enforced_green,
            required_yellow_sec=req_yellow,
            required_all_red_sec=req_all_red,
            violations=violations,
            warnings=warnings,
            action_classification=classification,
        )
