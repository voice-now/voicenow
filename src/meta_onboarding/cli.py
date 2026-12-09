"""`python -m src.meta_onboarding` — the same wizard, from inside the container.

``connect`` reads the App secret, access token and PIN with :func:`getpass` so
they never reach the shell history or a process argument list, calls the same
``service.py`` functions as the HTTP API, prints only stages, masked ids and the
next action, and exits non-zero when a stage is blocked.

``status`` prints the stored position. ``reset`` returns to idle without
touching the token.

The acting business comes from ``TENANT_ID``, or from the single-business
install claim, so an operator never types an id.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from typing import Any

from src import install
from src.meta_onboarding import service, state as state_mod


def tenant_id() -> str:
    """The business this container serves: env first, then the install claim."""
    value = os.environ.get("TENANT_ID", "").strip()
    if value:
        return value
    snapshot = install.install_state()
    if snapshot.tenant_id:
        return snapshot.tenant_id
    raise RuntimeError("This install has no owner yet. Create the owner account on /login first.")


def _print(payload: dict[str, Any]) -> None:
    stage = payload.get("stage") or "?"
    print(f"stage: {stage}")
    for row in payload.get("missing") or []:
        print(f"  missing: {row.get('stage')} — {row.get('label')}")
    for key in ("app_id", "waba_id", "phone_number_id"):
        if payload.get(key):
            print(f"  {key}: {payload[key]}")
    expiry = payload.get("token_expiry") or {}
    if expiry.get("state") == "expiring":
        print(f"  token expires in {expiry.get('hours_remaining')} hours")
    if payload.get("public_url_ok") is False:
        print("  public URL: not reachable yet")


def _ask(label: str, *, secret: bool = False) -> str:
    if secret:
        return getpass.getpass(label).strip()
    return input(label).strip()


def _fail(exc: Exception) -> int:
    if isinstance(exc, service.ServiceError):
        print(f"blocked: {exc.problem.message}", file=sys.stderr)
        if exc.problem.next_step:
            print(f"next: {exc.problem.next_step}", file=sys.stderr)
        return 2
    print(f"blocked: {type(exc).__name__}: {exc}", file=sys.stderr)
    return 2


def _connect(tenant: str, args: argparse.Namespace) -> int:
    current = state_mod.load(tenant)
    if not current.at_least("token_verified"):
        app_id = args.app_id or _ask("App ID: ")
        app_secret = _ask("App secret (hidden): ", secret=True)
        token = _ask("Access token (hidden): ", secret=True)
        result = service.save_secrets(tenant, app_id, app_secret, token)
        _print(result)
        expiry = result.get("token_expiry") or {}
        if expiry.get("state") == "expiring":
            print(
                f"warning: the token expires in {expiry.get('hours_remaining')} hours. "
                "Create a System User token in Meta Business Settings for a permanent one."
            )

    current = state_mod.load(tenant)
    if not current.at_least("waba_resolved"):
        found = service.discover(tenant, phone_number_id=args.phone_number_id)
        candidates = found.get("candidates") or []
        if not candidates:
            print("No account was found. Open WhatsApp Manager and copy the WABA ID.")
            waba_id = args.waba_id or _ask("WABA ID: ")
        elif len(candidates) == 1 and args.waba_id is None:
            waba_id = str(candidates[0]["waba_id"])
            print(f"account: {candidates[0].get('name') or 'found'} ({candidates[0]['masked_id']})")
        else:
            for index, candidate in enumerate(candidates, start=1):
                print(f"  {index}. {candidate.get('name') or 'unnamed'} ({candidate['masked_id']})")
            waba_id = args.waba_id or _ask("WABA ID to use: ")
        phone = args.phone_number_id or _ask("Phone Number ID: ")
        result = service.bind(tenant, waba_id, phone)
        _print(result)

    current = state_mod.load(tenant)
    if not current.at_least("app_linked"):
        _print(service.link(tenant))

    current = state_mod.load(tenant)
    if not current.at_least("webhook_registered"):
        result = service.register_webhook(tenant)
        _print(result)
        if not result.get("ok"):
            print(
                "The webhook was not registered because the public URL does not answer yet. "
                "Set PUBLIC_BASE_URL to an https origin (cloudflared tunnel or tailscale funnel), "
                "then run this command again."
            )
            return 2

    current = state_mod.load(tenant)
    if not current.payload.get("number_registered"):
        pin = _ask("Six-digit PIN (hidden): ", secret=True)
        _print(service.register_number(tenant, pin))

    progress = service.prove_inbound(tenant)
    proof = progress.get("proof") or {}
    if proof.get("replied"):
        print("ok: an inbound message arrived and the agent replied")
    elif proof.get("received"):
        print("received: an inbound message arrived, waiting for the reply")
    else:
        print("waiting: send one WhatsApp message to the number from your phone")
    _print(progress)
    return 0 if progress.get("stage") == "inbound_proven" else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m src.meta_onboarding")
    sub = parser.add_subparsers(dest="command", required=True)
    connect = sub.add_parser("connect", help="run the one-paste wizard")
    connect.add_argument("--app-id", default="")
    connect.add_argument("--waba-id", default="")
    connect.add_argument("--phone-number-id", default="")
    sub.add_parser("status", help="print the stored position")
    sub.add_parser("reset", help="return to idle, keeping the token")
    args = parser.parse_args(argv)

    try:
        tenant = tenant_id()
    except Exception as exc:  # noqa: BLE001 - printed with a next action
        print(f"blocked: {exc}", file=sys.stderr)
        return 2

    try:
        if args.command == "status":
            _print(service.status(tenant))
            return 0
        if args.command == "reset":
            _print(service.reset(tenant))
            return 0
        return _connect(tenant, args)
    except Exception as exc:  # noqa: BLE001 - mapped to a plain sentence
        return _fail(exc)


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
