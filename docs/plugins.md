# Plugins

Plugins are how Voice Now extends beyond messaging and speech without growing
the core: booking, ticketing, CRM sync, sales follow-up — anything that can be
an HTTP service. The core never imports plugin code. It discovers a manifest,
signs requests with a shared secret, and degrades safely when the plugin is
down.

This guide covers:

- [Mental model](#mental-model)
- [PluginManifest](#pluginmanifest)
- [Tool specifications](#tool-specifications)
- [Registry and environment wiring](#registry-and-environment-wiring)
- [HTTP wire protocol](#http-wire-protocol)
- [HMAC-SHA256 signing](#hmac-sha256-signing)
- [SSRF protection](#ssrf-protection)
- [The `capture_only` fail-safe](#the-capture_only-fail-safe)
- [Building a plugin (reference server)](#building-a-plugin-reference-server)
- [Testing plugins](#testing-plugins)
- [Security checklist](#security-checklist)

## Mental model

```
Agent turn ──> PluginRegistry.call("booking", "booking_prepare", args)
                    │
                    ├─ plugin not enabled / not registered / not configured
                    │      → {"ok": false, "fallback": "capture_only", "reason": ...}
                    │
                    └─ PluginClient
                           ├─ SSRF check (HTTPS, public DNS)
                           ├─ sign raw JSON body (HMAC-SHA256 + timestamp)
                           ├─ POST {base_url}/tools/{tool_name}
                           └─ {"ok": true, "result": ...} | domain error | capture_only
```

Three rules make plugins safe by construction:

1. **The manifest owns the schema.** Only tools declared in a registered
   manifest are addressable through the registry, and `tool_specs()` is the
   single source for the agent's tool list.
2. **Failures are data, not exceptions.** `PluginClient.call()` never raises for
   upstream failures; it returns a typed degraded result so the conversation
   continues.
3. **The plugin owns its deployment.** URL and secret live in environment
   variables, so a plugin can be released independently.

The core ships the contract, the signed client and the registry. Wiring a new
plugin into an agent loop is a deliberate step: register the manifest, feed
`tool_specs()` into `LLMRequest.tools`, and route the model's tool calls through
`PluginRegistry.call()`. The booking integration also reads
`is_enabled("booking")` to decide whether the booking conversation flow is on.

## PluginManifest

`src/plugins/manifest.py` defines the model (Pydantic v2, `extra="forbid"`).

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `schema_version` | `"1"` | `"1"` | Only version 1 is accepted |
| `name` | `str` | required | `^[a-z][a-z0-9-]{2,63}$`; used to derive env names |
| `display_name` | `str` | required | Human label |
| `version` | `str` | required | Semver `x.y.z` |
| `description` | `str` | `""` | |
| `vendor` | `str` | `""` | |
| `homepage` | `HttpUrl \| None` | `None` | |
| `tools` | `list[PluginToolSpec]` | required | 1–50 unique tool names |
| `auth` | `PluginAuthSpec` | `hmac` | See below |
| `events` | `list[str]` | `[]` | `ticket.created`, `ticket.updated`, `conversation.ended` |
| `health_path` | `str` | `"/healthz"` | For monitoring |
| `min_core_version` | `str` | `"1.0.0"` | |

`PluginAuthSpec`:

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `type` | `"hmac" \| "bearer" \| "none"` | `"hmac"` | |
| `secret_env` | `str` | `""` | **Name** of the core-side env var — never the value |
| `header` | `str` | `"X-VoiceNow-Signature"` | Signature header for `hmac` |

A manifest never contains a secret. Secrets are read from the environment:

```python
from src.plugins.manifest import PluginAuthSpec, PluginManifest, PluginToolSpec

booking = PluginManifest(
    name="booking",
    display_name="Booking",
    version="1.0.0",
    description="Reservation availability and holds",
    tools=[
        PluginToolSpec(
            name="booking_prepare",
            description="Prepare a reservation hold",
            parameters={
                "type": "object",
                "properties": {
                    "date": {"type": "string", "format": "date"},
                    "time": {"type": "string"},
                    "party_size": {"type": "integer", "minimum": 1},
                },
                "required": ["date", "time", "party_size"],
            },
            side_effect="write",
            idempotent=True,
            timeout_s=3.0,
        ),
    ],
    auth=PluginAuthSpec(type="hmac", secret_env="PLUGIN_BOOKING_SECRET"),
)
```

## Tool specifications

| Field | Type | Default | Meaning |
| --- | --- | --- | --- |
| `name` | `str` | required | `^[a-z][a-z0-9_]{2,63}$` |
| `description` | `str` | required | Max 500 chars; shown to the LLM |
| `parameters` | `dict` | `{}` | JSON Schema (OpenAI function-tool subset) |
| `side_effect` | `"read" \| "write" \| "external"` | `"read"` | Drives confirmation UX |
| `idempotent` | `bool` | `False` | Safe to retry with the same request id |
| `timeout_s` | `float` | `15.0` | Per-tool HTTP timeout |

The manifest is the single source of truth for what the agent may call.
`PluginRegistry.tool_specs()` returns the active tool schemas for the runtime;
unregistered or disabled plugins never appear there.

## Registry and environment wiring

`src/plugins/registry.py` activates plugins per process:

| Variable | Example | Meaning |
| --- | --- | --- |
| `PLUGINS_ENABLED` | `booking,sales-engine` | Comma-separated, case-insensitive allowlist |
| `PLUGIN_<NAME>_URL` | `PLUGIN_BOOKING_URL=https://booking.example.com` | Base URL |
| `PLUGIN_<NAME>_SECRET` | `PLUGIN_BOOKING_SECRET=…` | Shared HMAC / bearer secret |

`<NAME>` is the manifest name uppercased with non-alphanumerics replaced by
underscores: `sales-engine` → `PLUGIN_SALES_ENGINE_URL`.

```python
from src.plugins.registry import get_plugin_registry

plugins = get_plugin_registry()
plugins.register(booking)                 # once, at startup

result = plugins.call(
    "booking",
    "booking_prepare",
    {"date": "2026-12-24", "time": "19:30", "party_size": 4},
    tenant_id="6d0f…",
    context={"conversation_id": "…"},
)
```

`call()` returns a degraded result (never raises) when the plugin is not
enabled, not registered, missing its URL or secret, blocked by SSRF, times out,
or answers with an HTTP error.

Observability: `PluginRegistry.status()` returns, per enabled plugin,
`{"enabled", "registered", "configured", "version", "tools"}` — no URLs or
secrets.

A plugin is considered callable only when **all** of these hold:

1. its name is in `PLUGINS_ENABLED`;
2. a manifest is registered;
3. `PLUGIN_<NAME>_URL` (or a test override) is set;
4. `PLUGIN_<NAME>_SECRET` is set, unless `auth.type == "none"`.

## HTTP wire protocol

Every tool call is one signed POST:

```http
POST /tools/booking_prepare HTTP/1.1
Content-Type: application/json
User-Agent: VoiceNow-Plugin/1
X-VoiceNow-Plugin: booking
X-VoiceNow-Tool: booking_prepare
X-VoiceNow-Request-Id: 1d4f0b0e-7b6a-4a43-9ab1-6d2f0a9c1b77
X-VoiceNow-Tenant-Id: 6d0f2c1e-…
X-VoiceNow-Timestamp: 1823558400
X-VoiceNow-Signature: 8f3a…   # hex HMAC-SHA256

{"tool":"booking_prepare","arguments":{"date":"2026-12-24","time":"19:30","party_size":4},"context":{"conversation_id":"…"}}
```

The JSON body is serialized compactly (`separators=(",", ":")`, UTF-8, no
trailing spaces). The signature is computed over the **raw bytes received by the
plugin**, not over a re-serialized object — always verify against the raw body.

Success response:

```json
{"ok": true, "result": {"hold_id": "H-8812", "expires_at": "2026-12-07T10:15:00Z"}, "usage": {}}
```

Domain error (the plugin was reached and understood the request):

```json
{"ok": false, "error": {"code": "slot_taken", "message": "19:30 is no longer available"}}
```

Anything else (non-2xx, timeout, invalid JSON, missing `ok`) becomes
`capture_only`.

## HMAC-SHA256 signing

The core and the plugin share one secret per plugin.

```
signature = hex( HMAC-SHA256( secret, f"{timestamp}.".encode() + raw_body ) )
```

- `X-VoiceNow-Timestamp` is Unix time in seconds.
- The signature covers the **timestamp as a string**, a literal `.`, and the raw
  request body. A replayed old payload cannot be re-signed without the secret.
- Freshness is enforced by the **receiver** (your plugin): reject when
  `abs(now - timestamp) > 300`. The core signs outbound calls; the helper
  `verify_payload()` is available for code that needs to verify the same scheme.
- Use a constant-time comparison (`hmac.compare_digest`).

Core helpers (`src/plugins/signing.py`):

```python
from src.plugins.signing import sign_payload, verify_payload

sign_payload(secret, timestamp, raw_body)     # -> hex string
verify_payload(secret, timestamp, raw_body, signature, now=time.time())
```

Verification pseudocode for any language:

```
expected = HMAC_SHA256_HEX(secret, timestamp + "." + raw_body)
fresh    = abs(now - int(timestamp)) <= 300
valid    = fresh and constant_time_equals(expected, header)
```

`auth.type: "bearer"` uses `Authorization: Bearer <secret>` instead of HMAC;
`auth.type: "none"` is only appropriate for plugins on a trusted network and
must expose no privileged tools as a result.

## SSRF protection

Before sending anything, `PluginClient` validates the plugin URL with the same
policy used by automation webhooks (`src/automation/webhook.py`):

- **HTTPS only.** `http://` is rejected.
- **Public hosts only.** `localhost`, `*.local`, `*.internal`, `*.localhost`,
  `*.localdomain`, `*.home.arpa`, `metadata.google.internal` and `instance-data`
  are rejected.
- **IP literals** that are private, loopback, link-local, reserved or multicast
  are rejected up front.
- **DNS resolution** happens at call time; every resolved address is checked.
  A public hostname that resolves to a private address is refused
  (`ssrf_blocked`), which closes the "public DNS → internal IP" gap.
- **Redirects are not followed**, so a plugin cannot bounce the core to an
  internal address through a 3xx response.

Because a plugin is an external service, its hostname must be publicly
resolvable and reachable from the API container. For local development, put the
plugin behind a tunnel with a public hostname instead of relaxing the guard.

## The `capture_only` fail-safe

When a plugin cannot produce a real answer, the core returns:

```json
{"ok": false, "fallback": "capture_only", "reason": "<reason>"}
```

The core does not create a ticket or capture row itself: the integration that
routed the tool call can capture the request (ticket, callback, manual
confirmation) instead of inventing availability, prices or booking ids. Reasons
you may see:

| Reason | Source | What happened |
| --- | --- | --- |
| `plugin_not_enabled` | registry | Name missing from `PLUGINS_ENABLED` |
| `plugin_unregistered` | registry | No manifest registered for that name |
| `plugin_unconfigured` | registry | Missing base URL or secret |
| `plugin_secret_missing` | client | `auth.type != "none"` and the secret is empty |
| `ssrf_blocked` | client | URL failed the SSRF policy / private DNS |
| `timeout` | client | Per-tool timeout elapsed |
| `upstream_unreachable` | client | DNS/connect/TLS failure |
| `upstream_<status>` | client | Plugin returned 4xx/5xx (e.g. `upstream_503`) |
| `invalid_response` | client | Non-JSON body, non-object, or missing `ok` |

Two client-side errors are **not** fallbacks because they indicate a core
programming mistake: `tenant_required` (empty `tenant_id`) and `unknown_tool`
(tool not in the manifest).

## Building a plugin (reference server)

A minimal FastAPI plugin that implements the contract, verification and a health
endpoint:

```python
# plugin/main.py
from __future__ import annotations

import hashlib
import hmac
import json
import os
import time

from fastapi import FastAPI, Header, HTTPException, Request

app = FastAPI(title="booking-plugin")
SECRET = os.environ["PLUGIN_BOOKING_SECRET"]
MAX_SKEW_S = 300

MANIFEST = {
    "schema_version": "1",
    "name": "booking",
    "display_name": "Booking",
    "version": "1.0.0",
    "tools": [
        {
            "name": "booking_prepare",
            "description": "Prepare a reservation hold",
            "side_effect": "write",
            "idempotent": True,
            "timeout_s": 3,
        }
    ],
    "auth": {"type": "hmac", "secret_env": "PLUGIN_BOOKING_SECRET"},
}


def _verify(raw: bytes, timestamp: str, signature: str) -> None:
    try:
        stamp = float(timestamp)
    except (TypeError, ValueError):
        raise HTTPException(status_code=401, detail="missing timestamp")
    if abs(time.time() - stamp) > MAX_SKEW_S:
        raise HTTPException(status_code=401, detail="stale timestamp")
    expected = hmac.new(
        SECRET.encode(), f"{timestamp}.".encode() + raw, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=401, detail="bad signature")


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/manifest")
def manifest() -> dict:
    """Optional convenience for operators; the core registers manifests itself."""
    return MANIFEST


@app.post("/tools/{tool_name}")
async def tool(
    tool_name: str,
    request: Request,
    signature: str = Header(alias="X-VoiceNow-Signature", default=""),
    timestamp: str = Header(alias="X-VoiceNow-Timestamp", default=""),
) -> dict:
    raw = await request.body()
    _verify(raw, timestamp, signature)
    body = json.loads(raw)
    if body.get("tool") != tool_name:
        raise HTTPException(status_code=400, detail="tool mismatch")
    args = body.get("arguments") or {}

    if tool_name != "booking_prepare":
        return {"ok": False, "error": {"code": "unknown_tool", "message": tool_name}}

    # A real implementation checks availability and writes the hold here.
    return {
        "ok": True,
        "result": {
            "hold_id": f"H-{abs(hash(json.dumps(args, sort_keys=True))) % 10000:04d}",
            "status": "held",
        },
    }
```

Operational notes:

- Answer `/healthz` quickly; the core does not call it as a liveness gate, but
  operators and dashboards do.
- Include `result` on success and `error.code`/`error.message` on domain
  failures. Never return HTML error pages.
- Use the request id (`X-VoiceNow-Request-Id`) as your idempotency key for
  write tools marked `idempotent: true`.
- The tenant id (`X-VoiceNow-Tenant-Id`) is mandatory; reject requests without
  it (the core already does) and scope every read/write by tenant.

## Testing plugins

`tests/test_plugin_contract.py` shows the pattern. The client accepts an injected
`httpx.Client`, resolver and clock, so nothing touches the network:

```python
import httpx
from src.plugins.client import PluginClient
from src.plugins.manifest import PluginManifest

manifest = PluginManifest(
    name="booking", display_name="Booking", version="1.0.0",
    tools=[{"name": "booking_prepare", "description": "Prepare"}],
)

def resolver(_host: str, _port: int) -> list[str]:
    return ["93.184.216.34"]          # public IP

http = httpx.Client(transport=httpx.MockTransport(handler))
client = PluginClient(manifest, base_url="https://plugin.example.com",
                      secret="test-secret", http_client=http,
                      resolver=resolver, clock=lambda: 1_700_000_000)
result = client.call("booking_prepare", {"party_size": 2}, tenant_id="t1")
```

Keep these guarantees under test:

- a valid signature is accepted and a tampered one rejected;
- timestamps older than 300 s are rejected;
- private/loopback DNS results produce `ssrf_blocked` **without** an HTTP call;
- timeouts, 5xx and invalid JSON produce `capture_only`;
- secrets never appear in logs, `status()` or responses.

## Security checklist

- [ ] HMAC verified on the raw body, constant-time comparison, ±300 s window.
- [ ] Secret loaded from the environment, never committed or logged.
- [ ] Tenant id required and enforced on every data access.
- [ ] HTTPS, public hostname, no redirects to internal addresses.
- [ ] Idempotent write tools honor `X-VoiceNow-Request-Id`.
- [ ] Error responses use the documented `{"ok": false, "error": …}` shape.
- [ ] No customer data or internal identifiers in manifests, logs or errors.
