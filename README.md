# Kintsugi — AI-Hypothesis-Driven Chaos Engineering (MCP Plugin + Live Demo)

**Live demo (no install, works in any browser):** https://ramyah48.github.io/kintsugi/
*(goes live once GitHub Pages is enabled on this repo — see "Publishing the live demo" below)*

Kintsugi runs real chaos experiments — pod kills, network latency, CPU stress — against a service topology, but with one addition most chaos tooling skips: before every experiment, an AI agent writes down a falsifiable prediction of what should happen, and after the experiment runs, Kintsugi automatically grades the actual outcome against that prediction. When they disagree, that's not a bug in the tool — that's a real resilience gap the experiment just found.

It's named for the Japanese art of repairing broken pottery with gold: the break isn't hidden, it's what makes the piece more valuable. Deliberately breaking a service, on the record, with a graded hypothesis attached, is how you find out what's actually resilient and what's actually a crack.

Two interfaces over the same engine, so they can never disagree: an **MCP (Model Context Protocol) plugin**, so any MCP-compatible agent (Claude Desktop, Claude Code, Cowork, or a custom Claude Agent SDK app) can run and reason about experiments in plain English — *"run a pod-kill experiment on checkout-service and tell me if it survived"* — and a **CLI** for anyone who'd rather run it from a terminal or CI job.

## Why this design

| Design choice | Reasoning |
|---|---|
| Hypothesis-first, not dashboard-first | Most chaos programs run the experiment, then a human eyeballs Grafana afterward and decides if it "looked okay." Kintsugi makes the assumption explicit and falsifiable *before* the fault is injected, then grades it automatically — the same discipline as a pre-registered scientific experiment. |
| Hybrid heuristic + LLM hypothesis engine | The LLM path (Claude) reasons over a topology it's never seen before; the heuristic path is a deterministic fallback if the LLM call fails, times out, or returns garbage — so the pipeline degrades gracefully instead of going dark mid-experiment. |
| Blast-radius risk gate, enforced in code | **The experiment's configuration decides whether human approval is required — not the AI's confidence in its own hypothesis.** A confident model can still be wrong; a risk policy can't be talked out of its job. Single-point-of-failure, high-criticality targets are always high-risk, no exceptions. |
| Approval is separate, attributable state — not a parameter | See "A bug I found in review" below: `propose_experiment` (predicts, never executes) and `approve_experiment` (a distinct, named action) are different calls from `run_chaos_experiment` (which only checks status, never sets it). Nothing that executes a fault can also grant its own permission to do so. |
| Runtime auto-abort | If a target's observed error rate blows past a safety threshold mid-experiment, the fault is automatically rolled back instead of running for its full configured duration — a real safety rail, not just a pre-flight check. |
| Simulated backend by default, real backend documented | `SimulatedClusterBackend` models a small topology in-memory so the entire pipeline (hypothesis → fault → grading) runs with zero setup: no cluster, no cloud account, no API key. `KubernetesClusterBackend` is the real integration point — native pod-kill via the `kubernetes` client, Chaos Mesh CRs for latency/CPU faults — documented and structured but intentionally left for whoever points this at a real cluster, exactly like sre-copilot's `data_store.py` documents the swap to real Prometheus/PagerDuty. |

## Architecture

