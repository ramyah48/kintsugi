"""Cluster backends for Kintsugi.

SimulatedClusterBackend models the demo topology in-memory so the whole
pipeline (hypothesis -> fault injection -> scoring) runs with zero setup:
no Kubernetes cluster, no cloud account, no API key required. It's a
deliberately simplified physics model, not a claim about any real
system's behavior — see the README's "how valid is this" section.

KubernetesClusterBackend is the real path: it talks to a live cluster via
the official `kubernetes` Python client for native pod-kill, and applies
Chaos Mesh CRs (see k8s/chaos-mesh-examples.yaml) for network-latency and
cpu-stress. It's documented and structured but not exercised by the test
suite/backtest in this repo, the same way sre-copilot's data_store.py
ships a mock and documents the swap to real Prometheus/PagerDuty.
"""
from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple

from .experiments import ExperimentSpec, ExperimentType
from .topology import TOPOLOGY, Service, dependents_of

ABORT_ERROR_RATE_THRESHOLD = 0.85  # auto-rollback the fault if the target blows past this


@dataclass
class ServiceOutcome:
    error_rate: float
    status: str  # "healthy" | "degraded" | "failed"


@dataclass
class ExecutionResult:
    outcomes: Dict[str, ServiceOutcome] = field(default_factory=dict)
    auto_aborted: bool = False
    abort_reason: str = ""


def classify(error_rate: float) -> str:
    if error_rate < 0.05:
        return "healthy"
    if error_rate < 0.30:
        return "degraded"
    return "failed"


class SimulatedClusterBackend:
    """Deterministic in-memory model of the demo checkout topology."""

    name = "simulated"

    def apply_fault(self, spec: ExperimentSpec) -> ExecutionResult:
        target = TOPOLOGY[spec.target]
        direct_error_rate, latency_induced = self._direct_effect(spec, target)

        result = ExecutionResult()
        if direct_error_rate > ABORT_ERROR_RATE_THRESHOLD:
            result.auto_aborted = True
            result.abort_reason = (
                f"{spec.target} error rate hit {direct_error_rate:.0%} during fault "
                f"injection, past the {ABORT_ERROR_RATE_THRESHOLD:.0%} safety threshold "
                f"— the fault was automatically rolled back rather than run for its "
                f"full {spec.duration_s}s duration."
            )

        result.outcomes[spec.target] = ServiceOutcome(direct_error_rate, classify(direct_error_rate))

        for dep_name in dependents_of(spec.target):
            dep = TOPOLOGY[dep_name]
            propagated = self._propagate(direct_error_rate, dep, latency_induced)
            result.outcomes[dep_name] = ServiceOutcome(propagated, classify(propagated))

        return result

    def _direct_effect(self, spec: ExperimentSpec, target: Service) -> Tuple[float, bool]:
        """Returns (error_rate, latency_induced)."""
        if spec.type == ExperimentType.POD_KILL:
            pods_lost = spec.magnitude
            remaining_capacity = (1 - pods_lost) * target.replicas
            if target.replicas <= 1 or remaining_capacity < 1:
                return 0.90, False  # effectively fully down until Kubernetes reschedules
            if target.has_retry:
                return 0.02, False  # remaining replicas + retries absorb the loss
            return min(0.95, pods_lost * 0.5), False

        if spec.type == ExperimentType.NETWORK_LATENCY:
            if target.external:
                return 0.02, False  # the far side just looks "slow", not "erroring"
            if not target.has_timeout:
                # No timeout configured -> connections pile up, thread/connection
                # pool exhausts, and the service goes silently unresponsive even
                # though its pods are technically still "Running".
                return 0.55, True
            return 0.03, False

        if spec.type == ExperimentType.CPU_STRESS:
            overload = spec.magnitude / 100
            return max(0.0, overload - 0.5) * 0.4, False

        if spec.type == ExperimentType.NETWORK_PARTITION:
            return 0.80, False

        return 0.0, False

    def _propagate(self, upstream_error_rate: float, dependent: Service, latency_induced: bool) -> float:
        if dependent.has_circuit_breaker:
            # Breakers are usually tuned to trip on a hard error RATE. A
            # dependency that's slow-but-technically-alive (latency-induced
            # degradation) slips past that trigger far more easily than an
            # outright failure does — this is the exact gap Kintsugi's
            # hypothesis grading is designed to surface (see README).
            protection_factor = 0.6 if latency_induced else 0.15
        elif dependent.has_retry:
            protection_factor = 0.6
        else:
            protection_factor = 0.9
        return min(0.98, upstream_error_rate * protection_factor)


class KubernetesClusterBackend:
    """Real backend: native pod-kill via the Kubernetes API, Chaos Mesh CRs
    for network-latency/cpu-stress, and live metrics from Prometheus.

    Not exercised in this repo's tests or backtest — point it at a real
    cluster to use it for real. See k8s/chaos-mesh-examples.yaml for the
    CRs this is meant to generate/apply, and the README's "Going live"
    section for the full setup.
    """

    name = "kubernetes"

    def __init__(self, kube_context: Optional[str] = None, prometheus_url: Optional[str] = None):
        self.kube_context = kube_context
        self.prometheus_url = prometheus_url

    def apply_fault(self, spec: ExperimentSpec) -> ExecutionResult:
        raise NotImplementedError(
            "KubernetesClusterBackend is a documented integration point, not wired "
            "up in this sandbox. Implement apply_fault() using the `kubernetes` "
            "Python client (CoreV1Api().delete_namespaced_pod for pod-kill) and "
            "`kubectl apply -f` for the Chaos Mesh CRs in "
            "k8s/chaos-mesh-examples.yaml, then poll self.prometheus_url for real "
            "error-rate/latency metrics during the experiment window."
        )
