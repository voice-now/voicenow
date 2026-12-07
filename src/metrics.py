"""T-08 — Turn metrics (JSONL) + kebijakan persistensi panggilan (DATA-PRIV).

Rekaman WAV per panggilan (BlackHole InputStream) dihapus DATA-PRIV: baseline
publik tidak merekam audio; debug eksplisit hanya lewat `debug_call_capture_enabled`.

Six timestamps per turn (verbatim from docs/04 §9):
  t_user_stop  — VAD deteksi user berhenti
  t_stt_final  — transkrip diterima
  t_llm_first  — token pertama SETELAH </think>
  t_tts_first  — byte audio pertama
  t_audio_out  — frame pertama masuk BlackHole 2ch
  t_e2e        — t_audio_out - t_user_stop  ← angka paling penting

🛑 Pemanggilnya belum memenuhi kontrak ini (terverifikasi 2026-09-01).
`src/pipeline/turn.py:377-400` mengisi `t_tts_first` dari field yang di-reset
tiap `_speak()`, jadi nilainya klausa TERAKHIR; lalu clamp
`if t_aud < t_tts` menimpa `_t_audio_first_monotonic` yang benar. Pada giliran
multi-klausa `t_e2e` menggelembung 3,1×. Kelas ini menerima apa yang diberikan
pemanggil — perbaikan ada di turn.py, bukan di sini. Lihat docs/07 §10.4.

Catatan kedua: `t_user_stop` adalah saat pipeline MEMUTUSKAN giliran selesai,
bukan saat penelepon berhenti bicara. Selisihnya (hangover VAD) 837-1043 ms —
48% latency yang benar-benar dirasakan, dan tidak pernah masuk `t_e2e`.
"""

import json
import math
import hashlib
import os
import time
from pathlib import Path
from statistics import median
from typing import Any

# ponytail: dictated by docs/04 §9 — downstream code keys on these exact names.
FIELD_NAMES = ("t_user_stop", "t_stt_final", "t_llm_first", "t_tts_first", "t_audio_out", "t_e2e")

RECORDINGS_DIR = Path("recordings")

# ---------- DATA-PRIV: kebijakan persistensi panggilan ----------------------
# Baseline publik (privacy v1.1 Pasal 2.3/9, terms v1.3): Voice Now TIDAK
# merekam audio panggilan dan TIDAK menyimpan transkrip. Matriks kebijakan:
# runs/DATA-PRIV/policy-matrix.csv (P-01, P-02, P-04, P-08).

# Telemetri giliran yang boleh dipersist: metrik/flag/id — tanpa teks percakapan.
TURN_METRIC_FIELDS = frozenset(FIELD_NAMES) | {
    "turn_id", "call_id", "gen", "t_wall", "t_user_speech_end", "t_user_speech_end_source",
    "t_agent_audio_first", "latency_audio_first_ms", "latency_second_resp_ms",
    "tools", "ticket", "in_text", "out_text", "out_audio",  # in/out_* = jumlah token
    "flag_cjk", "flag_promise_no_action", "flag_greeting_repeat", "flag_bot_phrase",
    "bot_phrases",  # cocokan leksikon frasa-bot tetap, bukan ucapan penelepon
    "merged_from_gen", "merged_cancelled", "user_lang",
    "prompt_prov",  # B3: kode/enum provenance prompt (tanpa konten)
}
# `error` tool dibuang: pesan validasi bisa mengulang argumen (data penelepon).
_TOOL_METRIC_FIELDS = frozenset({"name", "ms", "ok", "ticket_id"})
# String event yang aman dicetak ke log (kode/enum pendek, bukan isi).
_LOG_STR_KEYS = frozenset({"type", "kind", "source", "target", "tool", "name", "code", "turn_id", "status", "call_id"})


def debug_call_capture_enabled() -> bool:
    """Recording/transcript logging is allowed only in explicit non-prod hosts.

    ``VN_DEBUG_CALL_CAPTURE=1`` is never enough on its own: the flag is refused
    when ``VN_ENV`` names a production deployment, so a shared environment file
    cannot silently enable capture everywhere.
    """
    if os.environ.get("VN_DEBUG_CALL_CAPTURE") != "1":
        return False
    return os.environ.get("VN_ENV", "").strip().lower() not in ("prod", "production")


def turn_metrics_only(row: dict) -> dict:
    """Allowlist field telemetri giliran — teks percakapan tidak pernah lolos."""
    out = {k: v for k, v in row.items() if k in TURN_METRIC_FIELDS}
    if isinstance(out.get("tools"), list):
        out["tools"] = [
            {k: v for k, v in t.items() if k in _TOOL_METRIC_FIELDS}
            for t in out["tools"] if isinstance(t, dict)
        ]
    return out


