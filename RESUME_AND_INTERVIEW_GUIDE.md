# Resume & Interview Guide — Kintsugi

## Resume bullet (pick one)

- Built an AI-hypothesis-driven chaos engineering tool that predicts a service's blast radius before a fault is injected and automatically grades the actual outcome against that prediction, surfacing a real circuit-breaker gap (breakers tuned for hard errors miss latency-based degradation) in its own demo topology.
- Designed and shipped an MCP plugin + CLI for chaos engineering with a code-enforced blast-radius approval gate and runtime auto-abort, so an AI agent can propose and run fault-injection experiments without being able to bypass human sign-off on high-risk targets.
- Caught and fixed a self-approval bug in my own design during review: an `approved: bool` parameter let the same call that executed a chaos experiment also set its own permission to do so. Refactored to a propose → approve → execute state machine where approval is a separate, named, attributable action — the same pattern real ChatOps/incident tooling uses (a distinct "Approve" action, not a flag next to "Run"). Then hardened it further with an approver allowlist, since a named approver isn't the same as an authorized one.

## One-liner for a portfolio page

"Kintsugi: an AI agent writes a falsifiable prediction before a chaos experiment runs, then grades reality against it — 3 of 4 canned experiments matched, one found a real resilience gap."

## Anticipated interview questions

**"Is this running against a real production system?"**
No — by default it runs against `SimulatedClusterBackend`, an in-memory model of a 5-service demo topology I designed with one deliberate weak point. The fault injection logic, blast-radius gate, and grading methodology are the same ones used in real chaos programs; `KubernetesClusterBackend` (documented, not wired up) is the honest next step — same pipeline, pointed at pods that actually get killed on a `kind`/`k3s` cluster. I was deliberate about not overstating this: see the README's "How valid is this, honestly" section.

**"Isn't 75% hypothesis accuracy a bad number?"**
It's the point. A 100% match rate on 4 experiments I designed myself would mean nothing — either the topology is too simple to be interesting, or the "hypothesis" was written to match a known answer. The gap in E2 is a genuine, well-known chaos-engineering finding: circuit breakers tuned to trip on a hard error rate routinely miss slow-but-technically-alive failures. Finding and being honest about that gap is more valuable than a clean number.

**"Why does the AI not just execute experiments freely?"**
Because a confident model can still be wrong, and I didn't want the system's safety to depend on the AI's own confidence in itself. `blast_radius.py` computes a risk tier from the *experiment's configuration* (single point of failure? high criticality? how much of the blast radius?) — that's enforced in code before anything runs, independent of what the hypothesis engine predicts. Medium/high risk always requires human approval; there's no code path that bypasses it.

**"Walk me through a bug you found in your own design."**
The first version had `run_experiment(spec, approved=False)` and a matching MCP tool with an `approved: bool` parameter — the same call that executed the fault also carried the flag gating it. That meant whoever made that one call, including an AI agent through the MCP tool, could just set `approved=True` itself; the "approval gate" was cosmetic. I caught it while reviewing the browser demo, where the same bug showed up as a UI problem: a one-click "Run" button on every canned experiment silently passed `approved=true` with no confirmation step. I fixed both by moving approval into separate, attributable state (`kintsugi/approvals.py`): `propose_experiment` only predicts, `approve_experiment` is a distinct named call, and `execute_proposal` checks status but can never set it. It's the same separation sre-copilot uses between diagnosing an incident and a human clicking "Approve & Execute" on the remediation — propose and decide are different actions, not one call with a flag.

**"Doesn't fixing self-approval still leave a hole — what stops someone from just typing a fake name?"**
It did, initially — `approve()` only checked that `approved_by` was non-empty, so any string counted as a valid approver. `kintsugi/authorization.py` closes that with an allowlist: only `rh`, `rr`, and `ramya` (configurable via an env var) can actually approve anything; every other name is rejected regardless of how legitimate it looks, and the browser demo's "Approve & Run" button stays disabled client-side until the typed name matches. I'm upfront in the README that this is still not real authentication — no password, no SSO, no proof the string was typed by the person it names — it's meant to show the *shape* of an access-control check with an obvious seam to swap in a real identity provider later.

**"What happens if the LLM call fails or hallucinates a bad answer?"**
`hypothesis_engine.generate_llm()` wraps the Claude call in a try/except; on any failure (missing API key, network error, malformed JSON, empty predictions) it falls back to the deterministic heuristic engine and tags the reasoning so it's visible in the report. The pipeline never blocks or goes dark waiting on an LLM call.

**"How would you extend this for a real company?"**
Point `topology.py` at a real service graph (pulled from a service mesh, Backstage catalog, or a Kubernetes discovery pass instead of hand-written), implement `KubernetesClusterBackend` against a staging cluster first, and keep the blast-radius gate as the actual safety mechanism — start with tiny magnitudes and a human approving every run, and only expand as confidence builds, the same way real game-day programs ramp up.

**"What would you change if you rebuilt this?"**
I'd build the held-out topology test from the roadmap first — right now the 75%/one-gap result is measured on the same topology I designed the heuristic rules against, so it's an honest regression baseline, not proof the approach generalizes to a topology it's never seen.
