"""Service topology for the Kintsugi demo environment.

This models a small e-commerce checkout flow with one deliberate weak
point (payment-service: a single replica with no retry/timeout/circuit
breaker) so there's something real for chaos experiments to find.

Swap this module for a real service graph (pulled from your service
mesh, a Backstage catalog, or a Kubernetes API discovery pass) when
pointing Kintsugi at an actual cluster — nothing downstream cares where
the topology came from.
"""
from dataclasses import dataclass, field
from typing import List


@dataclass
class Service:
    name: str
    replicas: int
    has_retry: bool
    has_circuit_breaker: bool
    has_timeout: bool
    criticality: str  # "low" | "medium" | "high" | "external"
    depends_on: List[str] = field(default_factory=list)
    external: bool = False


TOPOLOGY = {
    "checkout-service": Service(
        name="checkout-service", replicas=4, has_retry=True,
        has_circuit_breaker=True, has_timeout=True, criticality="high",
        depends_on=["payment-service", "inventory-service"],
    ),
    "payment-service": Service(
        name="payment-service", replicas=1, has_retry=False,
        has_circuit_breaker=False, has_timeout=False, criticality="high",
        depends_on=["payment-gateway"],
    ),
    "inventory-service": Service(
        name="inventory-service", replicas=3, has_retry=True,
        has_circuit_breaker=False, has_timeout=True, criticality="medium",
    ),
    "payment-gateway": Service(
        name="payment-gateway", replicas=2, has_retry=False,
        has_circuit_breaker=False, has_timeout=False, criticality="external",
        external=True,
    ),
    "notification-service": Service(
        name="notification-service", replicas=2, has_retry=True,
        has_circuit_breaker=True, has_timeout=True, criticality="low",
    ),
}


def dependents_of(service_name: str) -> List[str]:
    """Services that directly depend on `service_name`."""
    return [s.name for s in TOPOLOGY.values() if service_name in s.depends_on]
