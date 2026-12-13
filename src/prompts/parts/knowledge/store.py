"""KB store: path resolution, draft scope, schema validation, ``load_yaml``.

Part of the :mod:`src.prompts.knowledge` split; the facade re-exports every name here.
"""
from __future__ import annotations

import contextlib
import os
from contextvars import ContextVar
from pathlib import Path

import yaml


# P0-1: path KB demo eksplisit. DEFAULT_PATH = fallback relatif demo-only
# (container tetap baca /app/data/knowledge.yaml); override via env
# DEMO_KNOWLEDGE_PATH untuk test/isolasi. Jangan absolutkan fallback.
DEFAULT_PATH = Path("data/knowledge.yaml")


def default_path() -> Path:
    """Path KB demo efektif: swap eksplisit > env > fallback relatif.

    Swap langsung DEFAULT_PATH (preview/test) menang bila nilainya sudah
    bukan fallback bawaan; bila tak di-swap, env DEMO_KNOWLEDGE_PATH menang.
    """
    import src.prompts.knowledge as _facade  # late-bound: tests patch ``DEFAULT_PATH`` here

    if _facade.DEFAULT_PATH != Path("data/knowledge.yaml"):
        return _facade.DEFAULT_PATH
    _env = os.environ.get("DEMO_KNOWLEDGE_PATH")
    if _env:
        return Path(_env)
    return _facade.DEFAULT_PATH


# UI-A10: cakupan draft request-local untuk preview admin. ContextVar —
# tiap request/thread/async-task melihat nilainya sendiri, jadi dua preview
# paralel tidak bisa saling membaca draft, dan panggilan live (tanpa scope)
# selalu membaca path live. Preview endpoint memakai `draft_scope(data)`.
_draft_data: ContextVar[dict | None] = ContextVar("kb_draft_data", default=None)


@contextlib.contextmanager
def draft_scope(data: dict):
    """Aktifkan `data` (hasil validasi YAML draft) sebagai sumber KB untuk
    blok ini saja. Bersarang aman; reset mengembalikan nilai sebelumnya."""
    token = _draft_data.set(data)
    try:
        yield data
    finally:
        _draft_data.reset(token)


def draft_data() -> dict | None:
    """Data draft aktif untuk konteks ini, atau None (jalur live)."""
    return _draft_data.get()

REQUIRED_TOP_KEYS = {"identity", "offerings", "policies", "faq"}
REQUIRED_IDENTITY_KEYS = {"name"}
REQUIRED_OFFERING_KEYS = {"id", "name"}
# checkin/checkout/cancellation_days opsional: KB tenant hanya memuat kebijakan yang
# memang diberikan tenant (seed placeholder vertikal dibuang 2026-09-22).
REQUIRED_POLICY_KEYS: set[str] = set()
REQUIRED_FAQ_KEYS = {"q", "a"}

# DEMO-KB-LEGAL (2026-09-29): section legal & payment opsional — file lama tanpa
# keduanya tetap sah; bila ada, strukturnya divalidasi (legal.terms/privacy/refund
# = list string TTS-ready; payment = mapping string).
LEGAL_SUBKEYS = ("terms", "privacy", "refund")
PAYMENT_SUBKEYS = ("methods", "billing_cycle", "topup", "refund_ref", "source_page")

# NAT-02/NAT-06: optional identity extensions — validated if present, not required.
VALID_LANGUAGES = {"id", "en", "auto"}
VALID_VERBOSITIES = {"ringkas", "seimbang", "hangat"}


