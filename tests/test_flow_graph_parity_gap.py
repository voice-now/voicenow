"""Run-2c3: the parity script may report exactly one documented difference.

Run 2b left two: the dry-run wait status and the ``answer_<id>`` variable name.
Run 2c3 maps the legacy time fields onto real graph timers, so the wait step is
now a timer pause in both engines and the wait-status difference is gone. This
test pins the result so a future migration change cannot silently reopen it.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "run2b_parity.py"


def load_parity_script():
    spec = importlib.util.spec_from_file_location("run2b_parity_gap", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_parity_reports_exactly_the_documented_answer_variable_difference():
    verdict = load_parity_script().run_parity()
    assert verdict["parity"] is True
    assert verdict["identical"] is False
    assert verdict["undocumented"] == []
    assert [item["field"] for item in verdict["differences"]] == [
        "variables.answer_s2"
    ]
    difference = verdict["differences"][0]
    assert difference["legacy"] is None
    assert difference["graph"] == "Batal"
    assert difference["owner_signoff"] == "needed"
    assert difference["reason"]


def test_the_wait_status_difference_is_gone():
    verdict = load_parity_script().run_parity()
    legacy = {
        step["step"]: step["status"] for step in verdict["legacy"]["steps"]
    }
    graph = {step["step"]: step["status"] for step in verdict["graph"]["steps"]}
    assert legacy["s1"] == "skipped"
    assert graph["s1"] == "skipped"
    # No status difference at all remains between the two engines.
    assert {key: value for key, value in legacy.items() if graph.get(key) != value} == {}


def test_the_graph_side_schedules_the_wait_and_the_ask_timeout():
    verdict = load_parity_script().run_parity()
    timers = {item["node_id"]: item for item in verdict["graph"]["timers"]}
    assert timers["s1"]["reason"] == "wait"
    assert timers["s1"]["after"] == {"amount": 1, "unit": "day"}
    assert timers["s1"]["payload"]["kind"] == "wait"
    assert timers["s2"]["after"] == {"amount": 6, "unit": "hour"}
    assert timers["s2"]["payload"]["kind"] == "timeout"
