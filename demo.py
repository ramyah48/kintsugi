"""Kintsugi CLI — run AI-hypothesis-driven chaos experiments.

Quickstart:
    python demo.py                                    # full backtest across the canned suite
    python demo.py --trace E2                         # detailed trace of one canned experiment
    python demo.py --list                              # show services + canned experiments
    python demo.py --experiment pod-kill --target payment-service --magnitude 1.0 --approve
    python -m kintsugi.server                          # run as an MCP plugin

By default everything runs against SimulatedClusterBackend — no
Kubernetes cluster, no cloud account, no API key needed. Set
ANTHROPIC_API_KEY to switch the hypothesis engine from heuristic to real
Claude reasoning.
"""
import argparse
import sys

from kintsugi.experiments import ExperimentSpec, ExperimentType
from kintsugi.orchestrator import run_experiment
from kintsugi.reporter import print_report
from kintsugi.blast_radius import BlastRadiusViolation, assess_risk
from kintsugi.topology import TOPOLOGY
from eval.fixtures import EXPERIMENTS
from eval.backtest import run_backtest


def cmd_list():
    print("Services:")
    for name, svc in TOPOLOGY.items():
        print(f"  {name}: replicas={svc.replicas}, retry={svc.has_retry}, "
              f"breaker={svc.has_circuit_breaker}, timeout={svc.has_timeout}, "
              f"criticality={svc.criticality}")

    print("\nCanned experiments:")
    for spec in EXPERIMENTS:
        risk = assess_risk(spec)
        print(f"  {spec.id}: {spec.type.value} on {spec.target} "
              f"(magnitude={spec.magnitude}, risk={risk})")
        print(f"      {spec.description}")


def cmd_trace(experiment_id: str):
    spec = next((s for s in EXPERIMENTS if s.id == experiment_id), None)
    if not spec:
        print(f"No canned experiment '{experiment_id}'. Use --list to see options.")
        sys.exit(1)
    report = run_experiment(spec, approved=True)
    print_report(report)


def cmd_adhoc(args):
    spec = ExperimentSpec(
        id="adhoc", type=ExperimentType(args.experiment), target=args.target,
        magnitude=args.magnitude, duration_s=args.duration,
        description="Ad-hoc experiment from the CLI.",
    )
    try:
        report = run_experiment(spec, approved=args.approve)
    except BlastRadiusViolation as e:
        print(f"BLOCKED: {e}")
        sys.exit(1)
    print_report(report)


def main():
    parser = argparse.ArgumentParser(description="Kintsugi chaos engineering CLI")
    parser.add_argument("--list", action="store_true", help="List services and canned experiments")
    parser.add_argument("--trace", metavar="ID", help="Run and trace one canned experiment (E1-E4)")
    parser.add_argument("--experiment", choices=[e.value for e in ExperimentType], help="Ad-hoc experiment type")
    parser.add_argument("--target", help="Ad-hoc experiment target service")
    parser.add_argument("--magnitude", type=float, help="Ad-hoc experiment magnitude")
    parser.add_argument("--duration", type=int, default=60, help="Ad-hoc experiment duration (s)")
    parser.add_argument("--approve", action="store_true", help="Pre-approve a medium/high risk ad-hoc experiment")
    args = parser.parse_args()

    if args.list:
        cmd_list()
    elif args.trace:
        cmd_trace(args.trace)
    elif args.experiment:
        if not args.target or args.magnitude is None:
            print("--experiment requires --target and --magnitude")
            sys.exit(1)
        cmd_adhoc(args)
    else:
        result = run_backtest(verbose=False)
        print("=" * 60)
        print("KINTSUGI BACKTEST — canned experiment suite (SimulatedClusterBackend)")
        print("=" * 60)
        for k, v in result["summary"].items():
            print(f"  {k}: {v}")
        print("\nRun with --trace E2 to see the detailed trace of the gap that was found.")
        print("Run with --list to see all services and experiments.")


if __name__ == "__main__":
    main()
