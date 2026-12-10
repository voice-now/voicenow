#!/usr/bin/env python3
"""Fire due flow timers: resume checkpointed conversations later.

One pass (:func:`src.flow.graph.timers.run_tick`) does all the work:

1. read the timers that are due and not exhausted,
2. resolve the flow document of each timer's ``(tenant_id, conversation_id)``
   from its stored conversation record (``inbox_threads`` -> that tenant's
   published ``agent_config.flow_graph``, see :mod:`src.flow.graph.binding`);
   a legacy row without a tenant falls back to the conversation-id lookup and
   ``--flow`` is a debug override that forces one document for every
   conversation,
3. take the conversation's turn lock (the same one an inbound turn takes), then
   claim the timer with a single ``UPDATE ... WHERE fired_at IS NULL`` so two
   ticks can never fire the same timer and a live turn is never resumed under;
   a busy thread leaves its timer pending for the next pass,
4. resume the conversation through the same path the handoff resume uses - the
   stored graph from ``compile_graph`` over a ``SqliteSaver`` checkpoint and a
   ``Command(resume=...)`` with ``durability="sync"`` - or, for a
   ``say``/``prompt_agent`` timeout, ``Command(goto=target)``,
5. mark it fired, or release the claim so a later tick retries it.

The tick is safe to run twice: the atomic claim is the lock, and a timer the
other process already took is skipped. A conversation whose flow cannot be
resolved is logged and left pending, so a temporary store failure does not
delete scheduled work. Log lines carry the conversation and node ids only,
never message content.

Usage:
    python scripts/flow_timers_tick.py --checkpoints flow.sqlite --once
    python scripts/flow_timers_tick.py --checkpoints flow.sqlite --loop \\
        --interval 30
    python scripts/flow_timers_tick.py --flow flow.json --checkpoints flow.sqlite --once

An inbound turn schedules its timers into the process timer store
(``FLOW_TIMERS_PATH``, default ``data/flow_timers.sqlite``) and checkpoints into
``FLOW_CHECKPOINTS_PATH``. Point ``--checkpoints`` at the checkpoint file and
``--timers`` at the timer store - the tick cannot fire a timer it cannot see,
and a ``wait`` armed by a live message is exactly that.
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

from src.flow.graph import binding  # noqa: E402
from src.flow.graph import compile_graph, validate_graph  # noqa: E402
from src.flow.graph import timers  # noqa: E402
from src.flow.graph.session import _deterministic_llm  # noqa: E402


def _load_flow(path: str) -> dict[str, Any]:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _compiler(
    checkpoint_saver: SqliteSaver, timer_conn: Any
) -> Any:
    """A ``document -> graph`` compiler sharing the tick's saver and store."""

    def compile_document(flow: dict[str, Any]) -> Any:
        errors = validate_graph(flow)
        if errors:
            raise ValueError("; ".join(errors))
        return compile_graph(
            flow,
            llm=_deterministic_llm,
            checkpointer=checkpoint_saver,
            # A resume may enter another timed node, which must schedule its own
            # timer; the tick's clock is the real one.
            timer=timers.scheduler(timer_conn, timers.utcnow),
        )

    return compile_document


def _open_tick_store(
    checkpoints: str, timer_path: str
) -> tuple[Any, Any, Any]:
    """``(checkpoint connection, timer connection, saver)`` for one tick."""
    checkpoint_conn = timers.connect(checkpoints)
    saver = SqliteSaver(checkpoint_conn)
    saver.setup()
    timer_conn = timers.connect(timer_path)
    return checkpoint_conn, timer_conn, saver


def tick_once(graph: Any, timer_conn: Any, *, graph_for: Any = None) -> dict[str, int]:
    return timers.run_tick(
        timer_conn,
        graph,
        datetime.now(timezone.utc),
        log=lambda line: print(line, flush=True),
        graph_for=graph_for,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--flow",
        default=None,
        help="debug override: use this version-2 graph JSON document for every "
        "conversation instead of the stored conversation record",
    )
    parser.add_argument(
        "--checkpoints",
        required=True,
        help="SQLite checkpoint file holding the conversations to resume",
    )
    parser.add_argument(
        "--timers",
        default=None,
        help="SQLite timer file (default: the --checkpoints file); pass the "
        "process timer store (FLOW_TIMERS_PATH) so timers armed by inbound "
        "messages are fired too",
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

    override: dict[str, Any] | None = None
    if args.flow:
        override = _load_flow(args.flow)
        errors = validate_graph(override)
        if errors:
            for error in errors:
                print(f"flow_timers_tick: invalid flow: {error}", file=sys.stderr)
            return 1

    timer_path = args.timers or args.checkpoints
    checkpoint_conn, timer_conn, saver = _open_tick_store(args.checkpoints, timer_path)
    compile_document = _compiler(saver, timer_conn)
    cache: dict[str, Any] = {}

    def graph_for(tenant_id: str, conversation_id: str) -> Any | None:
        """The graph of one stored conversation, or ``None`` when unknown.

        The tenant comes from the timer row, so two businesses that reuse the
        same conversation id each resume their own stored flow.
        """
        flow = binding.flow_for_conversation(
            conversation_id, tenant_id=tenant_id or None
        )
        if not isinstance(flow, dict):
            return None
        key = json.dumps(flow, sort_keys=True, ensure_ascii=False)
        graph = cache.get(key)
        if graph is None:
            graph = compile_document(flow)
            cache[key] = graph
        return graph

    graph: Any | None
    resolver: Any
    if override is not None:
        try:
            graph = compile_document(override)
        except ValueError as exc:
            print(f"flow_timers_tick: invalid flow: {exc}", file=sys.stderr)
            return 1
        resolver = None
    else:
        graph = None
        resolver = graph_for

    try:
        if not args.loop:
            tick_once(graph, timer_conn, graph_for=resolver)
            return 0
        interval = max(0.0, float(args.interval))
        while True:
            tick_once(graph, timer_conn, graph_for=resolver)
            time.sleep(interval)
    except KeyboardInterrupt:  # pragma: no cover - operator stops the loop
        return 0
    finally:
        checkpoint_conn.close()
        timer_conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
