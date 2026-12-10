#!/usr/bin/env python3
"""Run-2b/2c3 parity: the receptionist conversation on the step runtime and the graph.

Fixture: the ``reminder`` automation that the ``receptionist`` agent template
installs (``shared/flow-catalog.json``). It is the conversation-shaped step
list in that template - a wait, an ``ask`` with a yes/no branch and a
``notify`` - so one fixed scripted answer exercises the step runtime and the
converted graph on the same document.

The legacy side is ``src.automation.engine.AutomationEngine`` in dry-run mode
(no network, no guards); the new side is ``compile_graph`` on
``migrate_steps_document``'s output. Both dump the sequence of
``(step/node id, action, status)``, the message texts and the variables they
write. Differences are printed field by field.

Both sides are dry runs, so neither waits in real time: the graph's ``wait``
node schedules its timer and pauses, the harness resumes it at once (with no
customer message), and the reported status is ``skipped`` - exactly what the
step runtime's dry run reports for the same step. A real wait is covered by the
timer tests, not by this parity harness.

A difference is accepted only when it appears in :data:`DOCUMENTED` with a
reason and ``owner_signoff: "needed"``; anything else makes the exit code 1.

Usage:
    python scripts/run2b_parity.py --out artifacts/run2b_parity.json
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from langgraph.checkpoint.memory import MemorySaver  # noqa: E402
from langgraph.types import Command  # noqa: E402

from src.automation.engine import (  # noqa: E402
    AutomationEngine,
    Context,
    DryRunTransport,
)
from src.automation.version import from_template  # noqa: E402
from src.flow.graph import BASE_PROMPT, compile_graph  # noqa: E402
from src.flow.graph.compile import _fill  # noqa: E402
from src.flow.graph.migrate import migrate_steps_document  # noqa: E402
from src.flow.graph.timers import WAIT_KIND  # noqa: E402

NOW = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)

#: The fixed scripted conversation. ``s2`` is the reminder's ask step; the
#: catalogue's own options are "Tetap datang" and "Batal".
ANSWERS = {"s2": "Batal"}
INITIAL_VARIABLES = {
    "bisnis": "Warung Sari",
    "nama": "Budi",
    "kebutuhan": "reservasi meja",
    "tanggal": "besok",
    "jam": "19:00",
}

#: Differences that are expected and need an owner sign-off before the graph
#: becomes the default engine. Keyed by the reported field path.
DOCUMENTED: dict[str, dict[str, str]] = {
    "variables.answer_s2": {
        "reason": (
            "the graph records the ask answer under variables['answer_<node id>'] "
            "for its answered edge, while the step runtime only writes "
            "variables['jawaban']; run 2c1 captures both from the customer's message"
        ),
        "owner_signoff": "needed",
    },
}


def _stable_ids(steps: list[dict[str, Any]], counter: list[int]) -> list[dict[str, Any]]:
    """The catalogue gives template steps random ids; parity needs stable ones."""
    out: list[dict[str, Any]] = []
    for step in steps:
        counter[0] += 1
        item = dict(step)
        item["id"] = f"s{counter[0]}"
        for lane in ("yes", "no"):
            if isinstance(item.get(lane), list):
                item[lane] = _stable_ids(item[lane], counter)
        out.append(item)
    return out


def receptionist_fixture() -> tuple[dict[str, Any], str]:
    """The receptionist template's reminder automation with stable ids."""
    version = from_template("reminder")
    version["name"] = "receptionist reminder (parity fixture)"
    version["steps"] = _stable_ids(version["steps"], [0])
    return version, "template:receptionist/reminder"


