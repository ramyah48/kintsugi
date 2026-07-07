"""Replays the canned experiment suite and reports measured accuracy.

Run: python eval/backtest.py
Or:  python demo.py   (calls into this)
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kintsugi import orchestrator, approvals
from kintsugi.reporter import print_report
from eval.fixtures import EXPERIMENTS


def run_backtest(verbose: bool = False) -> dict:
    reports = []
    for spec in EXPERIMENTS:
        proposal = orchestrator.propose_experiment(spec)
        if proposal.status == "pending_approval":
            # Represents a pre-approved, signed-off game day. "ramya" is on
            # the authorized approvers list (kintsugi/authorization.py) —
            # this isn't a bypass, it's the maintainer signing off on her
            # own canned demo suite.
            approvals.approve(proposal.id, approved_by="ramya")
        report = orchestrator.execute_proposal(proposal.id)
        reports.append(report)
        if verbose:
            print_report(report)

    n = len(reports)
    matches = sum(1 for r in reports if r["verdict"]["overall"] == "match")
    gaps = [r for r in reports if r["verdict"]["overall"] == "gap_found"]

    summary = {
        "n_experiments": n,
        "hypothesis_exact_match_pct": round(100 * matches / n, 1),
        "gaps_found": len(gaps),
        "gap_experiment_ids": [r["experiment_id"] for r in gaps],
    }
    return {"summary": summary, "reports": reports}


if __name__ == "__main__":
    result = run_backtest(verbose=True)
    print("\n" + "=" * 60)
    print("BACKTEST SUMMARY")
    print("=" * 60)
    for k, v in result["summary"].items():
        print(f"  {k}: {v}")

    out_path = os.path.join(os.path.dirname(__file__), "backtest_results.json")
    with open(out_path, "w") as f:
        json.dump(result, f, indent=2)
    print(f"\nFull results written to {out_path}")
