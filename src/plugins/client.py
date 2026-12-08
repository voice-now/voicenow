"""Klien HTTP plugin dengan signing, idempotency, timeout, dan fail-safe.

Wire protocol (lihat §2.8 spesifikasi)::

    POST {base_url}/tools/{tool_name}
    X-VoiceNow-Plugin, X-VoiceNow-Tool, X-VoiceNow-Request-Id,
    X-VoiceNow-Tenant-Id, X-VoiceNow-Timestamp, X-VoiceNow-Signature

Bila plugin mati/timeout/SSRF/401/403/429/5xx, hasilnya SELALU
``{"ok": False, "fallback": "capture_only", "reason": ...}`` — percakapan tetap
jalan dan core tidak pernah mengarang hasil. Rahasia tidak masuk log/respons.
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Callable, Mapping
from typing import Any

import httpx

from src.plugins.manifest import PluginManifest, PluginToolSpec
from src.plugins.signing import (
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    resolve_public,
    sign_payload,
)

PLUGIN_HEADER = "X-VoiceNow-Plugin"
TOOL_HEADER = "X-VoiceNow-Tool"
REQUEST_ID_HEADER = "X-VoiceNow-Request-Id"
TENANT_ID_HEADER = "X-VoiceNow-Tenant-Id"

Resolver = Callable[[str, int], list[str]]


def _fallback(reason: str) -> dict[str, Any]:
    return {"ok": False, "fallback": "capture_only", "reason": reason}


def _client_error(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": message}}


class PluginClient:
    """Satu plugin = satu manifest + base URL + secret (nilai tidak pernah diekspos)."""

    def __init__(
        self,
        manifest: PluginManifest,
        *,
        base_url: str,
        secret: str = "",
        http_client: httpx.Client | None = None,
        resolver: Resolver | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.manifest = manifest
        self.base_url = str(base_url or "").strip().rstrip("/")
        self._secret = str(secret or "")
        self._http_client = http_client
        self._resolver = resolver
        self._clock = clock or time.time

    # -- urls/headers -----------------------------------------------------

    def tool_url(self, tool_name: str) -> str:
        return f"{self.base_url}/tools/{tool_name}"

    def _headers(
        self,
        tool_name: str,
        *,
        tenant_id: str,
        request_id: str,
        timestamp: str,
        raw_body: bytes,
    ) -> dict[str, str]:
        auth = self.manifest.auth
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "VoiceNow-Plugin/1",
            PLUGIN_HEADER: self.manifest.name,
            TOOL_HEADER: tool_name,
            REQUEST_ID_HEADER: request_id,
            TENANT_ID_HEADER: tenant_id,
            TIMESTAMP_HEADER: timestamp,
        }
        if auth.type == "hmac":
            headers[auth.header or SIGNATURE_HEADER] = sign_payload(
                self._secret, timestamp, raw_body
            )
        elif auth.type == "bearer":
            headers["Authorization"] = f"Bearer {self._secret}"
        return headers

    def _secret_ok(self) -> bool:
        return self.manifest.auth.type == "none" or bool(self._secret)

    # -- call -------------------------------------------------------------

    def call(
        self,
        tool_name: str,
        arguments: Mapping[str, Any] | None = None,
        *,
        tenant_id: str,
        context: Mapping[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """Panggil satu tool plugin; tidak pernah melempar untuk kegagalan upstream."""
        tenant = str(tenant_id or "").strip()
        if not tenant:
            return _client_error("tenant_required", "tenant_id is required for tenant isolation")
        spec: PluginToolSpec | None = self.manifest.tool(tool_name)
        if spec is None:
            return _client_error("unknown_tool", f"tool {tool_name!r} tidak ada di manifest")
        if not self._secret_ok():
            return _fallback("plugin_secret_missing")

        allowed, _reason, _addresses = resolve_public(self.base_url, resolver=self._resolver)
        if not allowed:
            return _fallback("ssrf_blocked")

        timestamp = str(int(self._clock()))
        rid = str(request_id or uuid.uuid4())
        body = {
            "tool": tool_name,
            "arguments": dict(arguments or {}),
            "context": dict(context or {}),
        }
        raw_body = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        headers = self._headers(
            tool_name,
            tenant_id=tenant,
            request_id=rid,
            timestamp=timestamp,
            raw_body=raw_body,
        )
        url = self.tool_url(tool_name)
        timeout = max(0.1, float(spec.timeout_s))

        try:
            if self._http_client is not None:
                response = self._http_client.post(
                    url, content=raw_body, headers=headers, timeout=timeout
                )
            else:
                with httpx.Client(timeout=timeout) as client:
                    response = client.post(url, content=raw_body, headers=headers, timeout=timeout)
        except httpx.TimeoutException:
            return _fallback("timeout")
        except httpx.HTTPError:
            return _fallback("upstream_unreachable")

        if response.status_code >= 400:
            return _fallback(f"upstream_{response.status_code}")

        try:
            payload = response.json()
        except ValueError:
            return _fallback("invalid_response")
        if not isinstance(payload, dict):
            return _fallback("invalid_response")
        if payload.get("ok") is True:
            result: dict[str, Any] = {"ok": True}
            if "result" in payload:
                result["result"] = payload["result"]
            if "usage" in payload:
                result["usage"] = payload["usage"]
            return result
        if payload.get("ok") is False:
            error = payload.get("error")
            return {
                "ok": False,
                "error": error if isinstance(error, dict) else {"code": "plugin_error"},
            }
        return _fallback("invalid_response")


__all__ = [
    "PLUGIN_HEADER",
    "PluginClient",
    "REQUEST_ID_HEADER",
    "TENANT_ID_HEADER",
    "TIMESTAMP_HEADER",
    "TOOL_HEADER",
]
