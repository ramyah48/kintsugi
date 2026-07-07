"""Kintsugi as an MCP plugin — attach from Claude Desktop/Code/Cowork.

Run: python -m kintsugi.server

Then ask your agent things like:
  "list the services in the demo topology"
  "propose a pod-kill experiment on payment-service and tell me the risk"
  "run the full backtest and tell me if any gaps were found"

Note the propose -> approve -> run split below. An earlier version had a
single run_chaos_experiment(..., approved: bool) tool, which let the
calling agent set its own approval flag in the same call that executed
the fault — a self-approval bug. Now, run_chaos_experiment only accepts a
proposal_id, and it only succeeds if a *separate* approve_experiment call
already flipped that proposal's status. An agent could still call both in
the same conversation turn, since there's no real human-identity layer in
this demo (see README), but it can no longer skip straight to execution
without a distinct, logged, named approval step existing first.
"""
from mcp.server.fastmcp import FastMCP

from .experiments import ExperimentSpec, ExperimentType
from . import orchestrator, approvals
from .blast_radius import assess_risk
from .topology import TOPOLOGY
from .authorization import AUTHORIZED_APPROVERS
from eval.fixtures import EXPERIMENTS
from eval.backtest import run_backtest

mcp = FastMCP("kintsugi")


def _proposal_view(p: approvals.Proposal) -> dict:
    return {
        "proposal_id": p.id,
        "risk_tier": p.risk,
        "status": p.status,
        "target": p.spec.target,
        "type": p.spec.type.value,
        "predicted": p.hypothesis.predicted,
        "reasoning": p.hypothesis.reasoning,
        "confidence": p.hypothesis.confidence,
        "mode": p.hypothesis.mode,
    }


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
    """Get the AI's hypothesis and risk tier for an experiment. Does NOT run it.

    Returns a proposal_id. Low-risk proposals are auto-approved; medium/high
    risk proposals sit in "pending_approval" until a separate
    approve_experiment call names an approver.
    """
    spec = ExperimentSpec(
        id="mcp-proposal", type=ExperimentType(experiment_type), target=target,
        magnitude=magnitude, duration_s=duration_s,
    )
    proposal = orchestrator.propose_experiment(spec)
    return _proposal_view(proposal)


@mcp.tool()
def approve_experiment(proposal_id: str, approved_by: str) -> dict:
    """Approve a pending proposal. This is meant to be a deliberate,
    separate action a human takes after reviewing the hypothesis and risk
    tier from propose_experiment — not something automatically chained
    right after proposing it.

    approved_by must be on the authorized approvers list (see
    list_authorized_approvers) — any other name is rejected, even a real
    one, since a name by itself isn't permission.
    """
    try:
        proposal = approvals.approve(proposal_id, approved_by)
        return {"proposal_id": proposal.id, "status": proposal.status, "approved_by": proposal.approved_by}
    except approvals.ApprovalError as e:
        return {"error": str(e)}


@mcp.tool()
def list_authorized_approvers() -> list:
    """List the names authorized to approve a medium/high risk experiment."""
    return sorted(AUTHORIZED_APPROVERS)


@mcp.tool()
def run_chaos_experiment(proposal_id: str) -> dict:
    """Execute a proposal by ID. Only works if it's auto_approved (low risk)
    or approved (medium/high risk + approve_experiment was already called).
    There is no `approved` flag here — approval is checked, never granted,
    by this call.
    """
    try:
        return orchestrator.execute_proposal(proposal_id)
    except approvals.ApprovalError as e:
        return {"blocked": True, "reason": str(e)}


@mcp.tool()
def list_pending_approvals() -> list:
    """List proposals currently waiting on a human approval decision."""
    return [_proposal_view(p) for p in approvals.list_pending()]


@mcp.tool()
def run_full_backtest() -> dict:
    """Run the canned experiment suite and return accuracy + any gaps found."""
    result = run_backtest(verbose=False)
    return result["summary"]


if __name__ == "__main__":
    mcp.run()