def _validate(data: dict) -> None:
    # PR-2 review I1: YAML valid-secara-sintaks tapi bukan mapping (list/scalar)
    # atau item bukan dict harus ValueError — bukan AttributeError yang lolos
    # jadi HTTP 500 di PUT/preview.
    if not isinstance(data, dict):
        raise ValueError(f"knowledge.yaml: root must be a mapping, got {type(data).__name__}")
    missing = REQUIRED_TOP_KEYS - set(data.keys())
    if missing:
        raise ValueError(f"knowledge.yaml: missing top-level keys: {sorted(missing)}")
    identity = data.get("identity")
    if not isinstance(identity, dict):
        raise ValueError(f"knowledge.yaml: identity must be a mapping, got {type(identity).__name__}")
    id_missing = REQUIRED_IDENTITY_KEYS - set(identity.keys())
    if id_missing:
        raise ValueError(f"knowledge.yaml: identity missing keys: {sorted(id_missing)}")
    # NAT-02/NAT-06: optional identity.language — if present, must be id/en/auto
    lang = identity.get("language")
    if lang is not None and lang not in VALID_LANGUAGES:
        raise ValueError(f"knowledge.yaml: identity.language must be one of {sorted(VALID_LANGUAGES)}, got {lang!r}")
    verbosity = identity.get("verbosity")
    if verbosity is not None and verbosity not in VALID_VERBOSITIES:
        raise ValueError(f"knowledge.yaml: identity.verbosity must be one of {sorted(VALID_VERBOSITIES)}, got {verbosity!r}")
    # agent_name optional — if present, must be non-empty string
    an = identity.get("agent_name")
    if an is not None and not isinstance(an, str):
        raise ValueError(f"knowledge.yaml: identity.agent_name must be string, got {type(an).__name__}")
    # NAT-06: optional exemplars — per-tenant dialog examples (id/en strings)
    exemplars = data.get("exemplars")
    if exemplars is not None:
        if not isinstance(exemplars, dict):
            raise ValueError(f"knowledge.yaml: exemplars must be mapping, got {type(exemplars).__name__}")
        for k in ("id", "en"):
            if k in exemplars and not isinstance(exemplars[k], str):
                raise ValueError(f"knowledge.yaml: exemplars.{k} must be string")
    for i, offering in enumerate(data.get("offerings") or []):
        if not isinstance(offering, dict):
            raise ValueError(f"knowledge.yaml: offerings[{i}] must be a mapping")
        m = REQUIRED_OFFERING_KEYS - set(offering.keys())
        if m:
            raise ValueError(f"knowledge.yaml: offerings[{i}] missing keys: {sorted(m)}")
    policies = data.get("policies")
    if not isinstance(policies, dict):
        raise ValueError(f"knowledge.yaml: policies must be a mapping, got {type(policies).__name__}")
    pol_missing = REQUIRED_POLICY_KEYS - set(policies.keys())
    if pol_missing:
        raise ValueError(f"knowledge.yaml: policies missing keys: {sorted(pol_missing)}")
    for i, item in enumerate(data.get("faq") or []):
        if not isinstance(item, dict):
            raise ValueError(f"knowledge.yaml: faq[{i}] must be a mapping")
        m = REQUIRED_FAQ_KEYS - set(item.keys())
        if m:
            raise ValueError(f"knowledge.yaml: faq[{i}] missing keys: {sorted(m)}")
    legal = data.get("legal")
    if legal is not None:
        if not isinstance(legal, dict):
            raise ValueError(f"knowledge.yaml: legal must be a mapping, got {type(legal).__name__}")
        for sub in LEGAL_SUBKEYS:
            if sub in legal:
                items = legal[sub]
                if not isinstance(items, list) or not all(isinstance(x, str) and x.strip() for x in items):
                    raise ValueError(f"knowledge.yaml: legal.{sub} must be a list of non-empty strings")
    payment = data.get("payment")
    if payment is not None:
        if not isinstance(payment, dict):
            raise ValueError(f"knowledge.yaml: payment must be a mapping, got {type(payment).__name__}")
        for k, v in payment.items():
            if not isinstance(v, str):
                raise ValueError(f"knowledge.yaml: payment.{k} must be a string, got {type(v).__name__}")


def empty_kb() -> dict:
    """Valid, empty knowledge block for installs that have no demo KB yet.

    A self-hosted deploy starts without `data/knowledge.yaml`; rendering an
    empty block keeps the prompt free of error markers instead of leaking
    ``(section gagal dirender)`` to the agent.
    """
    return {"identity": {}, "offerings": [], "policies": {}, "faq": []}


_EMPTY_KB_WARNED = False


def load_yaml(path: Path | str | None = None) -> dict:
    """Load + validate knowledge YAML. Raises ValueError on schema violation.

    `path=None` → default_path() dibaca saat call (bukan saat def), jadi test
    bisa monkeypatch DEFAULT_PATH dan dua build_system_prompt() berurutan
    melihat isi file yang berbeda tanpa re-import.

    UI-A10: bila `path` None dan `draft_scope` aktif di konteks ini, data
    draft dipakai langsung (sudah tervalidasi) — tanpa menyentuh disk/global.

    Missing file: an *explicit* path (argument, `DEMO_KNOWLEDGE_PATH`, or a
    swapped `DEFAULT_PATH`) still raises FileNotFoundError, because the
    operator asked for that file. The bare default path missing is the normal
    self-hosted start — it degrades to `empty_kb()`.
    """
    if path is None:
        draft = _draft_data.get()
        if draft is not None:
            return draft
    import src.prompts.knowledge as _facade  # late-bound: tests patch these names here

    explicit = path is not None or _facade.DEFAULT_PATH != Path("data/knowledge.yaml")
    env_path = os.environ.get("DEMO_KNOWLEDGE_PATH")
    p = Path(path) if path is not None else default_path()
    if not p.exists():
        if explicit or env_path:
            raise FileNotFoundError(
                f"knowledge file not found: {p} "
                "(set DEMO_KNOWLEDGE_PATH ke file YAML KB yang valid)"
            )
        if not _facade._EMPTY_KB_WARNED:
            import sys as _sys

            print(
                f"[prompts] knowledge file not found: {p} — rendering an empty "
                "knowledge block (set DEMO_KNOWLEDGE_PATH to use a KB)",
                file=_sys.stderr,
            )
            _facade._EMPTY_KB_WARNED = True
        return empty_kb()
    with p.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    _validate(data)
    return data


def identity(data: dict | None = None) -> dict:
    """identity block dari KB; {} kalau tidak ada (pemanggil pakai fallback)."""
    return (data if data is not None else load_yaml()).get("identity") or {}
