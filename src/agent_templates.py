"""Katalog 10 template vertikal Indonesia untuk Agent Studio OSS.

Sumber data tunggal: ``shared/agent-templates-id.json``. Modul ini memuat
katalog, memvalidasi bentuknya terhadap kontrak ``AgentTemplate``, menyimpan
hasil validasi di cache proses, lalu menyediakan pencarian dan filter untuk
galeri template. Tidak ada impor vendor maupun pemuatan modul dinamis di sini.

Catatan kompatibilitas: kontrak ``AgentTemplate`` men-slug-kan ``template_id``
menjadi huruf kecil dengan garis bawah, sedangkan katalog resmi memakai id
bertanda hubung (``klinik-kesehatan``). Loader memulihkan id persis dari JSON
setelah validasi kontrak, sehingga URL dan route tetap memakai id resmi tanpa
mengubah kontrak bersama.
"""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any, Final, Mapping

from src.contracts.d24 import (
    MANAGED_TOOL_KINDS,
    AgentTemplate,
    GuardrailsConfig,
)

TEMPLATES_PATH: Final = Path(__file__).resolve().parents[1] / "shared/agent-templates-id.json"
"""Path absolut katalog template vertikal Indonesia (sumber utama)."""

REQUIRED_TEMPLATE_IDS: Final = (
    "klinik-kesehatan",
    "hotel-villa",
    "salon-barbershop",
    "restoran-cafe",
    "customer-support",
    "sales-lead",
    "properti-kpr",
    "bengkel-otomotif",
    "pendidikan-kursus",
    "travel-tour",
)
"""Sepuluh vertikal kurasi yang wajib ada di katalog."""

MIN_TEMPLATES: Final = 8
MAX_TEMPLATES: Final = 12

DATA_FIELD_TYPES: Final = ("string", "number", "boolean", "enum")
"""Jenis field data pelanggan yang didukung kontrak."""

_TEMPLATE_ID_RE: Final = re.compile(r"^[a-z0-9][a-z0-9-]{1,39}$")
_MESSAGE_PREFIX = "Katalog template tidak valid"

_CACHE: tuple[AgentTemplate, ...] | None = None
_CACHE_LOCK = threading.Lock()


class TemplateCatalogError(ValueError):
    """Katalog template tidak bisa dipakai; pesannya aman ditampilkan."""


def _fail(message: str) -> TemplateCatalogError:
    return TemplateCatalogError(f"{_MESSAGE_PREFIX}: {message}")


def _normalize_id(value: Any) -> str:
    """Normalisasi id untuk pencocokan: huruf kecil, ``_`` setara ``-``."""
    text = str(value or "").strip().lower()
    return re.sub(r"[\s_]+", "-", text).strip("-")


def _restore_template_id(template: AgentTemplate, raw_id: str) -> AgentTemplate:
    """Kembalikan ``template_id`` persis seperti id katalog bertanda hubung.

    ``AgentTemplate.from_dict`` men-slug-kan id menjadi garis bawah. Kontrak
    katalog memakai id bertanda hubung, jadi id dipulihkan pada objek beku
    setelah validasi kontrak tanpa menyentuh kontrak bersama.
    """
    if template.template_id == raw_id:
        return template
    object.__setattr__(template, "template_id", raw_id)
    return template


def _clear_recommended_plan(template: AgentTemplate) -> AgentTemplate:
    """Katalog OSS tidak membawa rekomendasi tingkat paket berbayar."""
    if template.recommended_plan != "":
        object.__setattr__(template, "recommended_plan", "")
    return template


def _validate_template_shape(template: AgentTemplate) -> None:
    """Validasi tambahan yang belum ditegakkan dataclass ``AgentTemplate``."""
    label = f"template '{template.template_id}'"
    if not template.industries:
        raise _fail(f"{label} wajib punya minimal satu industri")
    if len(template.data_fields) < 3 or len(template.data_fields) > 6:
        raise _fail(f"{label} butuh 3–6 field data pelanggan")
    for field in template.data_fields:
        key = str(field.key or "").strip()
        if not key:
            raise _fail(f"{label} punya field data tanpa nama")
        if field.type not in DATA_FIELD_TYPES:
            raise _fail(f"{label} field '{key}' memakai jenis data tidak dikenal")
        if field.type == "enum" and not field.values:
            raise _fail(f"{label} field '{key}' bertipe pilihan wajib punya nilai")
    if not 1 <= len(template.evaluation) <= 4:
        raise _fail(f"{label} butuh 1–4 checklist kualitas")
    if len(template.procedures) > 2:
        raise _fail(f"{label} maksimal 2 SOP")
    if not 1 <= len(template.guardrails_custom) <= 4:
        raise _fail(f"{label} butuh 1–4 aturan larangan khusus")
    try:
        GuardrailsConfig(custom=template.guardrails_custom)
    except ValueError as exc:
        raise _fail(f"{label} aturan larangan khusus tidak valid: {exc}") from None
    if not 3 <= len(template.knowledge_suggestions) <= 6:
        raise _fail(f"{label} butuh 3–6 saran pengetahuan")

    seen_labels: set[str] = set()
    for step in template.steps:
        key = step.label.strip().casefold()
        if key in seen_labels:
            raise _fail(f"{label} punya nama langkah ganda: '{step.label}'")
        seen_labels.add(key)
        if step.kind == "tool" and (step.tool_kind or "") not in MANAGED_TOOL_KINDS:
            raise _fail(f"{label} langkah '{step.label}' memakai aksi tidak dikenal")

    try:
        template.to_workflow()
    except ValueError as exc:
        raise _fail(f"{label} alurnya tidak bisa dipakai: {exc}") from None


