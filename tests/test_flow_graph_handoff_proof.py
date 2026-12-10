"""Run-2b handoff proof exercised through its CLI, as CI runs it."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROOF = ROOT / "scripts" / "run2b_handoff_proof.py"


def test_the_handoff_survives_a_process_restart(tmp_path):
    out = tmp_path / "handoff.json"
    env = {
        **os.environ,
        "PYTHONPATH": str(ROOT)
        + (os.pathsep + os.environ["PYTHONPATH"] if os.environ.get("PYTHONPATH") else ""),
    }
    proc = subprocess.run(
        [sys.executable, str(PROOF), "--out", str(out)],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    verdict = json.loads(out.read_text(encoding="utf-8"))
    assert verdict["identical"] is True
    checks = verdict["checks"]
    assert checks["state_equal"] is True
    assert checks["visited_equal"] is True
    assert checks["stopped_at_handoff"] is True
    assert checks["same_decision_is_idempotent"] is True
    assert checks["different_decision_refused"] is True
    assert checks["baseline_pid"] != checks["resume_pid"]
    assert checks["stop_exit_code"] == 43