```
        kintsugi/topology.py
   (service graph: replicas, retry,
    circuit breaker, timeout, deps)
                │
                ▼
   ┌─────────────────────┐
   │ blast_radius.py       │  risk assessment only (low/medium/high) —
   │ assess_risk(spec)     │  computed from the experiment's config, not
   │                       │  from anyone's confidence in the outcome
   └──────────┬───────────┘
              ▼
   ┌─────────────────────┐
   │ hypothesis_engine.py  │  Claude (LLM) reasoning ──fallback──▶ heuristic rules
   └──────────┬───────────┘  returns: predicted per-service status + confidence
              ▼
   ┌─────────────────────┐
   │ approvals.py           │  create_proposal() bundles risk + hypothesis into
   │ propose → approve      │  a Proposal ("auto_approved" or "pending_approval").
   │                        │  approve(id, approved_by) is a SEPARATE, named call —
   │                        │  nothing that executes can also grant this itself.
   └──────────┬───────────┘
              ▼  (only if auto_approved or approved)
   ┌─────────────────────┐
   │ cluster_backend.py    │  SimulatedClusterBackend (default, zero setup)
   │  .apply_fault(spec)   │  or KubernetesClusterBackend (real cluster,
   │                       │  documented integration point)
   │  auto-aborts if error │
   │  rate breaches safety │
   │  threshold mid-run    │
   └──────────┬───────────┘
              ▼
   ┌─────────────────────┐
   │  scorer.py            │  grades actual vs. predicted per service:
   │                       │  match / gap_found / over_predicted
   └──────────┬───────────┘
              ▼
   ┌─────────────────────┐
   │  reporter.py          │  human-readable game-day report
   └──────────────────────┘

   orchestrator.py ties propose → execute_proposal together.
   server.py wraps all of the above as MCP tools (list_services,
   propose_experiment, approve_experiment, run_chaos_experiment,
   list_pending_approvals, run_full_backtest, …)
```

## A bug I found in review (and why it mattered)

The first version of this project had `run_experiment(spec, approved=False)` and an MCP tool `run_chaos_experiment(..., approved: bool)` — the *same call* that executed the fault also carried the flag that was supposed to gate it. That means whoever makes that one call — including an AI agent operating the MCP tool, or a single click in the browser demo — gets to decide its own approval. The "human sign-off required" story only holds if a human is actually in that loop; a boolean parameter next to the execute button doesn't guarantee that.

The fix, in `kintsugi/approvals.py`: approval is now separate, attributable *state*, not a parameter.

1. `propose_experiment(spec)` computes risk + a hypothesis and returns a `Proposal`. It never executes anything, regardless of risk.
2. Low-risk proposals are auto-approved. Medium/high-risk proposals start as `pending_approval`.
3. `approve(proposal_id, approved_by)` is a *distinct* call, required for any pending proposal, and it records who approved it and when.
4. `execute_proposal(proposal_id)` only runs if the proposal's status is already `auto_approved` or `approved` — it checks state, it never sets it.

The browser demo (`docs/index.html`) had the matching UI problem: a one-click "Run" button on every canned experiment silently passed `approved=true`, and a "Run (pre-approved)" button sat right next to the safe "propose" button with no distinction in how easy they were to click. Both are fixed the same way: proposing (seeing the hypothesis and risk) is always a single click; running a medium/high-risk experiment requires typing the target service's name and a name to attribute the approval to before the Run button even becomes clickable.

Honest limits of this fix, worth saying out loud: there's no real identity/auth layer in this demo, so an MCP agent could still call `propose_experiment` and then `approve_experiment` itself in the same conversation turn — nothing here cryptographically proves a *human* approved it. What the fix actually buys is that self-approval is no longer invisible or free: it's a second, distinct, named, logged action instead of a default parameter value, which is what makes it visible in an audit trail and gives a real integration (real auth, Slack approval buttons, PagerDuty) something to hook into.

### Follow-up hardening: an allowlist for WHO can approve

Fixing the self-approval bug still left a gap: `approve(id, approved_by="anything I feel like typing")` accepted any non-empty string as a valid approver. A name isn't the same as permission. `kintsugi/authorization.py` adds a simple allowlist — by default `rh`, `rr`, `ramya` (case-insensitive, override with the `KINTSUGI_AUTHORIZED_APPROVERS` env var) — and `approvals.approve()` now rejects any name not on it, even a real, honestly-typed one:

```bash
python demo.py --experiment pod-kill --target payment-service --magnitude 1.0 \
    --approve --approved-by "someone-not-on-the-list"
# BLOCKED: 'someone-not-on-the-list' is not on the authorized approvers list (ramya, rh, rr). Approval denied.
```

