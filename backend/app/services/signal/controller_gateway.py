"""Signal Controller Gateway: Simulated Controller & Authorized Physical Interfaces.

Clearly distinguishes simulated controller execution from physical hardware actuation.
Physical adapters remain locked behind ENABLE_PHYSICAL_CONTROLLER=false until formal
traffic authority approval and hardware interlock testing are completed.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
import random
import time

from app.core.config import get_settings


@dataclass
class ControllerAck:
    acknowledged: bool
    status: str  # simulated_ack | acknowledged | rejected | timeout | disabled
    latency_ms: float
    message: str
    is_physical: bool = False


class TrafficControllerAdapter(ABC):
    """Abstract interface for traffic signal controllers."""

    @abstractmethod
    def send_phase_command(
        self,
        controller_code: str,
        phase_code: str,
        green_sec: int,
        yellow_sec: int,
        all_red_sec: int,
    ) -> ControllerAck:
        ...

    @abstractmethod
    def health_check(self, controller_code: str) -> ControllerAck:
        ...


class SimulatedControllerAdapter(TrafficControllerAdapter):
    """Deterministic software simulation of a roadside traffic controller."""

    def __init__(self, simulate_fault: bool = False) -> None:
        self.simulate_fault = simulate_fault

    def send_phase_command(
        self,
        controller_code: str,
        phase_code: str,
        green_sec: int,
        yellow_sec: int,
        all_red_sec: int,
    ) -> ControllerAck:
        if self.simulate_fault:
            return ControllerAck(
                acknowledged=False,
                status="timeout",
                latency_ms=3000.0,
                message=(
                    f"[SIMULATED FAULT] Controller {controller_code} did not acknowledge "
                    f"{phase_code}. Triggering safe fixed-time fallback."
                ),
                is_physical=False,
            )
        latency = round(random.uniform(14.0, 48.0), 1)
        return ControllerAck(
            acknowledged=True,
            status="simulated_ack",
            latency_ms=latency,
            message=(
                f"[SIMULATED] {controller_code} accepted {phase_code} for {green_sec}s "
                f"(intergreen: {yellow_sec}s Y + {all_red_sec}s AR)."
            ),
            is_physical=False,
        )

    def health_check(self, controller_code: str) -> ControllerAck:
        if self.simulate_fault:
            return ControllerAck(False, "timeout", 3000.0, f"[SIMULATED FAULT] {controller_code} unreachable.", False)
        return ControllerAck(True, "simulated_ack", 12.5, f"[SIMULATED] {controller_code} heartbeat OK.", False)


class NTCIPControllerAdapter(TrafficControllerAdapter):
    """Placeholder interface for approved NTCIP 1202 (SNMP) traffic signal controllers.

    Safety-locked until ENABLE_PHYSICAL_CONTROLLER=true AND formal site sign-off.
    """

    def send_phase_command(
        self,
        controller_code: str,
        phase_code: str,
        green_sec: int,
        yellow_sec: int,
        all_red_sec: int,
    ) -> ControllerAck:
        settings = get_settings()
        if not settings.ENABLE_PHYSICAL_CONTROLLER:
            return ControllerAck(
                acknowledged=False,
                status="disabled",
                latency_ms=0.0,
                message=(
                    "Physical NTCIP controller interface is safety-locked "
                    "(ENABLE_PHYSICAL_CONTROLLER=false). Awaiting traffic authority approval."
                ),
                is_physical=True,
            )
        start = time.monotonic()
        # Production deployment integrates pysnmp with NTCIP 1202 OIDs (phaseHold, forceOff, maxGreen)
        return ControllerAck(
            acknowledged=False,
            status="rejected",
            latency_ms=round((time.monotonic() - start) * 1000, 1),
            message=(
                f"NTCIP SNMP transport for {controller_code} requires field MIB mapping "
                "and site-certified hardware interlock configuration."
            ),
            is_physical=True,
        )

    def health_check(self, controller_code: str) -> ControllerAck:
        settings = get_settings()
        if not settings.ENABLE_PHYSICAL_CONTROLLER:
            return ControllerAck(False, "disabled", 0.0, "Physical NTCIP adapter disabled by safety policy.", True)
        return ControllerAck(False, "rejected", 0.0, "NTCIP hardware polling not provisioned.", True)


def get_controller_adapter(protocol: str, simulate_fault: bool = False) -> TrafficControllerAdapter:
    if protocol == "ntcip":
        return NTCIPControllerAdapter()
    return SimulatedControllerAdapter(simulate_fault=simulate_fault)
