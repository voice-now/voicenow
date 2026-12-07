"""Inbox counters + ops endpoints (no browser, admin dependency overridden)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from src import inbox_metrics

T = 'tenant-a'


@pytest.fixture(autouse=True)
def _clean(tmp_path, monkeypatch):
    monkeypatch.setenv('INBOX_METRICS_PATH', str(tmp_path / 'metrics.jsonl'))
    inbox_metrics.reset()
    yield
    inbox_metrics.reset()


def test_record_snapshot_and_prometheus():
    inbox_metrics.record(T, 'ingress.job', kind='ai')
    inbox_metrics.record(T, 'dispatch.sent', kind='ai')
    inbox_metrics.record('tenant-b', 'dispatch.unknown')
    snap = inbox_metrics.snapshot()
    assert snap[T]['ingress.job'] == 1 and snap[T]['dispatch.sent'] == 1
    assert snap['tenant-b']['dispatch.unknown'] == 1
    assert inbox_metrics.snapshot(T) == {T: {'ingress.job': 1, 'dispatch.sent': 1}}
    text = inbox_metrics.prometheus(T)
    assert 'voicenow_inbox_events_total{tenant="tenant-a",event="dispatch.sent"} 1' in text
    assert 'tenant-b' not in text
    assert inbox_metrics.recent(10)[0]['event'] == 'ingress.job'


def test_metrics_never_carry_message_text_or_phone():
    inbox_metrics.record(T, 'ingress.job')
    line = json.loads(Path(inbox_metrics.metrics_path()).read_text().splitlines()[-1])
    assert set(line) == {'at', 'tenant', 'event', 'fields'} and line['fields'] == {}


def test_snapshot_reads_other_process_log_when_counters_empty():
    inbox_metrics.record(T, 'dispatch.sent')
    inbox_metrics._COUNTERS.clear()  # simulate the API process (loop owns memory)
    assert inbox_metrics.snapshot()[T]['dispatch.sent'] == 1


# D-24: uji "/api/ops/inbox-health" untuk outbox SQLite dihapus bersama jalur
# storage inbox container. Endpoint ops masih dimiliki modul ops; pemiliknya perlu
# mengarahkannya ke Human Inbox Supabase sebelum menambah uji baru.
