"""End-to-end pipeline: propose (hypothesis + risk) -> execute (only if
approved/auto_approved) -> score -> report.

This is the single code path used by the CLI, the MCP server, and the
backtest harness, so none of them can disagree about what Kintsugi
decided. Approval itself lives in approvals.py — this file only checks
state, it never grants it.
"""
from . import approvals
from .cluster_backend import SimulatedClusterBackend
from .scorer import score
from .reporter import build_report
from .experiments import ExperimentSpec


def propose_experiment(spec: ExperimentSpec) -> approvals.Proposal:
    """Assess risk + generate a hypothesis. Never executes anything."""
    return approvals.create_proposal(spec)


def execute_proposal(proposal_id: str, backend=None) -> dict:
    proposal = approvals.get(proposal_id)
    if not proposal:
        raise approvals.ApprovalError(f"No such proposal: {proposal_id}")
    if proposal.status not in ("auto_approved", "approved"):
        raise approvals.ApprovalError(
            f"Proposal {proposal_id} is '{proposal.status}', not approved. "
            f"Call approve(proposal_id, approved_by=...) first."
        )

    backend = backend or SimulatedClusterBackend()
    actual = backend.apply_fault(proposal.spec)
    verdict = score(proposal.hypothesis, actual)
    report = build_report(proposal.spec, proposal.risk, proposal.hypothesis, actual, verdict)
    report["proposal_id"] = proposal.id
    report["approved_by"] = proposal.approved_by
    approvals.mark_executed(proposal.id)
    return report
