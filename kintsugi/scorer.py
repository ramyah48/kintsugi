"""Grades an experiment's actual outcome against its pre-registered hypothesis.

This is the core value-add: a human (or an LLM) writing down "I expect
this to happen" before the experiment, and something automatically
checking that against what the metrics actually showed afterward,
instead of a person eyeballing a dashboard and calling it good.
"""
from dataclasses import dataclass, field
from typing import List

from .hypothesis_engine import Hypothesis
from .cluster_backend import ExecutionResult

SEVERITY = {"healthy": 0, "degraded": 1, "failed": 2}


@dataclass
class ScoredService:
    service: str
    predicted: str
    actual: str
    match: bool
    gap: bool  # True if actual was WORSE than predicted


@dataclass
class Verdict:
    per_service: List[ScoredService] = field(default_factory=list)
    overall: str = "match"  # "match" | "gap_found" | "over_predicted"
    summary: str = ""


def score(hypothesis: Hypothesis, actual: ExecutionResult) -> Verdict:
    services = sorted(set(hypothesis.predicted) | set(actual.outcomes))
    per_service = []
    any_gap = False
    any_over = False

    for svc in services:
        predicted = hypothesis.predicted.get(svc, "healthy")
        actual_status = actual.outcomes[svc].status if svc in actual.outcomes else "healthy"
        match = predicted == actual_status
        gap = SEVERITY[actual_status] > SEVERITY[predicted]
        if gap:
            any_gap = True
        elif SEVERITY[actual_status] < SEVERITY[predicted]:
            any_over = True
        per_service.append(ScoredService(svc, predicted, actual_status, match, gap))

    if any_gap:
        overall = "gap_found"
        worst = max((s for s in per_service if s.gap), key=lambda s: SEVERITY[s.actual])
        summary = (
            f"Hypothesis was too optimistic about {worst.service}: predicted "
            f"'{worst.predicted}', actually went '{worst.actual}'. This is a real "
            f"resilience gap worth fixing before it happens in production."
        )
    elif any_over:
        overall = "over_predicted"
        summary = "Actual outcome was better than predicted — the system is more resilient than assumed."
    else:
        overall = "match"
        summary = "System behaved exactly as hypothesized. No surprises."

    return Verdict(per_service=per_service, overall=overall, summary=summary)