def persistable_turn(row: dict) -> dict:
    """Baris yang boleh ditulis ke disk pada mode saat ini."""
    return dict(row) if debug_call_capture_enabled() else turn_metrics_only(row)


def log_safe_event(event: dict) -> dict:
    """Ringkasan event untuk stdout/journal: angka/bool + kode pendek saja;
    teks, argumen tool, dan hasil tool diganti penanda panjang/tipe."""
    if debug_call_capture_enabled():
        return event
    out: dict = {}
    for k, v in event.items():
        if v is None or isinstance(v, (bool, int, float)):
            out[k] = v
        elif isinstance(v, str):
            out[k] = v if k in _LOG_STR_KEYS and len(v) <= 64 else f"<{len(v)} chars>"
        else:
            out[k] = f"<{type(v).__name__}>"
    return out


def mask_party(value: Any) -> str:
    """Nama/nomor penelepon atau kontak untuk log: cukup untuk korelasi, bukan identitas."""
    s = str(value or "")
    return "*" * len(s) if len(s) <= 4 else f"{s[:2]}***{s[-2:]}"


def metric_file_stem(call_id: str) -> str:
    """Keep correlation in rows; hash transport IDs with # into safe filenames."""
    import re
    if not re.fullmatch(r"[A-Za-z0-9._#-]{1,160}", str(call_id)):
        raise ValueError('unsafe call_id')
    return 'call-' + hashlib.sha256(call_id.encode()).hexdigest()[:24] if '#' in call_id else call_id


class TurnMetrics:
    """Catat 6 timestamp per giliran + tulis JSONL metrik (tanpa audio/teks)."""

    def __init__(self) -> None:
        self._turns: list[dict[str, Any]] = []

    def record_turn(self, turn_id: str, timestamps: dict[str, float]) -> None:
        ts = dict(timestamps)
        # t_e2e = t_audio_out - t_user_stop (the number that matters).
        ts["t_e2e"] = ts["t_audio_out"] - ts["t_user_stop"]
        ts["turn_id"] = turn_id
        self._turns.append(ts)

    def write_jsonl(self, call_id: str, path: str | None = None) -> str:
        if path is None:

            stem = metric_file_stem(call_id)
            RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
            path = str(RECORDINGS_DIR / f"{stem}_turns.jsonl")
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            for turn in self._turns:
                fh.write(json.dumps(persistable_turn(turn), ensure_ascii=False) + "\n")
        return path

    def summary(self) -> dict[str, float | int]:
        # One valid server sample per logical user turn. Greeting, cancellation,
        # missing measurements and follow-up tool responses do not inflate count.
        samples = {}
        for t in self._turns:
            value = t.get('t_e2e')
            key = t.get('turn_id')
            if key == 'greeting' or t.get('merged_cancelled') or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                continue
            samples.setdefault(key or len(samples), value)
        e2e = list(samples.values())
        if not e2e:
            return {"count": 0}
        return {
            "count": len(e2e),
            "median_ms": median(e2e) * 1000,
            "min_ms": min(e2e) * 1000,
            "max_ms": max(e2e) * 1000,
        }


if __name__ == "__main__":
    import random

    tm = TurnMetrics()
    base = time.monotonic()
    random.seed(0)
    for i in range(3):
        t_user_stop = base + i * 5.0
        # Realistic sub-stage offsets; t_audio_out independent so t_e2e lands 500-3000ms.
        t_stt_final = t_user_stop + random.uniform(0.30, 0.50)
        t_llm_first = t_stt_final + random.uniform(1.50, 2.50)
        t_tts_first = t_llm_first + random.uniform(0.30, 0.60)
        t_audio_out = t_user_stop + random.uniform(0.50, 3.00)
        tm.record_turn(
            f"turn-{i + 1}",
            {
                "t_user_stop": t_user_stop,
                "t_stt_final": t_stt_final,
                "t_llm_first": t_llm_first,
                "t_tts_first": t_tts_first,
                "t_audio_out": t_audio_out,
            },
        )

    out = tm.write_jsonl("test-call", path="runs/T-08/test_turns.jsonl")

    expected = set(FIELD_NAMES) | {"turn_id"}
    with open(out, "r", encoding="utf-8") as fh:
        lines = [json.loads(line) for line in fh if line.strip()]
    for line in lines:
        missing = expected - line.keys()
        assert not missing, f"missing fields: {missing}"

    summary = tm.summary()
    assert 500 <= summary["min_ms"] <= 3000, f"t_e2e min {summary['min_ms']} out of range"
    assert 500 <= summary["max_ms"] <= 3000, f"t_e2e max {summary['max_ms']} out of range"

    print(f"WROTE: {out}")
    print(f"TURNS: {len(lines)}")
    print(f"FIELDS: {sorted(lines[0].keys())}")
    print(f"SUMMARY: {summary}")