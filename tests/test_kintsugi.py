import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from kintsugi.experiments import ExperimentSpec, ExperimentType
from kintsugi.blast_radius import assess_risk, preflight_check, BlastRadiusViolation
from kintsugi.hypothesis_engine import generate_heuristic, Hypothesis
from kintsugi.cluster_backend import SimulatedClusterBackend, ExecutionResult, ServiceOutcome
from kintsugi.scorer import score
from kintsugi.orchestrator import run_experiment
from eval.fixtures import EXPERIMENTS


def test_assess_risk_single_replica_high_criticality_is_high():
    spec = ExperimentSpec(id="t1", type=ExperimentType.POD_KILL, target="payment-service", magnitude=1.0)
    assert assess_risk(spec) == "high"


def test_assess_risk_small_pod_kill_on_redundant_service_is_low():
    spec = ExperimentSpec(id="t2", type=ExperimentType.POD_KILL, target="inventory-service", magnitude=0.33)
    assert assess_risk(spec) == "low"


def test_preflight_blocks_high_risk_without_approval():
    spec = ExperimentSpec(id="t3", type=ExperimentType.POD_KILL, target="payment-service", magnitude=1.0)
    with pytest.raises(BlastRadiusViolation):
        preflight_check(spec, approved=False)


def test_preflight_allows_high_risk_with_approval():
    spec = ExperimentSpec(id="t4", type=ExperimentType.POD_KILL, target="payment-service", magnitude=1.0)
    preflight_check(spec, approved=True)  # should not raise


def test_preflight_allows_low_risk_without_approval():
    spec = ExperimentSpec(id="t5", type=ExperimentType.POD_KILL, target="inventory-service", magnitude=0.33)
    preflight_check(spec, approved=False)  # should not raise


def test_preflight_rejects_unknown_service():
    spec = ExperimentSpec(id="t6", type=ExperimentType.POD_KILL, target="does-not-exist", magnitude=1.0)
    with pytest.raises(BlastRadiusViolation):
        assess_risk(spec)


def test_heuristic_predicts_payment_service_failure_on_pod_kill():
    spec = ExperimentSpec(id="t7", type=ExperimentType.POD_KILL, target="payment-service", magnitude=1.0)
    hyp = generate_heuristic(spec)
    assert hyp.predicted["payment-service"] == "failed"
    assert hyp.predicted["checkout-service"] == "degraded"


def test_simulated_backend_pod_kill_matches_expected_severity():
    spec = ExperimentSpec(id="t8", type=ExperimentType.POD_KILL, target="payment-service", magnitude=1.0)
    result = SimulatedClusterBackend().apply_fault(spec)
    assert result.outcomes["payment-service"].status == "failed"
    assert result.auto_aborted is True  # error rate should trip the safety threshold


def test_simulated_backend_redundant_pod_kill_stays_healthy():
    spec = ExperimentSpec(id="t9", type=ExperimentType.POD_KILL, target="inventory-service", magnitude=0.33)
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


@pytest.mark.parametrize("experiment_id,expected_verdict", [
    ("E1", "match"),
    ("E2", "gap_found"),
    ("E3", "match"),
    ("E4", "match"),
])
def test_canned_experiments_produce_expected_verdicts(experiment_id, expected_verdict):
    spec = next(s for s in EXPERIMENTS if s.id == experiment_id)
    report = run_experiment(spec, approved=True)
    assert report["verdict"]["overall"] == expected_verdict


def test_e1_auto_aborts_on_hard_pod_kill():
    spec = next(s for s in EXPERIMENTS if s.id == "E1")
    report = run_experiment(spec, approved=True)
    assert report["auto_aborted"] is True
