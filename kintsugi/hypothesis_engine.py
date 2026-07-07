"""Generates a falsifiable prediction BEFORE a chaos experiment runs.

Two modes, same graceful-degradation pattern as sre-copilot's rca_engine:
an LLM (Claude) reasons over the live topology when ANTHROPIC_API_KEY is
set; otherwise (or if the call fails/times out/returns garbage) a
deterministic heuristic takes over, so the pipeline never goes dark
mid-experiment.
"""
import os
from dataclasses import dataclass, field
from typing import Dict

from .experiments import ExperimentSpec, ExperimentType
from .topology import TOPOLOGY, Service, dependents_of


@dataclass
class Hypothesis:
    predicted: Dict[str, str] = field(default_factory=dict)  # service -> status
    reasoning: str = ""
    confidence: float = 0.0
    mode: str = "heuristic"  # "heuristic" | "llm"


def _heuristic_direct_status(spec: ExperimentSpec, target: Service) -> str:
    if spec.type == ExperimentType.POD_KILL:
        if target.replicas <= 1:
            return "failed"
        return "healthy" if target.has_retry else "degraded"
    if spec.type == ExperimentType.NETWORK_LATENCY:
        if target.external:
            return "healthy"
        return "healthy" if target.has_timeout else "failed"
    if spec.type == ExperimentType.CPU_STRESS:
        return "degraded" if spec.magnitude > 50 else "healthy"
    if spec.type == ExperimentType.NETWORK_PARTITION:
        return "failed"
    return "healthy"


def _heuristic_dependent_status(direct_status: str, dependent: Service) -> str:
    # NOTE: this deliberately treats "hard failure" and "slow-but-alive
    # failure" the same way a human reviewing an architecture diagram
    # probably would — a circuit breaker is assumed to give the same
    # protection either way. That's a reasonable-sounding assumption, and
    # it's exactly the kind of gap chaos testing exists to find (the
    # simulated backend's actual physics does NOT make this assumption).
    severity = {"healthy": 0, "degraded": 1, "failed": 2}[direct_status]
    if severity == 0:
        return "healthy"
    if dependent.has_circuit_breaker:
        return "degraded"  # assumed to trip before the caller fails outright
    if dependent.has_retry:
        return "degraded" if severity == 2 else "healthy"
    return "failed" if severity == 2 else "degraded"


def generate_heuristic(spec: ExperimentSpec) -> Hypothesis:
    target = TOPOLOGY[spec.target]
    direct_status = _heuristic_direct_status(spec, target)
    predicted = {spec.target: direct_status}
    notes = [
        f"{spec.target}: expected {direct_status} (replicas={target.replicas}, "
        f"retry={target.has_retry}, breaker={target.has_circuit_breaker}, "
        f"timeout={target.has_timeout})."
    ]

    for dep_name in dependents_of(spec.target):
        dep = TOPOLOGY[dep_name]
        dep_status = _heuristic_dependent_status(direct_status, dep)
        predicted[dep_name] = dep_status
        notes.append(
            f"{dep_name}: expected {dep_status}, depends on {spec.target} "
            f"(breaker={dep.has_circuit_breaker}, retry={dep.has_retry})."
        )

    return Hypothesis(predicted=predicted, reasoning=" ".join(notes), confidence=0.7, mode="heuristic")


def generate_llm(spec: ExperimentSpec) -> Hypothesis:
    """Ask Claude to reason over the topology and predict impact.

    Requires ANTHROPIC_API_KEY. Falls back to the heuristic on any error
    (missing key, network issue, malformed JSON) so a bad API call never
    blocks the pipeline mid-experiment.
    """
    try:
        import json
        import anthropic

        client = anthropic.Anthropic()
        topology_desc = {
            name: {
                "replicas": svc.replicas, "has_retry": svc.has_retry,
                "has_circuit_breaker": svc.has_circuit_breaker,
                "has_timeout": svc.has_timeout, "criticality": svc.criticality,
                "depends_on": svc.depends_on, "external": svc.external,
            }
            for name, svc in TOPOLOGY.items()
        }
        prompt = (
            "You are an SRE predicting the blast radius of a chaos experiment "
            "before it runs, based only on this service topology. Respond with "
            "ONLY a JSON object mapping every affected service name to one of "
            "\"healthy\", \"degraded\", \"failed\", plus a \"reasoning\" string "
            "and a \"confidence\" float from 0 to 1. No prose outside the JSON.\n\n"
            f"Topology: {json.dumps(topology_desc)}\n\n"
            f"Experiment: type={spec.type.value}, target={spec.target}, "
            f"magnitude={spec.magnitude}, duration_s={spec.duration_s}."
        )
        response = client.messages.create(
            model="claude-sonnet-4-5",
            max_tokens=500,
            messages=[{"role": "user", "content": prompt}],
        )
        payload = json.loads(response.content[0].text)
        reasoning = payload.pop("reasoning", "")
        confidence = float(payload.pop("confidence", 0.6))
        if not payload:
            raise ValueError("LLM returned no per-service predictions")
        return Hypothesis(predicted=payload, reasoning=reasoning, confidence=confidence, mode="llm")
    except Exception as e:
        fallback = generate_heuristic(spec)
        fallback.reasoning = f"[LLM call failed ({e}), used heuristic fallback] " + fallback.reasoning
        return fallback


def generate_hypothesis(spec: ExperimentSpec) -> Hypothesis:
    if os.environ.get("ANTHROPIC_API_KEY"):
        return generate_llm(spec)
    return generate_heuristic(spec)
