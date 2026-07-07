"""Canned experiment suite used by the backtest and the CLI demo.

Four experiments, chosen to tell an honest story rather than a perfect
one: three where the hypothesis holds up, and one (E2) where it doesn't
— because a resilience gap is the actual point of running a chaos
program, not a number to hide.
"""
from kintsugi.experiments import ExperimentSpec, ExperimentType

EXPERIMENTS = [
    ExperimentSpec(
        id="E1", type=ExperimentType.POD_KILL, target="payment-service",
        magnitude=1.0, duration_s=60,
        description=(
            "Kill the only payment-service replica (single point of failure) and "
            "see whether checkout-service's circuit breaker contains the blast radius."
        ),
    ),
    ExperimentSpec(
        id="E2", type=ExperimentType.NETWORK_LATENCY, target="payment-service",
        magnitude=250, duration_s=90,
        description=(
            "Inject 250ms of latency on payment-service's call to payment-gateway "
            "(payment-service has no timeout configured) and see if checkout-service's "
            "circuit breaker still protects it against a slow, not-hard-down, dependency."
        ),
    ),
    ExperimentSpec(
        id="E3", type=ExperimentType.POD_KILL, target="inventory-service",
        magnitude=0.33, duration_s=60,
        description=(
            "Kill 1 of 3 inventory-service replicas; retries should absorb the loss "
            "with no visible impact on checkout-service."
        ),
    ),
    ExperimentSpec(
        id="E4", type=ExperimentType.CPU_STRESS, target="notification-service",
        magnitude=80, duration_s=60,
        description=(
            "Stress notification-service to 80% CPU; it has no dependents, so "
            "degradation should stay isolated."
        ),
    ),
]
