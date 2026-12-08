#!/usr/bin/env python3
"""End-to-end smoke test for the self-hosted stack (`docker compose up -d`).

Walks the first-run journey exactly as the dashboard does and prints one line
per step:

    signup -> tenant -> consent -> agent template -> publish -> prompt -> routes

Usage (from the repository root, with the stack running):

    python3 scripts/smoke-compose.py            # ports/keys from .env
    python3 scripts/smoke-compose.py --verbose

Every call goes to 127.0.0.1 on the ports published in `.env`; nothing leaves
the machine. It creates a throwaway account + tenant, so run it against a local
stack only. Exit code 0 means every step passed.
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_env(path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    if not path.exists():
        sys.exit(f"missing {path} — cp .env.example .env first")
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            env[key] = value
    return env


def call(method: str, url: str, body=None, headers=None, timeout: int = 30):
    data = json.dumps(body).encode() if body is not None else None
    request_headers = {"Accept": "application/json", **(headers or {})}
    if data:
        request_headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=request_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()
    except Exception as exc:  # noqa: BLE001 - a dead stack must fail loudly, not raise
        return 0, f"{type(exc).__name__}: {exc}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", default=str(ROOT / ".env"), help="compose env file to read ports/keys from")
    parser.add_argument("--verbose", action="store_true", help="print response bodies for failures")
    args = parser.parse_args()

    env = load_env(Path(args.env_file))
    api = f"http://127.0.0.1:{env.get('API_PORT', '3000')}"
    web = f"http://127.0.0.1:{env.get('WEB_PORT', '3001')}"
    gateway = f"http://127.0.0.1:{env.get('SUPABASE_PORT', '54321')}"
    anon = env.get("SUPABASE_ANON_KEY", "")
    failures: list[str] = []

    def step(name: str, ok: bool, detail: str = "", body: str = "") -> None:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}{(' — ' + detail) if detail else ''}")
        if not ok:
            failures.append(name)
            if args.verbose and body:
                print(f"         {body[:400]}")

    print("1. Infrastructure")
    for name, url in (("api /healthz", f"{api}/healthz"), ("web /", web + "/"),
                      ("gateway /auth/v1/health", f"{gateway}/auth/v1/health")):
        status, body = call("GET", url)
        step(name, status == 200, str(status), body)

    print("2. Account + tenant")
    email = f"smoke-{uuid.uuid4().hex[:8]}@example.com"
    status, body = call("POST", f"{gateway}/auth/v1/signup",
                        {"email": email, "password": "Smoke-passw0rd-1"}, {"apikey": anon})
    step("signup", status == 200, str(status), body)
    if status != 200:
        return 1
    payload = json.loads(body)
    token, user_id = payload["access_token"], payload["user"]["id"]
    auth = {"Authorization": f"Bearer {token}", "apikey": anon}
    rest = {**auth, "Prefer": "return=representation"}
    status, body = call("POST", f"{gateway}/rest/v1/tenants",
                        {"owner_id": user_id, "name": "Smoke Villa", "vertical": "villa"}, rest)
    step("tenant insert (RLS)", status == 201, str(status), body)
    if status != 201:
        return 1
    tenant_id = json.loads(body)[0]["id"]

    print("3. Consent")
    status, body = call("GET", f"{api}/api/inbox/consent?locale=en", headers=auth)
    notice = json.loads(body) if status == 200 else {}
    step("inbox consent notice", status == 200, str(status), body)
    status, body = call("GET", f"{api}/api/policy")
    policy = json.loads(body) if status == 200 else {}
    step("policy versions", status == 200,
         f"{policy.get('consent_version')}/{policy.get('terms_version')}/{policy.get('privacy_version')}", body)
    status, body = call("POST", f"{gateway}/rest/v1/consents", {
        "tenant_id": tenant_id, "user_id": user_id, "kind": "whatsapp_link",
        "doc_version": policy.get("consent_version"), "terms_version": policy.get("terms_version"),
        "privacy_version": policy.get("privacy_version"), "scrolled_to_end": True,
        "user_agent": "smoke-compose/1.0",
    }, rest)
    step("dashboard consent row", status == 201, str(status), body)
    status, body = call("POST", f"{api}/api/inbox/consent", {
        "tenant_id": tenant_id, "expected_revision": notice.get("revision"),
        "version": notice.get("version"), "displayed_text": notice.get("text"),
        "explicit_opt_in": True, "locale": notice.get("locale"),
    }, auth)
    step("inbox consent acceptance", status == 200, str(status), body)

    print("4. Agent template")
    status, body = call("POST", f"{api}/api/onboarding/template", {
        "tenant_id": tenant_id, "template": "receptionist",
        "admin_phone": "+6281234567890", "request_id": str(uuid.uuid4()),
    }, auth)
    installed = json.loads(body).get("automations_installed") if status == 200 else None
    step("template install", status == 200, f"automations={installed}", body)
    status, body = call("GET", f"{api}/api/agents/me/flow", headers=auth)
    needs = len(json.loads(body)["draft"].get("needs", [])) if status == 200 else -1
    step("flow draft", status == 200, f"needs={needs}", body)

    print("5. Publish")
    status, body = call("POST", f"{api}/api/agents/me/publish", {}, auth)
    receipt = json.loads(body) if status == 200 else {}
    step("publish (no realtime provider)", status == 200 and bool(receipt.get("published_at")),
         f"published_at={receipt.get('published_at')} provider_synced={receipt.get('provider_synced')}", body)

    print("6. Prompt")
    status, body = call("GET", f"{api}/api/knowledge", headers=auth)
    step("prompt renders", status == 200 and "gagal dirender" not in body, str(status), body)

    print("7. Dashboard routes")
    for path in ("/", "/login", "/signup", "/start", "/setup"):
        status, body = call("GET", web + path)
        step(f"web {path}", status == 200, str(status), body)

    print()
    if failures:
        print(f"FAILED ({len(failures)}): {', '.join(failures)}")
        return 1
    print("All steps passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
