"""Registry plugin aktif: ``PLUGINS_ENABLED`` + ``PLUGIN_<NAME>_URL``/``_SECRET``.

Nama plugin dinormalisasi ke huruf besar/underscore untuk nama env
(``sales-engine`` → ``PLUGIN_SALES_ENGINE_URL``). Manifest tidak menyimpan
rahasia; nilai secret hanya dibaca dari environment (atau override test) dan
tidak pernah masuk ``status()``.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Mapping
from typing import Any

import httpx

from src.plugins.client import PluginClient
from src.plugins.manifest import PluginManifest, PluginToolSpec

Resolver = Callable[[str, int], list[str]]

_ENV_KEY = re.compile(r"[^A-Z0-9]+")


def env_key(name: str) -> str:
    """``sales-engine`` → ``SALES_ENGINE`` (dipakai ``PLUGIN_<KEY>_URL``)."""
    return _ENV_KEY.sub("_", str(name).upper()).strip("_")


def _fallback(reason: str) -> dict[str, Any]:
    return {"ok": False, "fallback": "capture_only", "reason": reason}


class PluginRegistry:
    """Katalog plugin yang aktif untuk proses ini."""

    def __init__(
        self,
        environ: Mapping[str, str] | None = None,
        *,
        http_client: httpx.Client | None = None,
        resolver: Resolver | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._environ = environ
        self._http_client = http_client
        self._resolver = resolver
        self._clock = clock
        self._manifests: dict[str, PluginManifest] = {}
        self._base_urls: dict[str, str] = {}
        self._secrets: dict[str, str] = {}

    # -- env --------------------------------------------------------------

    def env(self, name: str) -> str:
        source = self._environ if self._environ is not None else os.environ
        return str(source.get(name, "") or "")

    @property
    def enabled_names(self) -> tuple[str, ...]:
        raw = self.env("PLUGINS_ENABLED")
        names: list[str] = []
        for chunk in raw.split(","):
            name = chunk.strip().lower()
            if name and name not in names:
                names.append(name)
        return tuple(names)

    def is_enabled(self, name: str) -> bool:
        return str(name).strip().lower() in self.enabled_names

    # -- daftar/manifest --------------------------------------------------

    def register(
        self,
        manifest: PluginManifest,
        *,
        base_url: str = "",
        secret: str = "",
    ) -> PluginManifest:
        """Daftarkan manifest (opsional override URL/secret untuk test)."""
        name = manifest.name
        self._manifests[name] = manifest
        if base_url:
            self._base_urls[name] = base_url.strip().rstrip("/")
        if secret:
            self._secrets[name] = secret
        return manifest

    def manifest(self, name: str) -> PluginManifest | None:
        return self._manifests.get(name)

    def base_url(self, name: str) -> str:
        if name in self._base_urls:
            return self._base_urls[name]
        return self.env(f"PLUGIN_{env_key(name)}_URL").strip().rstrip("/")

    def secret(self, name: str) -> str:
        if name in self._secrets:
            return self._secrets[name]
        return self.env(f"PLUGIN_{env_key(name)}_SECRET")

    # -- klien ------------------------------------------------------------

    def client(self, name: str) -> PluginClient | None:
        """Klien siap pakai; ``None`` bila plugin belum aktif/terdaftar/terkonfigurasi."""
        manifest = self._manifests.get(name)
        if manifest is None or not self.is_enabled(name):
            return None
        base_url = self.base_url(name)
        if not base_url:
            return None
        secret = self.secret(name)
        if manifest.auth.type != "none" and not secret:
            return None
        return PluginClient(
            manifest,
            base_url=base_url,
            secret=secret,
            http_client=self._http_client,
            resolver=self._resolver,
            clock=self._clock,
        )

    # -- panggilan --------------------------------------------------------

    def call(
        self,
        name: str,
        tool_name: str,
        arguments: Mapping[str, Any] | None = None,
        *,
        tenant_id: str,
        context: Mapping[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """Fail-safe: alasan terdegradasi bertipe, bukan exception."""
        if not self.is_enabled(name):
            return _fallback("plugin_not_enabled")
        if self._manifests.get(name) is None:
            return _fallback("plugin_unregistered")
        client = self.client(name)
        if client is None:
            return _fallback("plugin_unconfigured")
        return client.call(
            tool_name,
            arguments,
            tenant_id=tenant_id,
            context=context,
            request_id=request_id,
        )

    # -- observability ----------------------------------------------------

    def tool_specs(self) -> dict[str, list[PluginToolSpec]]:
        """Tool yang boleh dipanggil agen, per plugin aktif dan terdaftar."""
        out: dict[str, list[PluginToolSpec]] = {}
        for name in self.enabled_names:
            manifest = self._manifests.get(name)
            if manifest is not None:
                out[name] = list(manifest.tools)
        return out

    def status(self) -> dict[str, dict[str, Any]]:
        """Ringkasan tanpa URL/secret (aman untuk /health)."""
        out: dict[str, dict[str, Any]] = {}
        for name in self.enabled_names:
            manifest = self._manifests.get(name)
            out[name] = {
                "enabled": True,
                "registered": manifest is not None,
                "configured": self.client(name) is not None,
                "version": manifest.version if manifest is not None else "",
                "tools": [tool.name for tool in manifest.tools] if manifest is not None else [],
            }
        return out


_REGISTRY: PluginRegistry | None = None


def get_plugin_registry() -> PluginRegistry:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = PluginRegistry()
    return _REGISTRY


def reset_plugin_registry() -> None:
    """Kembalikan singleton ke kosong (dipakai test)."""
    global _REGISTRY
    _REGISTRY = None


__all__ = [
    "PluginRegistry",
    "env_key",
    "get_plugin_registry",
    "reset_plugin_registry",
]
