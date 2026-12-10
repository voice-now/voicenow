"""The migration CLI: dry-run output, backup guard and idempotent apply."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from src.flow.graph import validate_graph

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "migrate_flows_to_graph.py"

SOURCE = {
    "flows": [
        {
            "id": "fixture-automation",
            "kind": "automation",
            "document": {
                "name": "Fixture",
                "trigger": {"type": "request_new"},
                "steps": [
                    {"id": "s1", "type": "message", "text": "Halo {nama}"},
                    {
                        "id": "s2",
                        "type": "branch",
                        "var": "status",
                        "op": "eq",
                        "value": "baru",
                        "yes": [{"id": "s3", "type": "notify", "text": "Baru: {nama}"}],
                        "no": [],
                    },
                    {"id": "s4", "type": "webhook", "url": "https://example.com/hook"},
                ],
            },
        }
    ]
}


def run(*args: str) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        "PYTHONPATH": str(ROOT)
        + (os.pathsep + os.environ["PYTHONPATH"] if os.environ.get("PYTHONPATH") else ""),
    }
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def write_source(tmp_path: Path) -> Path:
    path = tmp_path / "source.json"
    path.write_text(json.dumps(SOURCE), encoding="utf-8")
    return path


def test_dry_run_prints_one_converted_flow_and_writes_nothing(tmp_path):
    source = write_source(tmp_path)
    proc = run("--dry-run", "--source", str(source), "--flow-id", "fixture-automation")
    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    assert report["mode"] == "dry-run"
    assert report["converted"]["flow"] == "fixture-automation"
    document = report["converted"]["document"]
    assert document["version"] == 2
    assert validate_graph(document) == []
    assert document["nodes"]["s1"]["x-legacy-step"] == 0
    assert list(tmp_path.iterdir()) == [source]
    flows = {entry["flow"] for entry in report["flows"]}
    assert {
        "template:receptionist",
        "template:support",
        "template:sales",
        "template:blank",
    } <= flows
    assert report["needs_human_decision"]


def test_apply_refuses_without_a_backup_file(tmp_path):
    source = write_source(tmp_path)
    proc = run("--apply", "--source", str(source), "--out-dir", str(tmp_path / "out"))
    assert proc.returncode != 0
    assert "refusing to apply" in proc.stderr
    assert not (tmp_path / "out").exists()

    empty = tmp_path / "empty.backup"
    empty.write_bytes(b"")
    proc = run(
        "--apply", "--source", str(source),
        "--out-dir", str(tmp_path / "out"), "--backup", str(empty),
    )
    assert proc.returncode != 0
    assert "empty" in proc.stderr


def test_apply_is_idempotent_with_a_real_backup_file(tmp_path):
    source = write_source(tmp_path)
    backup = tmp_path / "backup.dump"
    backup.write_bytes(b"PGDMP fixture")
    out = tmp_path / "out"
    first = run(
        "--apply", "--source", str(source), "--out-dir", str(out),
        "--backup", str(backup),
    )
    assert first.returncode == 0, first.stderr
    first_report = json.loads(first.stdout)
    assert "fixture-automation" in first_report["written"]
    second = run(
        "--apply", "--source", str(source), "--out-dir", str(out),
        "--backup", str(backup),
    )
    assert second.returncode == 0, second.stderr
    second_report = json.loads(second.stdout)
    assert second_report["written"] == []
    assert "fixture-automation" in second_report["skipped"]
    on_disk = json.loads((out / "fixture-automation.json").read_text(encoding="utf-8"))
    assert validate_graph(on_disk) == []


def test_an_already_migrated_document_is_not_converted_again(tmp_path):
    source = write_source(tmp_path)
    first = run("--dry-run", "--source", str(source), "--flow-id", "fixture-automation")
    graph = json.loads(first.stdout)["converted"]["document"]
    again = tmp_path / "graph.json"
    again.write_text(json.dumps({"id": "already", "document": graph}), encoding="utf-8")
    proc = run("--dry-run", "--source", str(again), "--flow-id", "already")
    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    assert report["converted"]["document"] == graph
    assert report["flows"][0]["already_graph"] is True
