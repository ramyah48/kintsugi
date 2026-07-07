"""Kintsugi as an MCP plugin — attach from Claude Desktop/Code/Cowork.

Run: python -m kintsugi.server

Then ask your agent things like:
  "list the services in the demo topology"
  "propose a pod-kill experiment on payment-service and tell me the risk"
  "run a pod-kill experiment on checkout-service and tell me if it survived"
  "run the full backtest and tell me if any gaps were found"
"""
from mcp.server.fastmcp import FastMCP

from .experiments import ExperimentSpec, ExperimentType
from .orchestrator import run_experiment
from .hypothesis_engine import generate_hypothesis
from .blast_radius import assess_risk, BlastRadiusViolation
from .topology import TOPOLOGY
from eval.fixtures import EXPERIMENTS
from eval.backtest import run_backtest

mcp = FastMCP("kintsugi")


@mcp.tool()
def list_services() -> dict:
    """List every service in the demo topology and its resilience properties."""
    return {
        name: {
            "replicas": svc.replicas,
            "has_retry": svc.has_retry,
            "has_circuit_breaker": svc.has_circuit_breaker,
            "has_timeout": svc.has_timeout,
            "criticality": svc.criticality,
            "depends_on": svc.depends_on,
        }
        for name, svc in TOPOLOGY.items()
    }


@mcp.tool()
def list_experiments() -> list:
    """List the canned, pre-validated chaos experiments and their risk tier."""
    return [
        {
            "id": s.id, "type": s.type.value, "target": s.target,
            "magnitude": s.magnitude, "risk": assess_risk(s), "description": s.description,
        }
        for s in EXPERIMENTS
    ]


@mcp.tool()
def propose_experiment(experiment_type: str, target: str, magnitude: float, duration_s: int = 60) -> dict:
    """Get the AI's hypothesis and risk tier for an experiment WITHOUT running it."""
    spec = ExperimentSpec(
        id="proposed", type=ExperimentType(experiment_type), target=target,
        magnitude=magnitude, duration_s=duration_s,
    )
    hypothesis = generate_hypothesis(spec)
    return {
        "risk_tier": assess_risk(spec),
        "predicted": hypothesis.predicted,
        "reasoning": hypothesis.reasoning,
        "confidence": hypothesis.confidence,
        "mode": hypothesis.mode,
    }


@mcp.tool()
def run_chaos_experiment(experiment_type: str, target: str, magnitude: float,
                          duration_s: int = 60, approved: bool = False) -> dict:
    """Run a chaos experiment and grade the outcome against the AI's hypothesis.

    Medium/high risk experiments (single-point-of-failure targets, large
    blast radius) require approved=True. Calling this without it on a
    risky experiment returns a blocked result explaining what needs
    sign-off first, instead of silently no-op'ing or guessing.
    """
    spec = ExperimentSpec(
        id="mcp-run", type=ExperimentType(experiment_type), target=target,
        magnitude=magnitude, duration_s=duration_s,
    )
    try:
        return run_experiment(spec, approved=approved)
    except BlastRadiusViolation as e:
        return {"blocked": True, "reason": str(e)}


@mcp.tool()
def run_full_backtest() -> dict:
    """Run the canned experiment suite and return accuracy + any gaps found."""
    result = run_backtest(verbose=False)
    return result["summary"]


if __name__ == "__main__":
    mcp.run()
