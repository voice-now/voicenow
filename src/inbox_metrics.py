"""Small per-tenant inbox counters shared by the WhatsApp loop and ops routes.

No dependencies: a process-local counter table plus an append-only JSONL log.
The WhatsApp loop process owns the interesting events, and the API process
serves them, so the API reads the JSONL tail when the counters are empty (the
normal container topology has two processes).
"""
from __future__ import annotations

import json
import os
import threading
import time
from collections import Counter
from pathlib import Path

_LOCK = threading.Lock()
_COUNTERS: Counter = Counter()
_RECENT: list[dict] = []
_RECENT_MAX = 200


def metrics_path() -> Path:
    return Path(os.environ.get('INBOX_METRICS_PATH', 'data/inbox_metrics.jsonl'))


def record(tenant: str | None, event: str, **fields) -> None:
    """Count one event; never include message text or phone numbers in fields."""
    tenant = tenant or '-'
    item = {'at': round(time.time(), 3), 'tenant': tenant, 'event': event, 'fields': fields}
    with _LOCK:
        _COUNTERS[f'{tenant}|{event}'] += 1
        _RECENT.append(item)
        del _RECENT[:-_RECENT_MAX]
    try:
        path = metrics_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'a', encoding='utf-8') as fh:
            fh.write(json.dumps(item, separators=(',', ':')) + '\n')
    except OSError:
        pass  # metrics must never break a send/ingress decision


def _tail(limit: int = 200) -> list[dict]:
    try:
        lines = metrics_path().read_text(encoding='utf-8').splitlines()[-limit:]
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict) and item.get('event'):
            out.append(item)
    return out


def snapshot(tenant: str | None = None) -> dict:
    with _LOCK:
        counters = dict(_COUNTERS)
    if not counters:  # different process than the WhatsApp loop: read its log
        for item in _tail(1000):
            counters[f"{item.get('tenant', '-')}|{item.get('event')}"] = \
                counters.get(f"{item.get('tenant', '-')}|{item.get('event')}", 0) + 1
    out: dict[str, dict[str, int]] = {}
    for key, count in counters.items():
        t, _, event = key.partition('|')
        if tenant and t != tenant:
            continue
        out.setdefault(t, {})[event] = count
    return out


def recent(limit: int = 50) -> list[dict]:
    with _LOCK:
        items = list(_RECENT)
    return items[-limit:] if items else _tail(limit)[-limit:]


def prometheus(tenant: str | None = None) -> str:
    lines = ['# HELP voicenow_inbox_events_total Inbox pipeline events by tenant.',
             '# TYPE voicenow_inbox_events_total counter']
    data = snapshot(tenant)
    for t in sorted(data):
        for event in sorted(data[t]):
            lines.append(f'voicenow_inbox_events_total{{tenant="{t}",event="{event}"}} {data[t][event]}')
    return '\n'.join(lines) + '\n'


def reset() -> None:
    """Test helper; never called by production code."""
    with _LOCK:
        _COUNTERS.clear()
        _RECENT.clear()
