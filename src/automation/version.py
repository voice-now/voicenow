"""Otomasi: bentuk versi, pemeriksaan tetap, dan deskripsi langkah (D-19, K20, K21).

Port `js/wf.js` prototipe yang disetujui. Pemeriksaan di sini adalah **sumber
kebenaran**: UI hanya menampilkan hasilnya, dan Aktifkan ditolak di server bila
ada error. Pemeriksaan deterministik, bukan tebakan model — termasuk menolak
isian `[...]` yang belum diganti (K20).
"""
from __future__ import annotations

import re
import uuid
from typing import Any, Iterable

from src.flow.schema import CATALOG, validate_automation

WF_TEMPLATES: list[dict[str, Any]] = CATALOG["wfTemplates"]
TRIGGERS: dict[str, Any] = CATALOG["triggers"]
STEP_TYPES: dict[str, Any] = CATALOG["stepTypes"]
STEP_DEFAULTS: dict[str, Any] = CATALOG["stepDefaults"]
LANES: dict[str, list[str]] = CATALOG["lanes"]
VARS: dict[str, str] = CATALOG["vars"]
ANSWER_TYPES = CATALOG["answerTypes"]
OPS = CATALOG["ops"]
UPDATE_STATUS = CATALOG["updateStatuses"]
CALL_OUTCOMES = CATALOG["callOutcomes"]
WF_CATS = CATALOG["wfCats"]
LANE_KEYS = ("yes", "no")

PLACEHOLDER = re.compile(r"\[[^\]]+\]")
VAR_RE = re.compile(r"\{([a-z_]+)\}")

AUDIENCE_LABEL = {
    "customer": "Ke pelanggan",
    "team": "Ke tim Anda",
    "system": "Ke sistem lain",
}


class AutomationError(ValueError):
    """Versi otomasi tidak sah untuk disimpan atau diaktifkan."""

    def __init__(self, errors: list[str], issues: dict[str, list[str]] | None = None):
        super().__init__("; ".join(errors))
        self.errors = errors
        self.issues_map = issues or {}


# ------------------------------------------------------------------ bentuk --


