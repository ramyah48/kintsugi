"""The approval workflow — this is the fix for a real bug found in review.

Earlier versions of this project had `run_experiment(spec, approved=False)`
and an MCP tool `run_chaos_experiment(..., approved: bool)`: the SAME call
that executed the fault also carried the flag that was supposed to gate
it. That means whoever (or whatever agent) makes that one call gets to
grant its own approval — the gate was cosmetic, not a real control.

The fix: approval is now separate, attributable STATE, not a parameter.

  1. create_proposal(spec)         -> a Proposal, in "auto_approved" or
                                       "pending_approval" depending on risk.
                                       Never executes anything.
  2. approve(proposal_id, name)    -> a DIFFERENT call, required for any
                                       pending_approval proposal, and it
                                       records who approved it and when.
  3. orchestrator.execute_proposal -> only runs if status is approved
                                       (or auto_approved), and marks the
                                       proposal "executed" so it can't be
                                       replayed.

Nothing that executes a fault can also set its own approval bit. An MCP
agent can still call approve() itself in this demo (there's no real
identity/auth layer here — see the README's honest caveats), but doing so
is now a distinct, logged, named action instead of an implicit default,
which is the actual point: it turns "the agent silently approved itself"
from something invisible into something you'd see in the audit trail.
"""
import time
import uuid
from dataclasses import dataclass, field
from typing import Dict, Optional

from .experiments import ExperimentSpec
from .blast_radius import assess_risk
from .hypothesis_engine import generate_hypothesis, Hypothesis
from .authorization import is_authorized, AUTHORIZED_APPROVERS


@dataclass
class Proposal:
    id: str
    spec: ExperimentSpec
    risk: str
    hypothesis: Hypothesis
    status: str  # "auto_approved" | "pending_approval" | "approved" | "executed"
    approved_by: Optional[str] = None
    approved_at: Optional[float] = None
    created_at: float = field(default_factory=time.time)


class ApprovalError(Exception):
    """Raised when a proposal can't be approved or executed as requested."""


_STORE: Dict[str, Proposal] = {}


def create_proposal(spec: ExperimentSpec) -> Proposal:
    """Assess risk + generate a hypothesis. Never executes anything."""
    risk = assess_risk(spec)  # raises BlastRadiusViolation on an unknown target
    hypothesis = generate_hypothesis(spec)
    status = "auto_approved" if risk == "low" else "pending_approval"
    proposal = Proposal(id=uuid.uuid4().hex[:8], spec=spec, risk=risk,
                         hypothesis=hypothesis, status=status)
    _STORE[proposal.id] = proposal
    return proposal


def approve(proposal_id: str, approved_by: str) -> Proposal:
    """A distinct action from executing. Requires a named, AUTHORIZED approver.

    A name is not the same as permission — even a real, honestly-typed name
    is rejected here unless it's on the allowlist in authorization.py.
    """
    proposal = _STORE.get(proposal_id)
    if not proposal:
        raise ApprovalError(f"No such proposal: {proposal_id}")
    if not approved_by or not approved_by.strip():
        raise ApprovalError("approved_by is required — approvals must be attributable to a person.")
    if not is_authorized(approved_by):
        raise ApprovalError(
            f"'{approved_by}' is not on the authorized approvers list "
            f"({', '.join(sorted(AUTHORIZED_APPROVERS))}). Approval denied."
        )
    if proposal.status == "executed":
        raise ApprovalError(f"Proposal {proposal_id} was already executed and can't be re-approved.")
    proposal.status = "approved"
    proposal.approved_by = approved_by.strip()
    proposal.approved_at = time.time()
    return proposal


def get(proposal_id: str) -> Optional[Proposal]:
    return _STORE.get(proposal_id)


def list_pending() -> list:
    return [p for p in _STORE.values() if p.status == "pending_approval"]


def mark_executed(proposal_id: str) -> None:
    proposal = _STORE.get(proposal_id)
    if proposal:
        proposal.status = "executed"