The browser demo (`docs/index.html`) enforces the same list client-side: the "Approve & Run" button only becomes clickable once the typed approver name matches the allowlist *and* the typed target name matches the experiment — a real name that isn't authorized still leaves it disabled.

This is still an allowlist, not real authentication — there's no password or identity proof behind the string "ramya", so it's a demonstration of the *shape* of access control, not a production auth system. The honest next step (see Roadmap) is swapping `is_authorized()` for a real check: SSO/IdP group membership for a web UI, or a verified Slack user ID for a ChatOps approval button.

## Quickstart

```bash
pip install -r requirements.txt

# Full backtest across the canned 4-experiment suite (works with zero setup):
python demo.py

# Detailed trace of one experiment — including the one that found a real gap:
python demo.py --trace E2

# See every service and canned experiment, with its risk tier:
python demo.py --list

# Ad-hoc experiment: shows the hypothesis + risk. If it's medium/high risk,
# it's BLOCKED until you re-run with --approve and a NAME ON THE ALLOWLIST
# (default: rh, rr, ramya — see kintsugi/authorization.py):
python demo.py --experiment pod-kill --target payment-service --magnitude 1.0
python demo.py --experiment pod-kill --target payment-service --magnitude 1.0 \
    --approve --approved-by "ramya"

# Run the test suite (33 tests: risk assessment, heuristic predictions,
# scoring, the approval workflow, the approver allowlist, and end-to-end verdicts):
pytest -q

# Run it as an MCP plugin (attach from Claude Desktop/Code/Cowork):
python -m kintsugi.server
```

Optional: copy `.env.example` to `.env` and set `ANTHROPIC_API_KEY` to switch the hypothesis engine from heuristic mode to real Claude reasoning over the topology.

## Actual backtest results (measured, not aspirational)

```
n_experiments: 4
hypothesis_exact_match_pct: 75.0
gaps_found: 1
gap_experiment_ids: ['E2']
```

The one gap is the headline, not a flaw in the numbers. **E2** injects 250ms of latency on `payment-service`'s call to `payment-gateway` (payment-service has no timeout configured). The hypothesis engine reasonably assumed `checkout-service`'s circuit breaker would contain the blast radius the same way it does for a hard failure — and predicted "degraded." What actually happened: the breaker is tuned to trip on a hard error *rate*, and a dependency that's slow-but-technically-alive slips past that trigger far more easily than an outright failure does, so `checkout-service` also went to "failed." That's a real, well-known chaos-engineering finding (breakers built for hard errors routinely miss latency-based degradation) — and it's exactly the kind of gap a hypothesis-and-grading loop is supposed to surface. Run `python demo.py --trace E2` to see the full trace.

## How valid is this, honestly

**What's real:** the fault injection, the safety rails (blast-radius gate, runtime auto-abort), and the hypothesis-vs-actual grading methodology are all genuinely how chaos programs and game days work at companies that run them — you write down what you expect before you break something, then check.

**What's a demo, not a claim:** `SimulatedClusterBackend` models a topology I built for this repo — 5 services, one deliberate weak point — not a real production system. A 75% hypothesis-match rate is a real, measured number *on this demo topology*, not evidence the approach generalizes to an arbitrary production architecture it's never seen. The defensible claim is about the *architecture and methodology* (pre-registered hypotheses, automated blast-radius gating, grading real outcomes instead of eyeballing a dashboard), not "this makes any system resilient." `KubernetesClusterBackend` is the honest next step: the same pipeline, pointed at pods that actually get killed. See `k8s/demo-services.yaml` and `k8s/chaos-mesh-examples.yaml` to run it for real against a local `kind`/`k3s` cluster.

## Going live (pointing this at a real cluster)