def new_id(prefix: str = "s") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def with_ids(steps: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for step in steps:
        item = {**step, "id": step.get("id") or new_id()}
        for lane in LANE_KEYS:
            if isinstance(item.get(lane), list):
                item[lane] = with_ids(item[lane])
        out.append(item)
    return out


def template_entry(template_id: str) -> dict[str, Any] | None:
    for tpl in WF_TEMPLATES:
        if tpl["id"] == template_id:
            return tpl
    return None


def from_template(template_id: str) -> dict[str, Any]:
    tpl = template_entry(template_id)
    if tpl is None:
        return blank()
    return {
        "name": tpl["name"],
        "trigger": dict(tpl["trigger"]),
        "steps": with_ids([_strip(t) for t in tpl["steps"]]),
    }


def blank() -> dict[str, Any]:
    return {"name": "Otomasi baru", "trigger": {"type": "request_new"}, "steps": []}


def _strip(step: dict[str, Any]) -> dict[str, Any]:
    """Buang kunci id supaya template selalu menghasilkan id baru."""
    out = {k: v for k, v in step.items() if k != "id"}
    for lane in LANE_KEYS:
        if isinstance(out.get(lane), list):
            out[lane] = [_strip(s) for s in out[lane]]
    return out


def new_step(step_type: str) -> dict[str, Any]:
    if step_type not in STEP_TYPES:
        raise AutomationError([f"jenis langkah tidak dikenal: {step_type}"])
    return {"id": new_id(), "type": step_type, **_deep_default(STEP_DEFAULTS[step_type])}


def _deep_default(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _deep_default(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_deep_default(v) for v in value]
    return value


def walk(steps: Iterable[dict[str, Any]]) -> Iterable[dict[str, Any]]:
    for step in steps or []:
        yield step
        for lane in LANE_KEYS:
            if isinstance(step.get(lane), list):
                yield from walk(step[lane])


def count(steps: Iterable[dict[str, Any]]) -> int:
    return sum(1 for _ in walk(steps))


def audience_of(steps: Iterable[dict[str, Any]]) -> str:
    """Ke mana otomasi ini mengirim: pelanggan > sistem lain > tim."""
    audience = "team"
    for step in walk(steps):
        if step.get("type") in ("message", "ask"):
            audience = "customer"
        elif step.get("type") == "webhook" and audience == "team":
            audience = "system"
    return audience


def normalize_version(raw: dict[str, Any] | None) -> dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    trigger = src.get("trigger") if isinstance(src.get("trigger"), dict) else {"type": "request_new"}
    steps = [s for s in (src.get("steps") or []) if isinstance(s, dict)]
    out: dict[str, Any] = {
        "name": str(src.get("name") or "").strip(),
        "trigger": {k: v for k, v in trigger.items() if k in ("type", "outcome", "need")},
        "steps": _normalize_steps(steps),
    }
    return out


def _normalize_steps(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for step in steps:
        item = dict(step)
        item["id"] = str(item.get("id") or new_id())
        for lane in LANE_KEYS:
            if isinstance(item.get(lane), list):
                item[lane] = _normalize_steps([s for s in item[lane] if isinstance(s, dict)])
        out.append(item)
    return out


def vars_for(version: dict[str, Any]) -> list[str]:
    base = ["bisnis", "jam_buka"]
    base += list(TRIGGERS.get(version["trigger"].get("type"), {}).get("vars") or [])
    if any(step.get("type") == "ask" for step in walk(version["steps"])):
        base.append("jawaban")
    return base


def lane_labels(step: dict[str, Any]) -> list[str] | None:
    return LANES.get(str(step.get("type") or ""))


# --------------------------------------------------------------- pemeriksaan --


def _text_issues(text: Any, variables: list[str], out: list[str]) -> None:
    value = str(text or "")
    if not value.strip():
        out.append("Isi pesannya.")
        return
    for placeholder in PLACEHOLDER.findall(value):
        out.append(f"Ganti isian {placeholder}.")
    for match in VAR_RE.finditer(value):
        if match.group(1) not in variables:
            out.append(f"Variabel {{{match.group(1)}}} tidak tersedia untuk pemicu ini.")


def issues(
    version: dict[str, Any],
    *,
    tenant: dict[str, Any] | None = None,
    automations: list[dict[str, Any]] | None = None,
    self_id: str = "",
) -> dict[str, list[str]]:
    """Masalah per simpul: {id: [pesan]}. Simpul pemicu memakai id `trigger`."""
    tenant = tenant if isinstance(tenant, dict) else {}
    automations = automations or []
    found: dict[str, list[str]] = {}

    def add(node_id: str, messages: list[str]) -> None:
        if messages:
            found[node_id] = messages

    trigger_issues: list[str] = []
    if not str(version.get("name") or "").strip():
        trigger_issues.append("Beri nama otomasi.")
    trigger = TRIGGERS.get(str(version.get("trigger", {}).get("type") or ""))
    if not trigger:
        trigger_issues.append("Pilih pemicu.")
    if not version.get("steps"):
        trigger_issues.append("Tambahkan minimal satu langkah.")
    add("trigger", trigger_issues)

    variables = vars_for(version)
    admin_ready = bool(tenant.get("admin_channel_ready"))
    hours_ready = bool(tenant.get("hours_ready"))
    ids: set[str] = set()

    for step in walk(version.get("steps") or []):
        step_id = str(step.get("id") or "")
        messages: list[str] = []
        kind = str(step.get("type") or "")
        if step_id in ids:
            messages.append('Langkah harus memiliki identitas yang berbeda.')
        ids.add(step_id)
        if kind in ('message','ask') and '{tautan}' in str(step.get('text') or ''):
            messages.append('Tautan permintaan membuka dashboard staf. Isi tautan publik milik bisnis untuk pelanggan.')
        if kind == "message":
            _text_issues(step.get("text"), variables, messages)
        elif kind == "notify":
            _text_issues(step.get("text"), variables, messages)
            if not admin_ready:
                messages.append(
                    "Saluran tim belum siap: isi nomor admin lewat email pada rilis pertama (D-B)."
                )
        elif kind == "ask":
            _text_issues(step.get("text"), variables, messages)
            if step.get("answer") == "choice":
                options = [o for o in (step.get("options") or []) if str(o).strip()]
                if len(options) < 2:
                    messages.append("Pilihan jawaban butuh minimal dua opsi.")
            try:
                if not float(step.get("timeout") or 0) > 0:
                    messages.append("Isi batas waktu menunggu jawaban.")
            except (TypeError, ValueError):
                messages.append("Isi batas waktu menunggu jawaban.")
        elif kind == "wait":
            try:
                if not float(step.get("amount") or 0) > 0:
                    messages.append("Isi lama menunggu.")
            except (TypeError, ValueError):
                messages.append("Isi lama menunggu.")
            if step.get("mode") == "before" and not trigger.get("request"):
                messages.append('"Sebelum tanggal permintaan" hanya untuk pemicu permintaan.')
        elif kind == "branch":
            if step.get("var") not in variables:
                messages.append("Pilih data yang dibandingkan.")
            if not str(step.get("value") or "").strip():
                messages.append("Isi nilai pembanding.")
        elif kind == "hours":
            if not hours_ready:
                messages.append("Jam layanan belum diisi (Agen, Pengetahuan).")
        elif kind == "update":
            messages.append('Keputusan permintaan saat ini perlu ditinjau staf di Permintaan.')
            if not trigger.get("request") and version.get("trigger", {}).get("type") != "agent":
                messages.append("Pemicu ini tidak membawa permintaan untuk diubah.")
        elif kind == "webhook":
            from src.automation.webhook import url_is_allowed

            ok, reason = url_is_allowed(str(step.get("url") or ""))
            if not ok:
                messages.append(reason)
            if tenant.get('webhook_ready') is False:
                messages.append('Simpan kunci penandatanganan di Integrasi sebelum mengaktifkan webhook.')
        elif kind == "run":
            messages.append('Pemanggilan otomasi lain tersedia dalam simulasi.')
            target_id = str(step.get("target") or "")
            target = next((a for a in automations if a.get("id") == target_id), None)
            if not target or (self_id and target_id == self_id):
                messages.append("Pilih otomasi tujuan.")
        add(step_id, messages)

    return found


def errors_of(issues_map: dict[str, list[str]]) -> int:
    return sum(len(v) for v in issues_map.values())


def live_steps_supported(version: dict) -> bool:
    """Old published drafts are checked too, before a partially supported flow can send."""
    top = version.get('steps') or []
    seen = set()
    for step in walk(top):
        step_id = step.get('id')
        if not step_id or step_id in seen or step.get('type') in ('run', 'update'):
            return False
        seen.add(step_id)
    return True


def assert_activatable(
    version: dict[str, Any],
    *,
    tenant: dict[str, Any] | None = None,
    automations: list[dict[str, Any]] | None = None,
    self_id: str = "",
) -> None:
    """Tolak aktivasi di server bila ada masalah (K20)."""
    schema_errors = validate_automation(normalize_version(version))
    found = issues(version, tenant=tenant, automations=automations, self_id=self_id)
    flat = [msg for msgs in found.values() for msg in msgs]
    if schema_errors or flat:
        raise AutomationError(schema_errors + flat, found)


def require_draft_first(audience: str, status: str, activated_at: str | None) -> bool:
    """K21: otomasi ke pelanggan selalu mulai sebagai draf.

    Return True bila status yang diminta boleh langsung dipakai saat pembuatan.
    """
    if status != "active":
        return True
    if audience != "customer":
        return True
    return bool(activated_at)


# --------------------------------------------------------------- deskripsi --


def trigger_sub(trigger: dict[str, Any], needs: list[dict[str, Any]] | None = None) -> str:
    kind = str(trigger.get("type") or "")
    if kind == "call_ended":
        outcome = str(trigger.get("outcome") or "all")
        return next(
            (o["label"] for o in CALL_OUTCOMES if o["id"] == outcome), CALL_OUTCOMES[0]["label"]
        )
    if kind == "request_new" and trigger.get("need"):
        need = next((n for n in (needs or []) if n.get("id") == trigger["need"]), None)
        return f"Hanya {need['name'].lower()}" if need else "Semua permintaan"
    return str(TRIGGERS.get(kind, {}).get("desc") or "")


def _clip(text: str, limit: int = 64) -> str:
    value = " ".join(str(text or "").split())
    return value if len(value) <= limit else value[: limit - 1] + "…"


def describe(step: dict[str, Any], *, tenant: dict[str, Any] | None = None,
             automations: list[dict[str, Any]] | None = None) -> str:
    kind = str(step.get("type") or "")
    if kind in ("message", "notify"):
        text = step.get("text")
        return f'"{_clip(text)}"' if text else "Pesan belum diisi"
    if kind == "ask":
        answer = next((a["label"] for a in ANSWER_TYPES if a["id"] == step.get("answer")), "")
        return (
            f'"{_clip(step.get("text"), 52)}" Jawaban: {answer.lower()}'
            if step.get("text") else "Pertanyaan belum diisi"
        )
    if kind == "wait":
        if step.get("mode") == "before":
            return f'Sampai {step.get("amount")} hari sebelum tanggal permintaan, pukul {step.get("at")}'
        return f'{step.get("amount")} {step.get("unit")}'
    if kind == "branch":
        op = next((o["label"] for o in OPS if o["id"] == step.get("op")), OPS[0]["label"])
        var = VARS.get(str(step.get("var")), str(step.get("var"))).lower()
        return f"Bila {var} {op} {step.get('value') or '…'}"
    if kind == "hours":
        return "Jam buka dipakai" if (tenant or {}).get("hours_ready") else "Jam layanan belum diisi"
    if kind == "update":
        label = next(
            (u["label"] for u in UPDATE_STATUS if u["id"] == step.get("status")), ""
        )
        return f"Jadikan {label.lower()}"
    if kind == "webhook":
        return _clip(step.get("url"), 48) if step.get("url") else "Alamat belum diisi"
    if kind == "run":
        target = next(
            (a for a in (automations or []) if a.get("id") == step.get("target")), None
        )
        return str(target.get("name") or "Otomasi tujuan belum dipilih") if target else "Otomasi tujuan belum dipilih"
    return ""


def how_it_works(version: dict[str, Any], *,
                 tenant: dict[str, Any] | None = None,
                 automations: list[dict[str, Any]] | None = None) -> list[str]:
    def dot(text: str) -> str:
        return text if re.search(r"[.!?…\"]$", text) else text + "."

    trigger = TRIGGERS.get(str(version["trigger"].get("type") or ""), {})
    out = [dot(f"Pemicu {str(trigger.get('label', '')).lower()}. "
               f"{trigger_sub(version['trigger'])}")]

    def visit(steps: list[dict[str, Any]], path: list[str]) -> None:
        for step in steps:
            where = f"Jalur {', lalu '.join(path)}: " if path else ""
            label = str(STEP_TYPES.get(str(step.get("type")), {}).get("label") or step.get("type"))
            out.append(dot(f"{where}{label}. {describe(step, tenant=tenant, automations=automations)}"))
            lanes = lane_labels(step)
            if lanes:
                if step.get("yes"):
                    visit(step["yes"], path + [lanes[0]])
                if step.get("no"):
                    visit(step["no"], path + [lanes[1]])

    visit(version.get("steps") or [], [])
    return out


def requirements(version: dict[str, Any], tenant: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    tenant = tenant if isinstance(tenant, dict) else {}
    out: list[dict[str, Any]] = []
    need_admin = need_hours = need_web = False
    holes: list[str] = []
    for step in walk(version.get("steps") or []):
        kind = step.get("type")
        if kind == "notify":
            need_admin = True
        elif kind == "hours":
            need_hours = True
        elif kind == "webhook":
            need_web = True
        for placeholder in PLACEHOLDER.findall(str(step.get("text") or "")):
            if placeholder not in holes:
                holes.append(placeholder)
    if need_admin:
        out.append({"ok": bool(tenant.get("admin_channel_ready")),
                    "text": "Saluran untuk mengabari tim (email pada rilis pertama)"})
    if need_hours:
        out.append({"ok": bool(tenant.get("hours_ready")), "text": "Jam layanan"})
    for placeholder in holes:
        out.append({"ok": False, "text": f"Isian {placeholder} di teks pesan"})
    if need_web:
        out.append({"ok": False, "text": "Alamat web (webhook) sistem Anda"})
    return out


def fill(text: str, variables: dict[str, Any]) -> str:
    return VAR_RE.sub(
        lambda m: str(variables[m.group(1)]) if variables.get(m.group(1)) is not None else m.group(0),
        str(text or ""),
    )


def compare(a: Any, op: str, b: Any) -> bool:
    x = str("" if a is None else a).strip().lower()
    y = str("" if b is None else b).strip().lower()
    if op == "neq":
        return x != y
    if op in ("lte", "gte"):
        try:
            nx, ny = float(x), float(y)
        except (TypeError, ValueError):
            return False
        return nx <= ny if op == "lte" else nx >= ny
    if op == "has":
        return y in x
    return x == y
