#!/usr/bin/env python3
"""Migrate stored flows and the four catalogue templates to the graph format.

Sources, in this order:

1. ``--source FILE``: a JSON fixture. It may be one document, a list of
   documents, or ``{"flows": [{"id", "kind", "document"}]}``.
2. the database (``DATABASE_URL``): every ``automations`` row (its ``live``
   and ``draft`` step-list documents) and every tenant ``agent_config.flow`` /
   ``agent_config_draft.flow`` version-1 flow.
3. the four catalogue templates (``receptionist``, ``support``, ``sales``,
   ``blank``) built from ``shared/flow-catalog.json`` for ``--vertical``
   (default ``restaurant``).

``--dry-run`` (the default) converts everything, prints the JSON of one flow
(``--flow-id``, else the first) and changes nothing. ``--apply`` refuses to
run unless ``--backup`` points at a non-empty backup file; it then stores each
graph next to the legacy document (``automations.live.graph`` or
``tenants.agent_config.flow_graph``), never overwriting ``steps``/``flow``, so
the legacy runtime keeps working while ``FLOW_ENGINE`` selects the new one.
Applying the same conversion twice is a no-op.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.flow.graph.migrate import (  # noqa: E402
    MigrationError,
    MigrationResult,
    migrate_document,
)
from src.flow.graph.validate import validate_graph  # noqa: E402
from src.flow.schema import TEMPLATES, build_flow  # noqa: E402

_SAFE = re.compile(r"[^A-Za-z0-9_.-]+")


@dataclass
class WorkItem:
    id: str
    kind: str
    document: dict[str, Any]
    target: dict[str, Any] = field(default_factory=dict)
    existing_graph: dict[str, Any] | None = None


@dataclass
class Outcome:
    item: WorkItem
    result: MigrationResult
    existing_graph: dict[str, Any] | None = None
    error: str = ""

    @property
    def unchanged(self) -> bool:
        return self.existing_graph == self.result.document


def _load_source(path: str) -> list[WorkItem]:
    with open(path, encoding="utf-8") as handle:
        raw = json.load(handle)
    if isinstance(raw, dict) and isinstance(raw.get("flows"), list):
        rows = raw["flows"]
    elif isinstance(raw, list):
        rows = raw
    else:
        rows = [raw]
    items: list[WorkItem] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise SystemExit(f"source[{index}] must be an object")
        if isinstance(row.get("document"), dict):
            document = row["document"]
            flow_id = str(row.get("id") or f"source_{index + 1}")
            kind = str(row.get("kind") or "")
        else:
            document = row
            flow_id = str(row.get("id") or row.get("name") or f"source_{index + 1}")
            kind = ""
        items.append(WorkItem(id=flow_id, kind=kind, document=document))
    return items


def _template_items(vertical: str) -> list[WorkItem]:
    items: list[WorkItem] = []
    for template in TEMPLATES:
        flow = build_flow(template, vertical)
        items.append(
            WorkItem(
                id=f"template:{template}",
                kind="agent",
                document=flow,
                target={
                    "kind": "template",
                    "template": template,
                    "vertical": vertical,
                },
            )
        )
    return items


def _db_items(database_url: str) -> list[WorkItem]:
    import psycopg

    items: list[WorkItem] = []
    with psycopg.connect(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "select id, tenant_id, template_id, live, draft from automations order by created_at"
            )
            for row_id, tenant_id, template_id, live, draft in cur.fetchall():
                for column, document in (("live", live), ("draft", draft)):
                    if not isinstance(document, dict) or not document.get("steps"):
                        continue
                    items.append(
                        WorkItem(
                            id=f"automation:{row_id}:{column}",
                            kind="automation",
                            document=document,
                            target={
                                "kind": "automation",
                                "table": "automations",
                                "row_id": str(row_id),
                                "tenant_id": str(tenant_id),
                                "template_id": template_id,
                                "column": column,
                            },
                        )
                    )
            cur.execute("select id, agent_config, agent_config_draft from tenants")
            for tenant_id, published, draft in cur.fetchall():
                for key, config in (
                    ("agent_config", published),
                    ("agent_config_draft", draft),
                ):
                    if not isinstance(config, dict):
                        continue
                    flow = config.get("flow")
                    if not isinstance(flow, dict):
                        continue
                    items.append(
                        WorkItem(
                            id=f"tenant:{tenant_id}:{key}",
                            kind="agent",
                            document=flow,
                            existing_graph=(
                                config.get("flow_graph")
                                if isinstance(config.get("flow_graph"), dict)
                                else None
                            ),
                            target={
                                "kind": "tenant",
                                "table": "tenants",
                                "row_id": str(tenant_id),
                                "column": key,
                            },
                        )
                    )
    return items


def _existing_graph(item: WorkItem) -> dict[str, Any] | None:
    if isinstance(item.existing_graph, dict):
        return item.existing_graph
    document = item.document
    graph = document.get("graph")
    if isinstance(graph, dict):
        return graph
    graph = document.get("flow_graph")
    return graph if isinstance(graph, dict) else None


def _convert(items: list[WorkItem]) -> list[Outcome]:
    outcomes: list[Outcome] = []
    # One clock for the whole run: an absolute ``wait.at`` is converted to a
    # relative timer against this instant, and a past one is reported.
    now = datetime.now(timezone.utc)
    for item in items:
        existing = _existing_graph(item)
        try:
            result = migrate_document(item.document, item.kind, now=now)
            errors = validate_graph(result.document)
            if errors:
                outcomes.append(
                    Outcome(item=item, result=result, existing_graph=existing,
                            error="; ".join(errors))
                )
                continue
            outcomes.append(
                Outcome(item=item, result=result, existing_graph=existing)
            )
        except (MigrationError, ValueError, TypeError) as exc:
            outcomes.append(
                Outcome(
                    item=item,
                    result=MigrationResult(document={}, source_kind=item.kind),
                    existing_graph=existing,
                    error=f"{type(exc).__name__}: {exc}",
                )
            )
    return outcomes


def _report(outcomes: list[Outcome]) -> dict[str, Any]:
    flows = []
    decisions = []
    for outcome in outcomes:
        item = outcome.item
        entry = {
            "flow": item.id,
            "kind": outcome.result.source_kind or item.kind,
            "already_graph": outcome.result.already_graph,
            "nodes": len(outcome.result.document.get("nodes") or {}),
            "edges": len(outcome.result.document.get("edges") or {}),
            "unchanged": outcome.unchanged,
        }
        if outcome.error:
            entry["error"] = outcome.error
        flows.append(entry)
        for decision in outcome.result.decisions:
            decisions.append({"flow": item.id, **decision})
    return {"flows": flows, "needs_human_decision": decisions}


def _choose(outcomes: list[Outcome], flow_id: str) -> Outcome | None:
    if flow_id:
        return next((o for o in outcomes if o.item.id == flow_id), None)
    return outcomes[0] if outcomes else None


def _check_backup(path: str | None) -> Path:
    if not path:
        raise SystemExit(
            "refusing to apply: no database backup was given. Pass --backup "
            "with an existing, non-empty backup file."
        )
    backup = Path(path)
    if not backup.is_file() or backup.stat().st_size == 0:
        raise SystemExit(
            f"refusing to apply: backup {str(backup)!r} does not exist or is empty."
        )
    return backup


def _write_json(path: Path, document: dict[str, Any]) -> bool:
    """Write the document; return False when an identical file already exists."""
    text = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    if path.is_file() and path.read_text(encoding="utf-8") == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return True


def _safe_name(flow_id: str) -> str:
    return _SAFE.sub("_", flow_id).strip("_") or "flow"


def _apply_files(outcomes: list[Outcome], out_dir: Path) -> dict[str, Any]:
    written: list[str] = []
    skipped: list[str] = []
    for outcome in outcomes:
        if outcome.error or outcome.result.already_graph:
            skipped.append(outcome.item.id)
            continue
        path = out_dir / f"{_safe_name(outcome.item.id)}.json"
        changed = _write_json(path, outcome.result.document)
        (written if changed else skipped).append(outcome.item.id)
    return {"written": written, "skipped": skipped, "out_dir": str(out_dir)}


def _apply_database(outcomes: list[Outcome], database_url: str,
                    out_dir: Path) -> dict[str, Any]:
    import psycopg

    applied: list[str] = []
    skipped: list[str] = []
    template_outcomes = [o for o in outcomes if o.item.target.get("kind") == "template"]
    file_result = _apply_files(template_outcomes, out_dir / "templates")

    with psycopg.connect(database_url) as conn:
        with conn.cursor() as cur:
            for outcome in outcomes:
                target = outcome.item.target
                if outcome.error or outcome.result.already_graph or outcome.unchanged:
                    skipped.append(outcome.item.id)
                    continue
                if target.get("kind") == "automation":
                    cur.execute(
                        f"update automations set {target['column']} = jsonb_set("
                        f"coalesce({target['column']}, '{{}}'::jsonb), "
                        "'{graph}', %s::jsonb, true) "
                        "where id = %s",
                        (
                            json.dumps(outcome.result.document, ensure_ascii=False),
                            target["row_id"],
                        ),
                    )
                    applied.append(outcome.item.id)
                elif target.get("kind") == "tenant":
                    cur.execute(
                        f"update tenants set {target['column']} = jsonb_set("
                        f"coalesce({target['column']}, '{{}}'::jsonb), "
                        "'{flow_graph}', %s::jsonb, true) "
                        "where id = %s",
                        (
                            json.dumps(outcome.result.document, ensure_ascii=False),
                            target["row_id"],
                        ),
                    )
                    applied.append(outcome.item.id)
                else:
                    skipped.append(outcome.item.id)
    return {"applied": applied, "skipped": skipped, **file_result}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true",
                      help="convert and print one flow; change nothing (default)")
    mode.add_argument("--apply", action="store_true",
                      help="write the converted graphs (requires --backup)")
    parser.add_argument("--source", default=None,
                        help="JSON fixture instead of the database")
    parser.add_argument("--flow-id", default="",
                        help="flow whose converted JSON is printed by --dry-run")
    parser.add_argument("--vertical", default="restaurant",
                        help="business vertical used to expand the four catalogue "
                             "templates (default: %(default)s)")
    parser.add_argument("--backup", default=None,
                        help="existing, non-empty database backup file; required by --apply")
    parser.add_argument("--out-dir", default=None,
                        help="directory for file/template output (default artifacts/flow-migration)")
    parser.add_argument("--report", default=None,
                        help="write the JSON report to this path as well")
    args = parser.parse_args(argv)

    if args.apply:
        _check_backup(args.backup)

    database_url = os.environ.get("DATABASE_URL", "").strip()
    items: list[WorkItem] = []
    if args.source:
        items.extend(_load_source(args.source))
    elif database_url:
        try:
            items.extend(_db_items(database_url))
        except Exception as exc:  # connection or query failure is a refusal
            print(
                f"could not read stored flows from the database: {type(exc).__name__}: {exc}",
                file=sys.stderr,
            )
            return 2
    items.extend(_template_items(args.vertical))

    outcomes = _convert(items)
    report = _report(outcomes)
    report["mode"] = "apply" if args.apply else "dry-run"
    report["backup"] = args.backup if args.apply else None

    failed = [o for o in outcomes if o.error]
    if failed and args.apply:
        print(
            "refusing to apply: "
            + "; ".join(f"{o.item.id}: {o.error}" for o in failed),
            file=sys.stderr,
        )
        return 1

    if args.apply:
        out_dir = Path(args.out_dir or "artifacts/flow-migration")
        if database_url and not args.source:
            report.update(_apply_database(outcomes, database_url, out_dir))
        else:
            if not args.out_dir:
                print(
                    "refusing to apply a file source without --out-dir: no "
                    "database target is configured",
                    file=sys.stderr,
                )
                return 2
            report.update(_apply_files(outcomes, out_dir))
        report["out_dir"] = str(out_dir)
    else:
        chosen = _choose(outcomes, args.flow_id)
        if chosen is None:
            print(f"no flow matched --flow-id {args.flow_id!r}", file=sys.stderr)
            return 2
        report["converted"] = {
            "flow": chosen.item.id,
            "document": chosen.result.document,
        }

    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        path = Path(args.report)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
