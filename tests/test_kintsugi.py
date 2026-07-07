import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from kintsugi.experiments import ExperimentSpec, ExperimentType
from kintsugi.blast_radius import assess_risk, BlastRadiusViolation
from kintsugi.hypothesis_engine import generate_heuristic, Hypothesis
from kintsugi.cluster_backend import SimulatedClusterBackend, ExecutionResult, ServiceOutcome
from kintsugi.scorer import score
from kintsugi import approvals, orchestrator
from kintsugi.authorization import is_authorized
from eval.fixtures import EXPERIMENTS


def test_assess_risk_single_replica_high_criticality_is_high():
    spec = ExperimentSpec(id="t1", type=ExperimentType.POD_KILL, target="payment-service", magnitude=1.0)
    assert assess_risk(spec) == "high"


def test_assess_risk_small_pod_kill_on_redundant_service_is_low():
    spec = ExperimentSpec(id="t2", type=ExperimentType.POD_KILL, target="inventory-service", magnitude=0.33)
    assert assess_risk(spec) == "low"


def test_assess_risk_rejects_unknown_service():
    spec = ExperimentSpec(id="t3", type=ExperimentType.POD_KILL, target="does-not-exist", magnitude=1.0)
    with pytest.raises(BlastRadiusViolation):
        assess_risk(spec)


def test_heuristic_predicts_payment_service_failure_on_pod_kill():
    spec = ExperimentSpec(id="t4", type=ExperimentType.POD_KILL, target="payment-service", magnitude=1.0)
    hyp = generate_heuristic(spec)
    assert hyp.predicted["payment-service"] == "failed"
    assert hyp.predicted["checkout-service"] == "degraded"


def test_simulated_backend_pod_kill_matches_expected_severity():
    spec = ExperimentSpec(id="t5", type=ExperimentType.POD_KILL, target="payment-service", magnitude=1.0)
    result = SimulatedClusterBackend().apply_fault(spec)
    assert result.outcomes["payment-service"].status == "failed"
    assert result.auto_aborted is True  # error rate should trip the runtime safety threshold


def test_simulated_backend_redundant_pod_kill_stays_healthy():
    spec = ExperimentSpec(id="t6", type=ExperimentType.POD_KILL, target="inventory-service", magnitude=0.33)
    result = SimulatedClusterBackend().apply_fault(spec)
    assert result.outcomes["inventory-service"].status == "healthy"
    assert result.outcomes["checkout-service"].status == "healthy"


def test_scorer_flags_gap_when_actual_worse_than_predicted():
    hyp = Hypothesis(predicted={"svc-a": "healthy"}, reasoning="", confidence=0.8, mode="heuristic")
    actual = ExecutionResult(outcomes={"svc-a": ServiceOutcome(error_rate=0.5, status="failed")})
    verdict = score(hyp, actual)
    assert verdict.overall == "gap_found"


def test_scorer_reports_match_when_predictions_align():
    hyp = Hypothesis(predicted={"svc-a": "healthy"}, reasoning="", confidence=0.8, mode="heuristic")
    actual = ExecutionResult(outcomes={"svc-a": ServiceOutcome(error_rate=0.01, status="healthy")})
    verdict = score(hyp, actual)
    assert verdict.overall == "match"


# --- Approval workflow -------------------------------------------------
# Regression tests for a real bug: an earlier version let the same call
# that executed an experiment also set its own `approved=True`. Approval
# is now separate state, set only by a distinct approve() call.

def test_low_risk_proposal_is_auto_approved():
    spec = ExperimentSpec(id="a1", type=ExperimentType.POD_KILL, target="inventory-service", magnitude=0.33)
    proposal = approvals.create_proposal(spec)
    assert proposal.status == "auto_approved"


def test_high_risk_proposal_is_pending_until_approved():
    spec = ExperimentSpec(id="a2", type=ExperimentType.POD_KILL, target="payment-service", magnitude=1.0)
    proposal = approvals.create_proposal(spec)
    assert proposal.status == "pending_approval"
    assert proposal.approved_by is None


def test_execute_blocks_pending_proposal():
    spec = ExperimentSpec(id="a3", type=ExperimentType.POD_KILL, target="payment-service", magnitude=1.0)
    proposal = approvals.create_proposal(spec)
    with pytest.raises(approvals.ApprovalError):
        orchestrator.execute_proposal(proposal.id)


