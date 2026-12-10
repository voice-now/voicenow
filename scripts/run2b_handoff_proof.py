#!/usr/bin/env python3
"""Run-2b handoff proof: stop at a human handoff, restart, resume, finish.

The script is its own orchestrator. In the default ``parent`` role it:

1. clears the proof thread from the SQLite checkpoint file,
2. runs the flow in one child process (``baseline``): it interrupts at the
   ``handoff`` node and accepts in the same process,
3. runs it again in a child process (``interrupted``) that stops at the
   handoff and exits hard with ``os._exit`` - nothing stays in memory,
4. starts a fresh child (``resume``) that loads the same SQLite checkpoint,
   accepts the handoff with ``resume_handoff`` and finishes,
5. compares the final state (messages, node_id, variables, handoff records)
   and the visited node ids against the uninterrupted accept run. It also
   proves idempotency: the same decision again is a no-op and a different
   decision is rejected with a plain message.

Exit code 0 only when the verdict says ``identical``.

Usage:
    python scripts/run2b_handoff_proof.py --out artifacts/run2b_handoff.json
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from langgraph.checkpoint.sqlite import SqliteSaver  # noqa: E402

from src.flow.graph import (  # noqa: E402
    HandoffDecisionError,
    compile_graph,
    pending_handoff,
    resume_handoff,
    validate_graph,
)

#: Exit code of the child that stops at the handoff.
#: Distinct from ordinary failures so the parent can tell them apart.
KILL_EXIT = 43

BASELINE_THREAD = "run2b-handoff-baseline"
RESUME_THREAD = "run2b-handoff-resume"

INITIAL_STATE: dict[str, Any] = {
    "messages": [],
    "node_id": "",
    "variables": {"customer": "Budi", "issue_summary": "meja untuk empat orang"},
}

DEFAULT_FLOW: dict[str, Any] = {
    "version": 2,
    "nodes": {
        "start_node": {"type": "start", "edge_order": ["e_start_greet"]},
        "greet": {
            "type": "say",
            "message": {"mode": "literal", "text": "Halo {customer}, sebentar ya."},
            "edge_order": ["e_greet_handoff"],
        },
        "handoff": {
            "type": "handoff",
            "reason": "caller asks for a human",
            "summary_expr": {"$var": "issue_summary"},
            "edge_order": ["e_handoff_after"],
        },
        "after": {
            "type": "say",
            "message": {"mode": "literal", "text": "Tim kami melanjutkan percakapan ini."},
            "edge_order": ["e_after_end"],
        },
        "end_node": {"type": "end", "outcome": "success"},
    },
    "edges": {
        "e_start_greet": {
            "source": "start_node",
            "target": "greet",
            "forward_condition": {"type": "unconditional"},
        },
        "e_greet_handoff": {
            "source": "greet",
            "target": "handoff",
            "forward_condition": {"type": "unconditional"},
        },
        "e_handoff_after": {
            "source": "handoff",
            "target": "after",
            "forward_condition": {"type": "unconditional"},
        },
        "e_after_end": {
            "source": "after",
            "target": "end_node",
            "forward_condition": {"type": "unconditional"},
        },
    },
}


def _load_flow(path: str | None) -> dict[str, Any]:
    if not path:
        return json.loads(json.dumps(DEFAULT_FLOW))
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _state(values: dict[str, Any] | None) -> dict[str, Any]:
    values = values or {}
    return {
        "messages": list(values.get("messages") or []),
        "node_id": str(values.get("node_id") or ""),
        "variables": dict(values.get("variables") or {}),
        "handoff": dict(values.get("handoff") or {}),
        "handoffs": dict(values.get("handoffs") or {}),
        "handoff_decision": dict(values.get("handoff_decision") or {}),
        "outcome": str(values.get("outcome") or ""),
    }


def _visited(graph: Any, config: dict[str, Any]) -> list[str]:
    """Node ids in execution order, read from the checkpoint history."""
    ordered: list[str] = []
    for snapshot in graph.get_state_history(config):
        node_id = str((snapshot.values or {}).get("node_id") or "")
        if node_id and (not ordered or ordered[-1] != node_id):
            ordered.append(node_id)
    return list(reversed(ordered))


def _connect(db_path: str) -> sqlite3.Connection:
    return sqlite3.connect(db_path, check_same_thread=False)


def _clear_threads(db_path: str, thread_ids: list[str]) -> None:
    conn = _connect(db_path)
    try:
        saver = SqliteSaver(conn)
        saver.setup()
        for thread_id in thread_ids:
            saver.delete_thread(thread_id)
    finally:
        conn.close()


def _count_checkpoints(db_path: str, thread_ids: list[str]) -> int:
    if not Path(db_path).exists():
        return 0
    conn = _connect(db_path)
    try:
        placeholders = ",".join("?" for _ in thread_ids)
        row = conn.execute(
            f"SELECT count(*) FROM checkpoints WHERE thread_id IN ({placeholders})",
            thread_ids,
        ).fetchone()
        return int(row[0]) if row else 0
    except sqlite3.OperationalError:
        return 0
    finally:
        conn.close()


def _graph_for(flow: dict[str, Any], db_path: str) -> tuple[Any, sqlite3.Connection]:
    conn = _connect(db_path)
    saver = SqliteSaver(conn)
    saver.setup()
    graph = compile_graph(
        flow,
        llm=lambda messages, text: True,
        checkpointer=saver,
    )
    return graph, conn


def _run_child(role: str, args: argparse.Namespace, flow_path: Path,
               thread_id: str, result_path: Path) -> subprocess.CompletedProcess[str]:
    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--role", role,
        "--flow", str(flow_path),
        "--db", args.db,
        "--thread-id", thread_id,
        "--result", str(result_path),
    ]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    return subprocess.run(
        command, cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=180
    )


def _child(args: argparse.Namespace) -> int:
    flow = _load_flow(args.flow)
    errors = validate_graph(flow)
    if errors:
        print(json.dumps({"role": args.role, "errors": errors}, ensure_ascii=False))
        return 1

    result_path = Path(args.result)
    result_path.parent.mkdir(parents=True, exist_ok=True)
    if args.role == "baseline":
        _clear_threads(args.db, [args.thread_id])

    graph, conn = _graph_for(flow, args.db)
    config = {"configurable": {"thread_id": args.thread_id}}
    try:
        if args.role == "resume":
            request = pending_handoff(graph, config)
            if request is None:
                print(
                    json.dumps(
                        {"role": args.role, "error": "no pending handoff"},
                        ensure_ascii=False,
                    )
                )
                return 1
            final = resume_handoff(graph, config, {"decision": "accept", "note": "ok"})
            # Idempotency across the restart: the same decision changes
            # nothing, a different one is refused with a plain message.
            again = resume_handoff(graph, config, {"decision": "accept", "note": "ok"})
            conflict = ""
            try:
                resume_handoff(graph, config, {"decision": "close", "note": "late"})
            except HandoffDecisionError as exc:
                conflict = str(exc)
            payload = {
                "role": args.role,
                "thread_id": args.thread_id,
                "pid": os.getpid(),
                "state": _state(final),
                "visited": _visited(graph, config),
                "pending_before_resume": request,
                "idempotent_same_decision": _state(again) == _state(final),
                "different_decision_message": conflict,
            }
        else:
            graph.invoke(INITIAL_STATE, config, durability="sync")
            if args.role == "interrupted":
                # Stop here: the process dies with only the checkpoint on disk.
                print(
                    "run2b_handoff_proof: conversation stopped at the handoff; "
                    f"calling os._exit({KILL_EXIT})",
                    flush=True,
                )
                os._exit(KILL_EXIT)
            request = pending_handoff(graph, config)
            if request is None:
                print(
                    json.dumps(
                        {"role": args.role, "error": "handoff did not interrupt"},
                        ensure_ascii=False,
                    )
                )
                return 1
            final = resume_handoff(graph, config, {"decision": "accept", "note": "ok"})
            payload = {
                "role": args.role,
                "thread_id": args.thread_id,
                "pid": os.getpid(),
                "state": _state(final),
                "visited": _visited(graph, config),
                "pending_before_resume": request,
            }
        result_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    finally:
        conn.close()
    return 0


def _read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _tail(text: str, limit: int = 1200) -> str:
    return text.strip()[-limit:]


def _write_verdict(path: str, verdict: dict[str, Any]) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(verdict, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _parent(args: argparse.Namespace) -> int:
    flow = _load_flow(args.flow)
    errors = validate_graph(flow)
    if errors:
        verdict = {"identical": False, "errors": errors}
        _write_verdict(args.out, verdict)
        print(json.dumps(verdict, ensure_ascii=False, indent=2))
        return 1

    threads = [BASELINE_THREAD, RESUME_THREAD]
    Path(args.db).parent.mkdir(parents=True, exist_ok=True)
    pre_existing = _count_checkpoints(args.db, threads)
    _clear_threads(args.db, threads)

    workdir = Path(tempfile.mkdtemp(prefix="run2b-handoff-"))
    try:
        flow_path = workdir / "flow.json"
        flow_path.write_text(json.dumps(flow, ensure_ascii=False, indent=2), encoding="utf-8")
        baseline_result = workdir / "baseline.json"
        resume_result = workdir / "resumed.json"

        baseline_proc = _run_child(
            "baseline", args, flow_path, BASELINE_THREAD, baseline_result
        )
        if baseline_proc.returncode != 0:
            raise RuntimeError(
                "baseline child failed: " + _tail(baseline_proc.stderr or baseline_proc.stdout)
            )
        baseline = _read(baseline_result)

        stop_proc = _run_child(
            "interrupted", args, flow_path, RESUME_THREAD, workdir / "stopped.json"
        )
        if stop_proc.returncode != KILL_EXIT:
            raise RuntimeError(
                f"interrupted child exited {stop_proc.returncode}, expected "
                f"{KILL_EXIT} (the handoff stop never ran): "
                + _tail(stop_proc.stdout + stop_proc.stderr)
            )

        resume_proc = _run_child("resume", args, flow_path, RESUME_THREAD, resume_result)
        if resume_proc.returncode != 0:
            raise RuntimeError(
                "resume child failed: " + _tail(resume_proc.stderr or resume_proc.stdout)
            )
        resumed = _read(resume_result)

        state_equal = baseline["state"] == resumed["state"]
        visited_equal = baseline["visited"] == resumed["visited"]
        baseline_finished = baseline["state"]["node_id"] == "end_node"
        stopped_at_handoff = (
            resumed.get("pending_before_resume", {}).get("node_id") == "handoff"
        )
        same_decision_noop = bool(resumed.get("idempotent_same_decision"))
        conflict_message = str(resumed.get("different_decision_message") or "")
        different_decision_refused = "cannot be changed" in conflict_message
        identical = (
            state_equal
            and visited_equal
            and baseline_finished
            and stopped_at_handoff
            and same_decision_noop
            and different_decision_refused
        )
        verdict = {
            "identical": identical,
            "flow": args.flow or "builtin",
            "db": args.db,
            "checks": {
                "state_equal": state_equal,
                "visited_equal": visited_equal,
                "baseline_finished": baseline_finished,
                "stopped_at_handoff": stopped_at_handoff,
                "same_decision_is_idempotent": same_decision_noop,
                "different_decision_refused": different_decision_refused,
                "different_decision_message": conflict_message,
                "stop_exit_code": stop_proc.returncode,
                "pre_existing_checkpoints_cleared": pre_existing,
                "baseline_pid": baseline["pid"],
                "resume_pid": resumed["pid"],
            },
            "baseline": {
                "state": baseline["state"],
                "visited": baseline["visited"],
                "handoff_request": baseline.get("pending_before_resume"),
            },
            "resumed": {
                "state": resumed["state"],
                "visited": resumed["visited"],
                "pending_before_resume": resumed.get("pending_before_resume"),
            },
        }
        _write_verdict(args.out, verdict)
        print(json.dumps(verdict, ensure_ascii=False, indent=2))
        return 0 if identical else 1
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        verdict = {"identical": False, "error": str(exc)}
        _write_verdict(args.out, verdict)
        print(json.dumps(verdict, ensure_ascii=False, indent=2))
        return 1
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="artifacts/run2b_handoff.json",
                        help="verdict JSON path (default: %(default)s)")
    parser.add_argument("--db", default=None,
                        help="SQLite checkpoint file (default: alongside --out)")
    parser.add_argument("--flow", default=None,
                        help="version-2 graph JSON (default: built-in proof flow)")
    parser.add_argument("--role", default="parent",
                        choices=["parent", "baseline", "interrupted", "resume"],
                        help=argparse.SUPPRESS)
    parser.add_argument("--thread-id", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--result", default=None, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.db is None:
        args.db = str(Path(args.out).with_suffix(".sqlite"))

    if args.role == "parent":
        return _parent(args)
    if not args.thread_id or not args.result:
        parser.error("--thread-id and --result are required for child roles")
    return _child(args)


if __name__ == "__main__":
    raise SystemExit(main())
