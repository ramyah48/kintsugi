"""Pre-flight safety rails — these run BEFORE any fault is injected.

Mirrors the risk-tiered gate in sre-copilot: the experiment's
*configuration* decides whether human approval is required, not the AI's
confidence in its own hypothesis. A confident model can still be wrong;
a risk policy can't be talked out of its job.
"""
from .experiments import ExperimentSpec, ExperimentType
from .topology import TOPOLOGY

MAX_AUTO_APPROVE_REPLICA_FRACTION = 0.34  # never auto-kill more than ~1/3 of replicas
MAX_AUTO_APPROVE_LATENCY_MS = 300
MAX_AUTO_APPROVE_CPU_PCT = 60

_ORDER = {"low": 0, "medium": 1, "high": 2}


class BlastRadiusViolation(Exception):
    """Raised when an experiment can't proceed without human approval."""


def assess_risk(spec: ExperimentSpec) -> str:
    """Returns 'low', 'medium', or 'high'."""
    svc = TOPOLOGY.get(spec.target)
    if svc is None:
        raise BlastRadiusViolation(f"Unknown target service: {spec.target}")

    single_point_of_failure = svc.replicas <= 1
    high_value = svc.criticality == "high"
    # A fragile, high-value target is never "low risk" regardless of how
    # small the magnitude looks on paper.
    floor = "medium" if (single_point_of_failure and high_value) else "low"

    def elevate(risk: str) -> str:
        return risk if _ORDER[risk] >= _ORDER[floor] else floor

    if spec.type == ExperimentType.POD_KILL:
        if single_point_of_failure and high_value:
            return "high"
        if spec.magnitude > MAX_AUTO_APPROVE_REPLICA_FRACTION:
            return elevate("medium")
        return elevate("low")

    if spec.type == ExperimentType.NETWORK_LATENCY:
        if spec.magnitude > MAX_AUTO_APPROVE_LATENCY_MS and high_value:
            return "high"
        if spec.magnitude > MAX_AUTO_APPROVE_LATENCY_MS:
            return elevate("medium")
        return elevate(floor)

    if spec.type == ExperimentType.CPU_STRESS:
        if spec.magnitude > MAX_AUTO_APPROVE_CPU_PCT and high_value:
            return "high"
        if spec.magnitude > MAX_AUTO_APPROVE_CPU_PCT:
            return elevate("medium")
        return elevate(floor)

    if spec.type == ExperimentType.NETWORK_PARTITION:
        return "high" if high_value else "medium"

    return "medium"


def preflight_check(spec: ExperimentSpec, approved: bool = False) -> None:
    """Raises BlastRadiusViolation if the experiment can't proceed as-is."""
    risk = assess_risk(spec)
    if risk in ("medium", "high") and not approved:
        raise BlastRadiusViolation(
            f"Experiment '{spec.id}' ({spec.type.value} on '{spec.target}') is "
            f"risk-tier '{risk}' and requires explicit human approval "
            f"(pass approved=True) before it can execute."
        )
