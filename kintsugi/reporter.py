"""Builds the human-readable game-day report for one experiment run."""
from dataclasses import asdict

from .experiments import ExperimentSpec
from .hypothesis_engine import Hypothesis
from .cluster_backend import ExecutionResult
from .scorer import Verdict


def build_report(spec: ExperimentSpec, risk: str, hypothesis: Hypothesis,
                  actual: ExecutionResult, verdict: Verdict) -> dict:
    return {
        "experiment_id": spec.id,
        "type": spec.type.value,
        "target": spec.target,
        "magnitude": spec.magnitude,
        "duration_s": spec.duration_s,
        "description": spec.description,
        "risk_tier": risk,
        "hypothesis": {
            "predicted": hypothesis.predicted,
            "reasoning": hypothesis.reasoning,
            "confidence": hypothesis.confidence,
            "mode": hypothesis.mode,
        },
        "actual": {name: asdict(outcome) for name, outcome in actual.outcomes.items()},
        "auto_aborted": actual.auto_aborted,
        "abort_reason": actual.abort_reason,
        "verdict": {
            "overall": verdict.overall,
            "summary": verdict.summary,
            "per_service": [asdict(s) for s in verdict.per_service],
        },
    }


def print_report(report: dict) -> None:
    print(f"\n=== Experiment {report['experiment_id']}: {report['type']} on {report['target']} ===")
    if report["description"]:
        print(f"Description: {report['description']}")
    print(f"Risk tier: {report['risk_tier']}")

    h = report["hypothesis"]
    print(f"\nHypothesis ({h['mode']}, confidence {h['confidence']:.0%}):")
    print(f"  {h['reasoning']}")

    print("\nActual outcome:")
    for svc, outcome in report["actual"].items():
        print(f"  {svc}: {outcome['status']} (error_rate={outcome['error_rate']:.1%})")

    if report["auto_aborted"]:
        print(f"\n[AUTO-ABORT] {report['abort_reason']}")

    v = report["verdict"]
    print(f"\nVerdict: {v['overall'].upper()}")
    print(f"  {v['summary']}")
    for s in v["per_service"]:
        flag = "match" if s["match"] else ("GAP FOUND" if s["gap"] else "better than expected")
        print(f"  - {s['service']}: predicted={s['predicted']}, actual={s['actual']} [{flag}]")
