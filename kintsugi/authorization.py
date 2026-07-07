"""Authorization — WHO is allowed to approve a chaos experiment.

approvals.py already fixed the bug where a caller could grant its own
approval. This closes a related gap: even after that fix, `approve(id,
approved_by="anything I feel like typing")` accepted literally any
non-empty string as a valid approver. Requiring a *name* is not the same
as requiring an *authorized* name.

This is a simple allowlist, not a real identity system — there's no
password, SSO, or cryptographic proof that the string "ramya" was
actually typed by Ramya. It exists to demonstrate the shape of a real
control (check the approver against a known set of people allowed to
approve this class of action) so a real deployment has an obvious place
to swap in the real thing: your IdP (Okta/Google Workspace) for a web
UI, or the verified Slack user ID from an interactive approval button
for a ChatOps flow, instead of a free-text field.
"""
import os

_DEFAULT_AUTHORIZED = {"rh", "rr", "ramya"}


def _load_authorized() -> set:
    """Reads KINTSUGI_AUTHORIZED_APPROVERS (comma-separated) if set,
    otherwise falls back to the default list. Matching is case-insensitive
    and trims whitespace.
    """
    override = os.environ.get("KINTSUGI_AUTHORIZED_APPROVERS")
    names = override.split(",") if override else _DEFAULT_AUTHORIZED
    return {name.strip().lower() for name in names if name.strip()}


AUTHORIZED_APPROVERS = _load_authorized()


def is_authorized(name: str) -> bool:
    return bool(name) and name.strip().lower() in AUTHORIZED_APPROVERS
