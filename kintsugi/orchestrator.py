"""End-to-end pipeline: preflight safety check -> hypothesis -> execute -> score -> report.

This is the single code path used by the CLI, the MCP server, and the
backtest harness, so none of them can disagree about what Kintsugi decided.
"""
from .experiments import ExperimentSpec
from . import blast_radius
from .hypothesis_engine import generate_hypothesis
from .cluster_backend import SimulatedClusterBackend
from .scorer import score
from .reporter import build_report


def run_experiment(spec: ExperimentSpec, approved: bool = False, backend=None) -> dict:
    risk = blast_radius.assess_risk(spec)
    blast_radius.preflight_check(spec, approved=approved)  # raises BlastRadiusViolation if blocked

    hypothesis = generate_hypothesis(spec)
    backend = backend or SimulatedClusterBackend()
    actual = backend.apply_fault(spec)
    verdict = score(hypothesis, actual)

    return build_report(spec, risk, hypothesis, actual, verdict)
