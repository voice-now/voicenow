"""Run-2b parity fixture: receptionist reminder on both engines."""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "run2b_parity.py"


def load_parity_script():
    spec = importlib.util.spec_from_file_location("run2b_parity", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_receptionist_reminder_parity_has_no_undocumented_difference():
    module = load_parity_script()
    verdict = module.run_parity()
    assert verdict["parity"] is True, verdict
    assert verdict["verdict"] in ("identical", "documented-differences")
    assert verdict["undocumented"] == []
    # Every accepted difference carries a reason and an owner sign-off flag.
    for difference in verdict["differences"]:
        assert difference.get("reason"), difference
        assert difference.get("owner_signoff") == "needed", difference


def test_the_two_engines_return_the_same_step_order_and_texts():
    module = load_parity_script()
    verdict = module.run_parity()
    legacy = verdict["legacy"]
    graph = verdict["graph"]
    assert [step["step"] for step in legacy["steps"]] == [
        step["step"] for step in graph["steps"]
    ]
    assert [step["action"] for step in legacy["steps"]] == [
        step["action"] for step in graph["steps"]
    ]
    assert legacy["texts"] == graph["texts"]