def _legacy_sequence(version: dict[str, Any]) -> dict[str, Any]:
    transport = DryRunTransport()
    engine = AutomationEngine(
        transport,
        now=NOW,
        dry_run=True,
        answers=dict(ANSWERS),
        tz=timezone.utc,
    )
    context = Context(
        variables=dict(INITIAL_VARIABLES),
        request_id="req-parity",
        recipient="628000000000",
        request_when=NOW,
        hours_open=True,
    )
    result = engine.run(version, context)
    steps = [
        {"step": step.id, "action": step.type, "status": step.status, "text": step.text}
        for step in result.steps
    ]
    spoken = {"message", "ask", "notify"}
    return {
        "steps": steps,
        "texts": [
            step["text"]
            for step in steps
            if step["action"] in spoken and step["text"]
        ],
        "variables": dict(context.variables),
        "status": result.status,
        "transport": transport.calls,
    }


def _graph_sequence(version: dict[str, Any], migration: Any) -> dict[str, Any]:
    document = migration.document
    variables = dict(INITIAL_VARIABLES)
    notified: list[dict[str, Any]] = []

    def fake_llm(messages: list[dict[str, Any]], text: str) -> bool | str:
        for node in document["nodes"].values():
            if node.get("type") != "prompt_agent":
                continue
            additional = node.get("additional_prompt") or ""
            prompt = f"{BASE_PROMPT}\n\n{additional}" if additional else BASE_PROMPT
            if text == prompt:
                return _fill(additional, variables)
        return True

    def ok_tool(**kwargs: Any) -> dict[str, Any]:
        return {"ok": True, **kwargs}

    def team_notifier(payload: dict[str, Any]) -> None:
        notified.append(dict(payload))

    scheduled: list[dict[str, Any]] = []

    def record_timer(request: dict[str, Any]) -> None:
        scheduled.append(dict(request))

    graph = compile_graph(
        document,
        llm=fake_llm,
        tools={"webhook": ok_tool, "run_automation": ok_tool},
        notifier=team_notifier,
        checkpointer=MemorySaver(),
        timer=record_timer,
    )
    config = {"configurable": {"thread_id": "run2b-parity"}}
    final = graph.invoke(
        {
            # The scripted customer answer is the incoming message, so the
            # converter's capture fields (not a pre-set variable) read it.
            "messages": [{"role": "user", "content": ANSWERS["s2"]}],
            "node_id": "",
            "variables": dict(variables),
            "conversation_id": "run2b-parity",
        },
        config,
        durability="sync",
    )
    # The dry run never waits: resume each paused wait immediately with a
    # neutral payload (not the timer's ``timed_out``, no customer message) and
    # remember that the step was skipped. ``Command(resume=None)`` is not
    # accepted by this LangGraph version, so the payload is an empty marker.
    paused_waits: list[str] = []
    while True:
        pending = _pending_wait(final)
        if pending is None:
            break
        paused_waits.append(pending)
        final = graph.invoke(
            Command(resume={"continued": True}), config, durability="sync"
        )

    node_order: list[str] = []
    for snapshot in graph.get_state_history(config):
        node_id = str((snapshot.values or {}).get("node_id") or "")
        if node_id and (not node_order or node_order[-1] != node_id):
            node_order.append(node_id)
    node_order.reverse()

    steps = []
    for node_id in node_order:
        node = document["nodes"].get(node_id) or {}
        if "x-legacy-step" not in node:
            continue
        steps.append(
            {
                "step": node_id,
                "action": str(node.get("x-legacy-type") or node.get("type") or ""),
                "status": "skipped" if node_id in paused_waits else "done",
                "index": node["x-legacy-step"],
            }
        )
    steps.sort(key=lambda item: item["index"])
    messages = [
        str(message.get("content") or "")
        for message in final.get("messages") or []
        if message.get("role") == "assistant" and str(message.get("content") or "")
    ]
    # Both lanes put their text on different streams now: customer messages in
    # ``messages``, team notifications in the injected notifier. Rebuild the
    # spoken order from the node order so it can be compared with the legacy
    # engine's single ``texts`` list.
    team_texts = {item["node_id"]: item["text"] for item in notified}
    pending = iter(messages)
    texts: list[str] = []
    for node_id in node_order:
        node = document["nodes"].get(node_id) or {}
        node_type = node.get("type")
        if node_type == "say":
            if node.get("channel") == "team":
                if node_id in team_texts:
                    texts.append(team_texts[node_id])
            elif str((node.get("message") or {}).get("text") or ""):
                texts.append(next(pending))
        elif node_type == "prompt_agent" and str(node.get("additional_prompt") or ""):
            texts.append(next(pending))
    return {
        "steps": steps,
        "texts": texts,
        "variables": dict(final.get("variables") or {}),
        "status": str(final.get("node_id") or ""),
        "messages": list(final.get("messages") or []),
        "timers": scheduled,
    }