1. `kind create cluster --name kintsugi && kubectl apply -f k8s/demo-services.yaml`
2. Install Chaos Mesh: `curl -sSL https://mirrors.chaos-mesh.org/v2.6.3/install.sh | bash`
3. Implement `KubernetesClusterBackend.apply_fault()` in `kintsugi/cluster_backend.py` — native pod-kill via the `kubernetes` Python client, `kubectl apply -f k8s/chaos-mesh-examples.yaml` (or the Python Chaos Mesh CRD client) for latency/CPU faults, and poll a real Prometheus endpoint for error rate/latency during the experiment window.
4. Pass `backend=KubernetesClusterBackend(...)` into `kintsugi.orchestrator.execute_proposal(...)`.

The risk assessment, approval workflow, auto-abort threshold, hypothesis engine, and scorer don't change — only the backend that actually executes the fault does. If you're wiring this to a real approval flow (Slack button, PagerDuty, an internal tool), that's exactly what should call `approve_experiment` — not the same agent/service that's asking to run the experiment in the first place.

## Repo layout

```
kintsugi/
├── kintsugi/
│   ├── topology.py          # service graph (replicas, retry, breaker, timeout, deps)
│   ├── experiments.py       # ExperimentSpec / ExperimentType definitions
│   ├── blast_radius.py      # risk assessment (low/medium/high) from the experiment's config
│   ├── approvals.py         # propose -> approve -> execute state machine (the self-approval bug fix)
│   ├── authorization.py     # allowlist of who may approve (rh, rr, ramya by default)
│   ├── cluster_backend.py   # SimulatedClusterBackend (default) + KubernetesClusterBackend (real, documented)
│   ├── hypothesis_engine.py # LLM + heuristic hypothesis generation
│   ├── scorer.py            # grades actual vs. predicted outcomes
│   ├── reporter.py          # builds/prints the game-day report
│   ├── orchestrator.py      # propose_experiment + execute_proposal, ties everything together
│   └── server.py            # MCP server exposing everything as agent tools
├── eval/
│   ├── fixtures.py          # the 4 canned experiments (E1-E4)
│   └── backtest.py          # replays the suite, measures accuracy
├── k8s/
│   ├── demo-services.yaml       # deploy the demo topology to a real cluster
│   └── chaos-mesh-examples.yaml # Chaos Mesh CRs matching E1-E4
├── docs/index.html          # public, no-install browser demo (GitHub Pages serves this)
├── tests/test_kintsugi.py   # pytest suite (16 tests)
├── demo.py                  # `python demo.py`, `--trace E2`, `--list`, ad-hoc runs
└── RESUME_AND_INTERVIEW_GUIDE.md
```

## Publishing the live demo (so anyone with the link can try it — no install)

`docs/index.html` is a self-contained, dependency-free reimplementation of the topology model, hypothesis engine, fault propagation, and scorer in vanilla JavaScript. It runs entirely in the visitor's browser — no server, no API key, no Python.

1. Push this repo to GitHub as `kintsugi` (exact name matters for the URL above).
2. On GitHub: **Settings → Pages → Build and deployment → Source: "Deploy from a branch"** → Branch: `main`, Folder: `/docs` → **Save**.
3. Wait ~1 minute, then visit `https://<your-username>.github.io/kintsugi/` — it updates automatically on every push to `main`.

## Push to GitHub

```bash
cd kintsugi
git init
git add .
git commit -m "Initial commit: Kintsugi AI chaos engineering copilot"
git branch -M main
git remote add origin https://github.com/<your-username>/kintsugi.git
git push -u origin main
```

## Roadmap / what I'd build next

- Wire up `KubernetesClusterBackend` for real (native pod-kill + Chaos Mesh CRs + live Prometheus metrics) and re-run the backtest against a real `kind` cluster instead of the simulation.
- A held-out topology the heuristic rules weren't tuned against, to measure whether the *approach* generalizes rather than just this demo topology.
- A minimal FastAPI + dashboard layer (same pattern as sre-copilot) for clicking through experiment history instead of only CLI/MCP.
- Persist experiment history + reports to a real datastore instead of an in-memory run, so a game day's results survive a restart.
- Feed `docs/postmortem-history` (or an actual incident tracker) into the hypothesis engine so predictions can cite *"this matches the gap found in E2 last quarter"* instead of reasoning from the topology alone each time.