def _validate_catalog(templates: tuple[AgentTemplate, ...]) -> None:
    if not MIN_TEMPLATES <= len(templates) <= MAX_TEMPLATES:
        raise _fail(
            f"butuh {MIN_TEMPLATES}–{MAX_TEMPLATES} template, ditemukan {len(templates)}"
        )
    seen: set[str] = set()
    for template in templates:
        if template.template_id in seen:
            raise _fail(f"id template ganda: '{template.template_id}'")
        seen.add(template.template_id)
    missing = [template_id for template_id in REQUIRED_TEMPLATE_IDS if template_id not in seen]
    if missing:
        raise _fail("vertikal wajib belum ada: " + ", ".join(missing))
    for template in templates:
        _validate_template_shape(template)


def load_templates(path: Path | str | None = None) -> tuple[AgentTemplate, ...]:
    """Muat dan validasi katalog dari ``path`` (default :data:`TEMPLATES_PATH`).

    Raises:
        TemplateCatalogError: file tidak ada, bukan JSON, atau melanggar kontrak.
            Semua pesan berbahasa Indonesia dan aman ditampilkan.
    """
    target = Path(path) if path is not None else TEMPLATES_PATH
    try:
        raw_text = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise _fail(f"file katalog tidak ditemukan di {target}") from None
    except OSError:
        raise _fail(f"file katalog tidak bisa dibaca di {target}") from None
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError:
        raise _fail(f"file katalog bukan JSON yang valid: {target}") from None
    if not isinstance(data, Mapping):
        raise _fail("isi katalog harus berupa objek JSON")

    templates_raw = data.get("templates")
    if not isinstance(templates_raw, list):
        raise _fail("katalog wajib memuat daftar 'templates'")
    version = data.get("version", 1)
    if not isinstance(version, int) or version < 1:
        raise _fail("versi katalog tidak dikenal")

    templates: list[AgentTemplate] = []
    for index, row in enumerate(templates_raw):
        if not isinstance(row, Mapping):
            raise _fail(f"template ke-{index + 1} bukan objek JSON")
        raw_id = str(row.get("template_id") or "").strip()
        if not _TEMPLATE_ID_RE.match(raw_id):
            raise _fail(
                f"template ke-{index + 1} memakai id tidak dikenal: '{raw_id}' "
                "(huruf kecil, angka, tanda hubung; 2–40 karakter)"
            )
        try:
            template = AgentTemplate.from_dict(dict(row))
        except (ValueError, TypeError, AttributeError, KeyError) as exc:
            raise _fail(f"template '{raw_id}' tidak valid: {exc}") from None
        template = _clear_recommended_plan(_restore_template_id(template, raw_id))
        templates.append(template)

    catalog = tuple(templates)
    _validate_catalog(catalog)
    return catalog


def template_catalog() -> tuple[AgentTemplate, ...]:
    """Katalog tervalidasi (cache proses; file dibaca sekali)."""
    global _CACHE
    cached = _CACHE
    if cached is not None:
        return cached
    with _CACHE_LOCK:
        if _CACHE is None:
            _CACHE = load_templates()
        return _CACHE


def clear_template_cache() -> None:
    """Kosongkan cache katalog (dipakai test/administrasi)."""
    global _CACHE
    with _CACHE_LOCK:
        _CACHE = None


def find_template(template_id: str) -> AgentTemplate | None:
    """Cari template berdasarkan id resmi (``_`` dan ``-`` dianggap sama)."""
    key = _normalize_id(template_id)
    if not key:
        return None
    for template in template_catalog():
        if _normalize_id(template.template_id) == key:
            return template
    return None


def template_summaries() -> list[dict[str, Any]]:
    """Ringkasan ringan untuk galeri template (tanpa isi langkah)."""
    rows: list[dict[str, Any]] = []
    for template in template_catalog():
        summary = template.to_summary()
        summary["recommended_plan"] = ""
        rows.append(summary)
    return rows


def filter_templates(q: str = "", vertical: str = "") -> list[AgentTemplate]:
    """Filter galeri: ``q`` bebas teks, ``vertical`` cocok ke industri/vertikal."""
    needle = str(q or "").strip().casefold()
    vertical_key = str(vertical or "").strip().casefold()
    rows: list[AgentTemplate] = []
    for template in template_catalog():
        if vertical_key:
            candidates = (template.vertical, template.template_id, *template.industries)
            if not any(
                vertical_key in str(candidate).casefold()
                or str(candidate).casefold() in vertical_key
                for candidate in candidates
            ):
                continue
        if needle:
            haystack = " ".join(
                [
                    template.template_id,
                    template.name,
                    template.tagline,
                    template.vertical,
                    template.business_focus,
                    *template.industries,
                    *template.knowledge_suggestions,
                ]
            ).casefold()
            if needle not in haystack:
                continue
        rows.append(template)
    return rows


__all__ = [
    "DATA_FIELD_TYPES",
    "MAX_TEMPLATES",
    "MIN_TEMPLATES",
    "REQUIRED_TEMPLATE_IDS",
    "TEMPLATES_PATH",
    "TemplateCatalogError",
    "clear_template_cache",
    "filter_templates",
    "find_template",
    "load_templates",
    "template_catalog",
    "template_summaries",
]
