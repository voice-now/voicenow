#!/usr/bin/env python3
"""Run-1 resume proof: a graph conversation survives a hard process death.

The script is its own orchestrator. In the default ``parent`` role it:

1. clears the two proof threads from the SQLite checkpoint file (so a second
   invocation on the same file starts from the same place),
2. runs the flow uninterrupted in a child process (``baseline``),
3. runs it again in a child process that calls ``os._exit`` inside the
   ``RESUME_AT`` node (``interrupt``),
4. starts a fresh child (``resume``) that loads the checkpoint from the same
   SQLite file and finishes the conversation,
5. compares final state (messages, node_id, variables) and visited node ids,
   writes a JSON verdict and exits 0 only when they are identical.

The flow defaults to ``start -> say -> prompt_agent -> end`` with an ``llm``
condition in the middle; ``--flow`` accepts any valid version-2 graph whose
``RESUME_AT`` node is a ``prompt_agent`` (the injected fake model is where the
hard exit is triggered, because that node is the only model seam in run 1).

Usage:
    python scripts/run1_resume_proof.py --out artifacts/run1_resume.json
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

from src.flow.graph import BASE_PROMPT, compile_graph, validate_graph  # noqa: E402

#: Exit code of the interrupted child; distinct from ordinary failures.
KILL_EXIT = 42

BASELINE_THREAD = "run1-proof-baseline"
RESUME_THREAD = "run1-proof-resume"

INITIAL_STATE: dict[str, Any] = {"messages": [], "node_id": "", "variables": {}}

DEFAULT_FLOW: dict[str, Any] = {
    "version": 2,
    "nodes": {
        "start_node": {"type": "start", "edge_order": ["e_start_greet"]},
        "greet": {
            "type": "say",
            "message": {"mode": "literal", "text": "Halo, ada yang bisa kami bantu?"},
            "edge_order": ["e_greet_agent", "e_greet_end"],
        },
        "agent": {
            "type": "prompt_agent",
            "additional_prompt": "Jawab pertanyaan jam buka.",
            "edge_order": ["e_agent_end"],
        },
        "end_node": {"type": "end", "outcome": "success"},
    },
    "edges": {
        "e_start_greet": {
            "source": "start_node",
            "target": "greet",
            "forward_condition": {"type": "unconditional"},
        },
        "e_greet_agent": {
            "source": "greet",
            "target": "agent",
            # The llm condition sits mid-flow; the unconditional edge after it
            # is the fallback and only runs when this edge is false.
            "forward_condition": {
                "type": "llm",
                "sentence": "Apakah pelanggan menanyakan jam buka?",
            },
        },
        "e_greet_end": {
            "source": "greet",
            "target": "end_node",
            "forward_condition": {"type": "unconditional"},
        },
        "e_agent_end": {
            "source": "agent",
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
    }


def _visited(graph: Any, config: dict[str, Any]) -> list[str]:
    """Node ids in execution order, read from the checkpoint history."""
    ordered: list[str] = []
    for snapshot in graph.get_state_history(config):
        node_id = str((snapshot.values or {}).get("node_id") or "")
        if node_id and (not ordered or ordered[-1] != node_id):
            ordered.append(node_id)
    return list(reversed(ordered))


def _fake_llm(flow: dict[str, Any], resume_at: str | None):
    """Deterministic fake model: true conditions, fixed prompt-agent replies."""
    prompts: dict[str, str] = {}
    for node_id, node in flow["nodes"].items():
        if node["type"] != "prompt_agent":
            continue
        additional = node.get("additional_prompt") or ""
        prompt = f"{BASE_PROMPT}\n\n{additional}" if additional else BASE_PROMPT
        prompts[prompt] = node_id

    def llm(messages: list[dict[str, Any]], text: str) -> bool | str:
        node_id = prompts.get(text)
        if node_id is not None:
            if resume_at == node_id:
                print(
                    f"run1_resume_proof: reached {node_id!r} with RESUME_AT; "
                    f"calling os._exit({KILL_EXIT})",
                    flush=True,
                )
                os._exit(KILL_EXIT)
            return f"[{node_id}] Kami buka 09.00-17.00."
        return True

    return llm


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
    if role == "interrupt":
        command += ["--resume-at", args.resume_at]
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

    conn = _connect(args.db)
    try:
        saver = SqliteSaver(conn)
        saver.setup()
        kill_node = args.resume_at if args.role == "interrupt" else None
        graph = compile_graph(flow, llm=_fake_llm(flow, kill_node), checkpointer=saver)
        config = {"configurable": {"thread_id": args.thread_id}}
        before = None
        if args.role == "resume":
            snapshot = graph.get_state(config)
            before = {
                "next": list(snapshot.next),
                "node_id": _state(snapshot.values)["node_id"],
            }
        if args.role == "resume":
            graph.invoke(None, config, durability="sync")
        else:
            # durability="sync" is required: the default "async" lets a hard
            # os._exit outrun the checkpoint write, which would defeat the proof.
            graph.invoke(INITIAL_STATE, config, durability="sync")

        snapshot = graph.get_state(config)
        payload = {
            "role": args.role,
            "thread_id": args.thread_id,
            "pid": os.getpid(),
            "state": _state(snapshot.values),
            "visited": _visited(graph, config),
        }
        if before is not None:
            payload["before_resume"] = before
        result_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    finally:
        conn.close()
    return 0


def _read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _parent(args: argparse.Namespace) -> int:
    flow = _load_flow(args.flow)
    errors = validate_graph(flow)
    if errors:
        verdict = {"identical": False, "errors": errors}
        _write_verdict(args.out, verdict)
        print(json.dumps(verdict, ensure_ascii=False, indent=2))
        return 1
    resume_node = flow["nodes"].get(args.resume_at)
    if not isinstance(resume_node, dict) or resume_node.get("type") != "prompt_agent":
        verdict = {
            "identical": False,
            "errors": [
                f"--resume-at {args.resume_at!r} must name a prompt_agent node; "
                "run 1 triggers the hard exit at the only model seam"
            ],
        }
        _write_verdict(args.out, verdict)
        print(json.dumps(verdict, ensure_ascii=False, indent=2))
        return 1

    threads = [BASELINE_THREAD, RESUME_THREAD]
    Path(args.db).parent.mkdir(parents=True, exist_ok=True)
    pre_existing = _count_checkpoints(args.db, threads)
    _clear_threads(args.db, threads)

    workdir = Path(tempfile.mkdtemp(prefix="run1-resume-"))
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

        interrupt_proc = _run_child(
            "interrupt", args, flow_path, RESUME_THREAD, workdir / "interrupted.json"
        )
        if interrupt_proc.returncode != KILL_EXIT:
            raise RuntimeError(
                f"interrupt child exited {interrupt_proc.returncode}, expected "
                f"{KILL_EXIT} (the hard exit never ran): "
                + _tail(interrupt_proc.stdout + interrupt_proc.stderr)
            )

        resume_proc = _run_child("resume", args, flow_path, RESUME_THREAD, resume_result)
        if resume_proc.returncode != 0:
            raise RuntimeError(
                "resume child failed: " + _tail(resume_proc.stderr or resume_proc.stdout)
            )
        resumed = _read(resume_result)

        state_equal = baseline["state"] == resumed["state"]
        visited_equal = baseline["visited"] == resumed["visited"]
        resumed_from_kill = resumed.get("before_resume", {}).get("next") == [args.resume_at]
        baseline_finished = baseline["state"]["node_id"] == "end_node"
        identical = state_equal and visited_equal and resumed_from_kill and baseline_finished

        verdict = {
            "identical": identical,
            "resume_at": args.resume_at,
            "flow": args.flow or "builtin",
            "db": args.db,
            "checks": {
                "state_equal": state_equal,
                "visited_equal": visited_equal,
                "baseline_finished": baseline_finished,
                "resumed_from_killed_node": resumed_from_kill,
                "interrupt_exit_code": interrupt_proc.returncode,
                "pre_existing_checkpoints_cleared": pre_existing,
                "baseline_pid": baseline["pid"],
                "resume_pid": resumed["pid"],
            },
            "baseline": {"state": baseline["state"], "visited": baseline["visited"]},
            "resumed": {
                "state": resumed["state"],
                "visited": resumed["visited"],
                "before_resume": resumed.get("before_resume"),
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


def _tail(text: str, limit: int = 1200) -> str:
    return text.strip()[-limit:]


def _write_verdict(path: str, verdict: dict[str, Any]) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(verdict, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="artifacts/run1_resume.json",
                        help="verdict JSON path (default: %(default)s)")
    parser.add_argument("--db", default=None,
                        help="SQLite checkpoint file (default: alongside --out)")
    parser.add_argument("--flow", default=None,
                        help="version-2 graph JSON (default: built-in 4-node proof flow)")
    parser.add_argument("--resume-at", default="agent",
                        help="prompt_agent node that dies hard (default: %(default)s)")
    parser.add_argument("--role", default="parent",
                        choices=["parent", "baseline", "interrupt", "resume"],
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
