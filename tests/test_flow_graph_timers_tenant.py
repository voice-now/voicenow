"""Run-2c4 S2: the timer, checkpoint-thread and binding keys are tenant-scoped.

A customer-facing conversation id is not globally unique: two businesses may
legitimately see the same WhatsApp number or web-chat id. Every durable key
must therefore be ``(tenant_id, conversation_id)``, and the migration that adds
the column to an existing store must preserve rows, backfill only what the
conversation record proves, and report what it cannot resolve instead of
guessing.
"""
from __future__ import annotations

import json
import sqlite3
import importlib.util
from pathlib import Path
from datetime import datetime, timedelta, timezone
from typing import Any

from src.flow.graph import binding, timers
from src.flow.graph import compile_graph

NOW = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)

TENANT_A = "11111111-1111-4111-8111-111111111111"
TENANT_B = "22222222-2222-4222-8222-222222222222"
CONVERSATION = "conv-shared"


def store(tmp_path) -> sqlite3.Connection:
    return timers.connect(tmp_path / "flow_timers.sqlite")


def schedule(conn: sqlite3.Connection, tenant_id: str, *, reason: str = "wait") -> dict:
    return timers.schedule(
        conn,
        tenant_id=tenant_id,
        conversation_id=CONVERSATION,
        node_id="pause",
        reason=reason,
        due_at=NOW + timedelta(minutes=15),
        payload={"kind": "wait", "target": "after"},
    )