def _pending_wait(result: dict[str, Any]) -> str | None:
    """The node id of a paused ``wait`` in a graph result, or ``None``."""
    for item in result.get("__interrupt__") or ():
        value = getattr(item, "value", None)
        if isinstance(value, dict) and value.get("kind") == WAIT_KIND:
            return str(value.get("node_id") or "")
    return None


def compare(legacy: dict[str, Any], graph: dict[str, Any]) -> dict[str, Any]:
    differences: list[dict[str, Any]] = []
    undocumented: list[dict[str, Any]] = []
    legacy_steps, graph_steps = legacy["steps"], graph["steps"]
    if len(legacy_steps) != len(graph_steps):
        item = {
            "field": "steps.length",
            "legacy": len(legacy_steps),
            "graph": len(graph_steps),
        }
        differences.append(item)
        undocumented.append(item)
    for index, (left, right) in enumerate(zip(legacy_steps, graph_steps)):
        for field in ("step", "action"):
            if left[field] != right[field]:
                item = {
                    "field": f"steps[{index}].{field}",
                    "legacy": left[field],
                    "graph": right[field],
                }
                differences.append(item)
                undocumented.append(item)
        if left["status"] != right["status"]:
            action = left["action"]
            documented = DOCUMENTED.get(f"{action}.status")
            item = {
                "field": f"steps[{index}].status",
                "legacy": left["status"],
                "graph": right["status"],
            }
            if documented:
                item.update(documented)
            else:
                undocumented.append(item)
            differences.append(item)

    if legacy["texts"] != graph["texts"]:
        item = {
            "field": "texts",
            "legacy": legacy["texts"],
            "graph": graph["texts"],
        }
        differences.append(item)
        undocumented.append(item)

    keys = sorted(set(legacy["variables"]) | set(graph["variables"]))
    for key in keys:
        if legacy["variables"].get(key) == graph["variables"].get(key):
            continue
        item = {
            "field": f"variables.{key}",
            "legacy": legacy["variables"].get(key),
            "graph": graph["variables"].get(key),
        }
        documented = DOCUMENTED.get(f"variables.{key}")
        if documented:
            item.update(documented)
        else:
            undocumented.append(item)
        differences.append(item)

    return {
        "identical": not differences,
        "differences": differences,
        "undocumented": undocumented,
        "verdict": (
            "identical"
            if not differences
            else "documented-differences"
            if not undocumented
            else "mismatch"
        ),
    }


def run_parity() -> dict[str, Any]:
    version, flow_id = receptionist_fixture()
    migration = migrate_steps_document(version)
    legacy = _legacy_sequence(version)
    graph = _graph_sequence(version, migration)
    verdict = compare(legacy, graph)
    return {
        "flow": flow_id,
        "engine_legacy": "src.automation.engine (dry run)",
        "engine_graph": "src.flow.graph.compile (langgraph)",
        "parity": verdict["verdict"] != "mismatch",
        **verdict,
        "legacy": legacy,
        "graph": graph,
        "needs_human_decision": migration.decisions,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="artifacts/run2b_parity.json",
                        help="verdict JSON path (default: %(default)s)")
    args = parser.parse_args(argv)
    verdict = run_parity()
    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(verdict, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    print(json.dumps(verdict, ensure_ascii=False, indent=2))
    return 0 if verdict["parity"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