def test_execute_succeeds_after_approval_and_records_approver():
    spec = ExperimentSpec(id="a4", type=ExperimentType.POD_KILL, target="payment-service", magnitude=1.0)
    proposal = approvals.create_proposal(spec)
    approvals.approve(proposal.id, approved_by="ramya")
    report = orchestrator.execute_proposal(proposal.id)
    assert report["approved_by"] == "ramya"


def test_approve_requires_a_named_approver():
    spec = ExperimentSpec(id="a5", type=ExperimentType.POD_KILL, target="payment-service", magnitude=1.0)
    proposal = approvals.create_proposal(spec)
    with pytest.raises(approvals.ApprovalError):
        approvals.approve(proposal.id, approved_by="   ")


def test_cannot_approve_unknown_proposal():
    with pytest.raises(approvals.ApprovalError):
        approvals.approve("does-not-exist", approved_by="ramya")


# --- Authorization allowlist --------------------------------------------
# A named approver isn't automatically a permitted one. Only rh, rr, and
# ramya (kintsugi/authorization.py) may approve, regardless of how honest
# or well-formed the name looks otherwise.

@pytest.mark.parametrize("name", ["rh", "rr", "ramya", "Ramya", "RH", "  ramya  "])
def test_authorized_names_are_accepted(name):
    assert is_authorized(name) is True


@pytest.mark.parametrize("name", ["random-person", "an-ai-agent", "admin", ""])
def test_unauthorized_names_are_rejected(name):
    assert is_authorized(name) is False


def test_approve_rejects_a_real_but_unauthorized_name():
    spec = ExperimentSpec(id="a8", type=ExperimentType.POD_KILL, target="payment-service", magnitude=1.0)
    proposal = approvals.create_proposal(spec)
    with pytest.raises(approvals.ApprovalError):
        approvals.approve(proposal.id, approved_by="someone-not-on-the-list")


def test_approve_accepts_an_authorized_name():
    spec = ExperimentSpec(id="a9", type=ExperimentType.POD_KILL, target="payment-service", magnitude=1.0)
    proposal = approvals.create_proposal(spec)
    approved = approvals.approve(proposal.id, approved_by="rh")
    assert approved.status == "approved"
    assert approved.approved_by == "rh"


def test_cannot_execute_same_proposal_twice():
    spec = ExperimentSpec(id="a6", type=ExperimentType.POD_KILL, target="inventory-service", magnitude=0.33)
    proposal = approvals.create_proposal(spec)  # auto_approved (low risk)
    orchestrator.execute_proposal(proposal.id)
    with pytest.raises(approvals.ApprovalError):
        orchestrator.execute_proposal(proposal.id)


def test_cannot_reapprove_an_executed_proposal():
    spec = ExperimentSpec(id="a7", type=ExperimentType.POD_KILL, target="payment-service", magnitude=1.0)
    proposal = approvals.create_proposal(spec)
    approvals.approve(proposal.id, approved_by="ramya")
    orchestrator.execute_proposal(proposal.id)
    with pytest.raises(approvals.ApprovalError):
        approvals.approve(proposal.id, approved_by="someone-else")


@pytest.mark.parametrize("experiment_id,expected_verdict", [
    ("E1", "match"),
    ("E2", "gap_found"),
    ("E3", "match"),
    ("E4", "match"),
])
def test_canned_experiments_produce_expected_verdicts(experiment_id, expected_verdict):
    spec = next(s for s in EXPERIMENTS if s.id == experiment_id)
    proposal = orchestrator.propose_experiment(spec)
    if proposal.status == "pending_approval":
        approvals.approve(proposal.id, approved_by="ramya")
    report = orchestrator.execute_proposal(proposal.id)
    assert report["verdict"]["overall"] == expected_verdict


def test_e1_auto_aborts_on_hard_pod_kill():
    spec = next(s for s in EXPERIMENTS if s.id == "E1")
    proposal = orchestrator.propose_experiment(spec)
    approvals.approve(proposal.id, approved_by="ramya")
    report = orchestrator.execute_proposal(proposal.id)
    assert report["auto_aborted"] is True
