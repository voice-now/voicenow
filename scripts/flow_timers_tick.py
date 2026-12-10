#!/usr/bin/env python3
"""Fire due flow timers: resume checkpointed conversations later.

One pass (:func:`src.flow.graph.timers.run_tick`) does all the work:

1. read the timers that are due and not exhausted,
2. claim each one with a single ``UPDATE ... WHERE fired_at IS NULL`` so two
   ticks can never fire the same timer,
3. resume the conversation through the same path the handoff resume uses - the
   stored graph from ``compile_graph`` over a ``SqliteSaver`` checkpoint and a
   ``Command(resume=...)`` with ``durability="sync"`` - or, for a
   ``say``/``prompt_agent`` timeout, ``Command(goto=target)``,
4. mark it fired, or release the claim so a later tick retries it.

The tick is safe to run twice: the atomic claim is the lock, and a timer the
other process already took is skipped.

``--flow`` is the version-2 graph document for every conversation this tick
serves. The graph has no production conversation binding in this run, so the
document is an argument (the tenant config will supply it once the default
engine moves to the graph). Log lines carry the conversation and node ids only,
never message content.

Usage:
    python scripts/flow_timers_tick.py --flow flow.json --checkpoints flow.sqlite --once
    python scripts/flow_timers_tick.py --flow flow.json --checkpoints flow.sqlite \\
        --loop --interval 30
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from langgraph.checkpoint.sqlite import SqliteSaver  # noqa: E402

from src.flow.graph import compile_graph, validate_graph  # noqa: E402
from src.flow.graph import timers  # noqa: E402
from src.flow.graph.session import _deterministic_llm  # noqa: E402


def _load_flow(path: str) -> dict[str, Any]:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _build_graph(
    flow: dict[str, Any], checkpoint_path: str, timer_path: str
) -> tuple[Any, Any, Any]:
    """``(graph, checkpoint connection, timer connection)`` for one flow."""
    checkpoint_conn = timers.connect(checkpoint_path)
    saver = SqliteSaver(checkpoint_conn)
    saver.setup()
    timer_conn = timers.connect(timer_path)
    graph = compile_graph(
        flow,
        llm=_deterministic_llm,
        checkpointer=saver,
        # A resume may enter another timed node, which must schedule its own
        # timer; the tick's clock is the real one.
        timer=timers.scheduler(timer_conn, lambda: datetime.now(timezone.utc)),
    )
    return graph, checkpoint_conn, timer_conn


def tick_once(graph: Any, timer_conn: Any) -> dict[str, int]:
    return timers.run_tick(
        timer_conn,
        graph,
        datetime.now(timezone.utc),
        log=lambda line: print(line, flush=True),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--flow", required=True, help="version-2 graph JSON document")
    parser.add_argument(
        "--checkpoints",
        required=True,
        help="SQLite checkpoint file holding the conversations to resume",
    )
    parser.add_argument(
        "--timers",
        default=None,
        help="SQLite timer file (default: the --checkpoints file)",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="fire due timers once and exit (the default)",
    )
    parser.add_argument(
        "--loop", action="store_true", help="keep ticking every --interval seconds"
    )
    parser.add_argument(
        "--interval", type=float, default=30.0, help="seconds between ticks (default: 30)"
    )
    args = parser.parse_args(argv)

    flow = _load_flow(args.flow)
    errors = validate_graph(flow)
    if errors:
        for error in errors:
            print(f"flow_timers_tick: invalid flow: {error}", file=sys.stderr)
        return 1

    timer_path = args.timers or args.checkpoints
    graph, checkpoint_conn, timer_conn = _build_graph(
        flow, args.checkpoints, timer_path
    )
    try:
        if not args.loop:
            tick_once(graph, timer_conn)
            return 0
        interval = max(0.0, float(args.interval))
        while True:
            tick_once(graph, timer_conn)
            time.sleep(interval)
    except KeyboardInterrupt:  # pragma: no cover - operator stops the loop
        return 0
    finally:
        checkpoint_conn.close()
        timer_conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
