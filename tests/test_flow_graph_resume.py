"""Run-1 resume proof exercised through its CLI, as CI runs it."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROOF = ROOT / "scripts" / "run1_resume_proof.py"


def small_flow() -> dict:
    return {
        "version": 2,
        "nodes": {
            "start_node": {"type": "start", "edge_order": ["e_start"]},
            "greet": {
                "type": "say",
                "message": {"mode": "literal", "text": "Halo"},
                "edge_order": ["e_greet_agent"],
            },
            "agent": {
                "type": "prompt_agent",
                "additional_prompt": "Jawab jam buka.",
                "edge_order": ["e_agent_end"],
            },
            "end_node": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e_start": {
                "source": "start_node",
                "target": "greet",
                "forward_condition": {"type": "unconditional"},
            },
            "e_greet_agent": {
                "source": "greet",
                "target": "agent",
                "forward_condition": {"type": "llm", "sentence": "Perlu agen?"},
            },
            "e_agent_end": {
                "source": "agent",
                "target": "end_node",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


def run_proof(tmp_path: Path, tag: str) -> subprocess.CompletedProcess[str]:
    flow_path = tmp_path / "flow.json"
    flow_path.write_text(json.dumps(small_flow()), encoding="utf-8")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    return subprocess.run(
        [
            sys.executable,
            str(PROOF),
            "--flow", str(flow_path),
            "--out", str(tmp_path / f"verdict-{tag}.json"),
            "--db", str(tmp_path / "checkpoints.sqlite"),
            "--resume-at", "agent",
        ],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )


def test_resume_proof_reports_identical_state_across_a_hard_exit(tmp_path):
    proc = run_proof(tmp_path, "first")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    verdict = json.loads((tmp_path / "verdict-first.json").read_text(encoding="utf-8"))
    assert verdict["identical"] is True
    assert verdict["checks"]["state_equal"] is True
    assert verdict["checks"]["visited_equal"] is True
    assert verdict["checks"]["resumed_from_killed_node"] is True
    assert verdict["checks"]["interrupt_exit_code"] == 42
    assert verdict["baseline"]["state"] == verdict["resumed"]["state"]
    assert verdict["baseline"]["visited"] == verdict["resumed"]["visited"]
    assert verdict["baseline"]["state"]["messages"] == [
        {"role": "assistant", "content": "Halo"},
        {"role": "assistant", "content": "[agent] Kami buka 09.00-17.00."},
    ]
    assert verdict["resumed"]["before_resume"]["next"] == ["agent"]


def test_resume_proof_is_isolated_when_run_twice_on_the_same_checkpoint_file(tmp_path):
    first = run_proof(tmp_path, "one")
    assert first.returncode == 0, first.stdout + first.stderr
    second = run_proof(tmp_path, "two")
    assert second.returncode == 0, second.stdout + second.stderr

    first_verdict = json.loads((tmp_path / "verdict-one.json").read_text(encoding="utf-8"))
    second_verdict = json.loads((tmp_path / "verdict-two.json").read_text(encoding="utf-8"))
    assert first_verdict["identical"] is True
    assert second_verdict["identical"] is True
    # The second invocation found the first run's rows in the file and cleared
    # them before starting, so no state leaked into the new proof.
    assert second_verdict["checks"]["pre_existing_checkpoints_cleared"] > 0
    assert second_verdict["baseline"] == first_verdict["baseline"]
    assert second_verdict["resumed"]["state"] == first_verdict["resumed"]["state"]