def pending(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return timers.due(conn, NOW + timedelta(days=1))


# --------------------------------------------------------- storage key -----


def test_the_timer_table_key_carries_the_tenant(tmp_path):
    conn = store(tmp_path)
    assert "tenant_id" in [row[1] for row in conn.execute("PRAGMA table_info(flow_timers)")]
    assert timers.UNIQUE_KEY == "(tenant_id, conversation_id, node_id, reason)"


def test_two_tenants_with_the_same_conversation_get_independent_timers(tmp_path):
    conn = store(tmp_path)
    first = schedule(conn, TENANT_A)
    second = schedule(conn, TENANT_B)

    assert first["id"] != second["id"]
    assert {row["tenant_id"] for row in pending(conn)} == {TENANT_A, TENANT_B}
    assert len(pending(conn)) == 2


def test_scheduling_again_only_moves_the_same_tenants_timer(tmp_path):
    conn = store(tmp_path)
    schedule(conn, TENANT_A)
    schedule(conn, TENANT_B)
    later = NOW + timedelta(hours=2)

    moved = timers.schedule(
        conn,
        tenant_id=TENANT_A,
        conversation_id=CONVERSATION,
        node_id="pause",
        reason="wait",
        due_at=later,
        payload={"kind": "wait", "target": "moved"},
    )

    assert moved["due_at"] == later
    due = pending(conn)
    by_tenant = {row["tenant_id"]: row for row in due}
    assert by_tenant[TENANT_A]["payload"]["target"] == "moved"
    assert by_tenant[TENANT_B]["payload"]["target"] == "after"


def test_a_cancel_is_scoped_to_its_tenant(tmp_path):
    conn = store(tmp_path)
    schedule(conn, TENANT_A)
    schedule(conn, TENANT_B)

    assert timers.cancel(conn, CONVERSATION, tenant_id=TENANT_A) == 1
    assert [row["tenant_id"] for row in pending(conn)] == [TENANT_B]

    assert timers.cancel(conn, CONVERSATION, tenant_id=TENANT_B) == 1
    assert pending(conn) == []


def test_the_legacy_cancel_drops_every_tenant(tmp_path):
    conn = store(tmp_path)
    schedule(conn, TENANT_A)
    schedule(conn, TENANT_B)

    assert timers.cancel(conn, CONVERSATION) == 2
    assert pending(conn) == []


def test_the_legacy_unscoped_scope_is_still_supported(tmp_path):
    conn = store(tmp_path)
    timer = schedule(conn, "")

    assert timer["tenant_id"] == ""
    assert timers.cancel(conn, CONVERSATION, tenant_id="") == 1


def test_the_checkpoint_thread_is_tenant_scoped_and_legacy_ids_are_unchanged():
    assert timers.thread_id(TENANT_A, CONVERSATION) == f"{TENANT_A}:{CONVERSATION}"
    assert timers.thread_id(TENANT_B, CONVERSATION) != timers.thread_id(
        TENANT_A, CONVERSATION
    )
    assert timers.thread_id("", CONVERSATION) == CONVERSATION


# ------------------------------------------------------------- migration ---

LEGACY_DDL = """
CREATE TABLE flow_timers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    due_at TEXT NOT NULL,
    reason TEXT NOT NULL,
    payload TEXT NOT NULL DEFAULT '{}',
    fired_at TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    UNIQUE (conversation_id, node_id, reason)
);
CREATE INDEX flow_timers_due ON flow_timers (fired_at, attempts, due_at);
"""


def legacy_store(path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.executescript(LEGACY_DDL)
    conn.execute(
        "INSERT INTO flow_timers"
        " (conversation_id, node_id, due_at, reason, payload)"
        " VALUES (?, 'pause', ?, 'wait', '{\"kind\": \"wait\", \"target\": \"a\"}')",
        (CONVERSATION, "2026-01-01T10:15:00.000000Z"),
    )
    conn.execute(
        "INSERT INTO flow_timers"
        " (conversation_id, node_id, due_at, reason, payload, fired_at, attempts)"
        " VALUES ('conv-unknown', 'ask', ?, 'prompt_agent', '{}', ?, 2)",
        ("2026-01-01T10:15:00.000000Z", "2026-01-01T10:00:00.000000Z"),
    )
    conn.commit()
    return conn


def test_setup_adds_the_tenant_column_to_a_legacy_store(tmp_path):
    connection = legacy_store(tmp_path / "legacy.sqlite")
    connection.close()

    conn = timers.connect(tmp_path / "legacy.sqlite")

    columns = [row[1] for row in conn.execute("PRAGMA table_info(flow_timers)")]
    assert "tenant_id" in columns
    rows = conn.execute(
        "SELECT tenant_id, conversation_id, payload, fired_at, attempts"
        " FROM flow_timers ORDER BY id"
    ).fetchall()
    assert len(rows) == 2
    assert rows[0][0] == "" and rows[0][1] == CONVERSATION
    assert json.loads(rows[0][2])["target"] == "a"
    assert rows[1][0] == "" and rows[1][1] == "conv-unknown"
    assert rows[1][3] is not None and rows[1][4] == 2


def test_the_migration_preserves_rows_and_backfills_only_what_it_can_prove(tmp_path):
    connection = legacy_store(tmp_path / "legacy.sqlite")
    connection.close()
    conn = timers.connect(tmp_path / "legacy.sqlite")

    report = timers.migrate_tenant_scope(
        conn, lambda conversation: TENANT_A if conversation == CONVERSATION else None
    )

    assert report["migrated"] == 1
    assert report["remaining_unscoped"] == 1
    assert report["dry_run"] is False
    assert [item["conversation_id"] for item in report["unresolved"]] == ["conv-unknown"]
    assert report["unresolved"][0]["timers"] == 1
    rows = conn.execute(
        "SELECT tenant_id, conversation_id, payload, fired_at, attempts"
        " FROM flow_timers ORDER BY id"
    ).fetchall()
    by_conversation = {row[1]: row for row in rows}
    assert by_conversation[CONVERSATION][0] == TENANT_A
    assert json.loads(by_conversation[CONVERSATION][2])["target"] == "a"
    # The unresolved row is never guessed and never dropped.
    assert by_conversation["conv-unknown"][0] == ""
    assert by_conversation["conv-unknown"][3] is not None


def test_the_migration_allows_the_same_key_in_two_tenants_after_rebuild(tmp_path):
    connection = legacy_store(tmp_path / "legacy.sqlite")
    connection.close()
    conn = timers.connect(tmp_path / "legacy.sqlite")
    timers.migrate_tenant_scope(conn, lambda conversation: TENANT_A)

    schedule(conn, TENANT_A)
    schedule(conn, TENANT_B)

    rows = conn.execute(
        "SELECT tenant_id FROM flow_timers WHERE conversation_id = ?",
        (CONVERSATION,),
    ).fetchall()
    assert {row[0] for row in rows} == {TENANT_A, TENANT_B}


def test_the_migration_never_guesses_an_ambiguous_tenant(tmp_path):
    connection = legacy_store(tmp_path / "legacy.sqlite")
    connection.close()
    conn = timers.connect(tmp_path / "legacy.sqlite")

    def ambiguous(conversation: str) -> str | None:
        raise ValueError("3 tenants share this conversation id")

    report = timers.migrate_tenant_scope(conn, ambiguous)

    assert report["migrated"] == 0
    assert report["remaining_unscoped"] == 2
    assert {item["conversation_id"] for item in report["unresolved"]} == {
        CONVERSATION,
        "conv-unknown",
    }
    assert all("ValueError" in item["reason"] for item in report["unresolved"])


def test_a_dry_run_reports_without_writing(tmp_path):
    connection = legacy_store(tmp_path / "legacy.sqlite")
    connection.close()
    conn = timers.connect(tmp_path / "legacy.sqlite")

    report = timers.migrate_tenant_scope(
        conn, lambda conversation: TENANT_A, dry_run=True
    )

    assert report["dry_run"] is True
    assert report["migrated"] == 2
    assert report["remaining_unscoped"] == 2
    assert conn.execute(
        "SELECT count(*) FROM flow_timers WHERE tenant_id = ''"
    ).fetchone()[0] == 2


def test_repeating_the_migration_is_a_no_op(tmp_path):
    connection = legacy_store(tmp_path / "legacy.sqlite")
    connection.close()
    conn = timers.connect(tmp_path / "legacy.sqlite")
    resolver = lambda conversation: TENANT_A if conversation == CONVERSATION else None

    timers.migrate_tenant_scope(conn, resolver)
    second = timers.migrate_tenant_scope(conn, resolver)

    assert second["migrated"] == 0
    assert second["already_scoped"] >= 1
    assert second["remaining_unscoped"] == 1


def test_the_migration_cli_writes_the_report(tmp_path):
    connection = legacy_store(tmp_path / "legacy.sqlite")
    connection.close()
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location(
        "migrate_flow_timers_tenant",
        root / "scripts" / "migrate_flow_timers_tenant.py",
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    report_path = tmp_path / "report.json"

    report = module.migrate(
        str(tmp_path / "legacy.sqlite"),
        apply=True,
        resolve=lambda conversation: TENANT_A,
        report_path=str(report_path),
    )

    assert report["migrated"] == 2
    assert json.loads(report_path.read_text(encoding="utf-8"))["migrated"] == 2


# --------------------------------------------------------------- binding ---


def test_the_conversation_lookup_can_be_scoped_to_a_tenant():
    seen: list[str] = []
    record = {
        "tenant_id": TENANT_A,
        "channel": "whatsapp",
        "agent_config": {"flow_graph": {"version": 2, "nodes": {}, "edges": {}}},
    }

    def query(sql: str) -> str:
        seen.append(sql)
        return json.dumps(record)

    found = binding.conversation_record(
        CONVERSATION, tenant_id=TENANT_A, query=query
    )

    assert found == record
    assert CONVERSATION.encode().hex() in seen[0]
    assert TENANT_A.encode().hex() in seen[0]
    assert "::uuid" in seen[0]


def test_an_empty_tenant_does_not_fall_back_to_an_unscoped_lookup():
    assert (
        binding.conversation_record(
            CONVERSATION, tenant_id="", query=lambda sql: "null"
        )
        is None
    )


def test_the_tenants_of_a_conversation_are_listed_for_the_migration():
    seen: list[str] = []

    def query(sql: str) -> str:
        seen.append(sql)
        return json.dumps([TENANT_A, TENANT_B])

    assert binding.tenants_for_conversation(CONVERSATION, query=query) == [
        TENANT_A,
        TENANT_B,
    ]
    assert CONVERSATION.encode().hex() in seen[0]


# ------------------------------------------------------------- tick key ----


class _Snapshot:
    values: dict[str, Any] = {"conversation_id": CONVERSATION, "node_id": "pause"}
    tasks: tuple = ()
    next: tuple = ()


class _Graph:
    def __init__(self) -> None:
        self.configs: list[dict[str, Any]] = []

    def get_state(self, config: dict[str, Any]) -> _Snapshot:
        return _Snapshot()

    def invoke(self, command: Any, config: dict[str, Any], **kwargs: Any) -> dict:
        self.configs.append(config)
        return {"node_id": "after"}


def test_the_tick_resolves_and_resumes_each_tenant_separately(tmp_path):
    conn = store(tmp_path)
    timers.schedule(
        conn,
        tenant_id=TENANT_A,
        conversation_id=CONVERSATION,
        node_id="pause",
        reason="wait",
        due_at=NOW - timedelta(minutes=1),
        payload={"kind": "timeout", "entry": "marker", "target": "after"},
    )
    timers.schedule(
        conn,
        tenant_id=TENANT_B,
        conversation_id=CONVERSATION,
        node_id="pause",
        reason="wait",
        due_at=NOW - timedelta(minutes=1),
        payload={"kind": "timeout", "entry": "marker", "target": "after"},
    )
    graphs = {TENANT_A: _Graph(), TENANT_B: _Graph()}
    seen: list[tuple[str, str]] = []

    def graph_for(tenant_id: str, conversation_id: str) -> _Graph | None:
        seen.append((tenant_id, conversation_id))
        return graphs.get(tenant_id)

    summary = timers.run_tick(conn, None, NOW, graph_for=graph_for)

    assert summary["fired"] == 2
    assert sorted(seen) == sorted(
        [(TENANT_A, CONVERSATION), (TENANT_B, CONVERSATION)]
    )
    for tenant_id, graph in graphs.items():
        assert graph.configs[0]["configurable"]["thread_id"] == (
            f"{tenant_id}:{CONVERSATION}"
        )


# ---------------------------------------------------- graph schedule seam ---


def timeout_flow() -> dict[str, Any]:
    """start -> say(5 minute timeout lane) -> end."""
    return {
        "version": 2,
        "nodes": {
            "start_node": {"type": "start", "edge_order": ["e_start"]},
            "ask": {
                "type": "say",
                "message": {"mode": "literal", "text": "Masih di sana?"},
                "on_timeout": {
                    "after": {"amount": 5, "unit": "minute"},
                    "target": "end_node",
                },
                "edge_order": ["e_ask_end"],
            },
            "end_node": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e_start": {
                "source": "start_node",
                "target": "ask",
                "forward_condition": {"type": "unconditional"},
            },
            "e_ask_end": {
                "source": "ask",
                "target": "end_node",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


def test_a_graph_node_puts_the_tenant_in_the_timer_request():
    seen: list[dict[str, Any]] = []

    def timer(request: dict[str, Any]) -> dict[str, Any]:
        seen.append(dict(request))
        return {}

    graph = compile_graph(timeout_flow(), llm=lambda messages, text: True, timer=timer)
    graph.invoke(
        {
            "messages": [],
            "node_id": "",
            "variables": {},
            "conversation_id": CONVERSATION,
            "tenant_id": TENANT_A,
        }
    )

    assert seen and seen[0]["tenant_id"] == TENANT_A
    assert seen[0]["conversation_id"] == CONVERSATION


def test_the_end_node_cancels_only_its_own_tenants_timers(tmp_path, monkeypatch):
    monkeypatch.setenv(timers.STORE_ENV_VAR, str(tmp_path / "flow_timers.sqlite"))
    conn = store(tmp_path)
    schedule(conn, TENANT_A)
    schedule(conn, TENANT_B)

    graph = compile_graph(
        timeout_flow(), llm=lambda messages, text: True, timer=lambda request: {}
    )
    graph.invoke(
        {
            "messages": [],
            "node_id": "",
            "variables": {},
            "conversation_id": CONVERSATION,
            "tenant_id": TENANT_A,
        }
    )

    assert [row["tenant_id"] for row in pending(conn)] == [TENANT_B]
