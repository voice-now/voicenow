"""Expression conditions on edges, edge_order, and the resume proof."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from src.flow.graph import compile_graph

ROOT = Path(__file__).resolve().parents[1]
PROOF = ROOT / "scripts" / "run1_resume_proof.py"


def branch_flow(order: list[str], conditions: dict[str, dict]) -> dict:
    return {
        "version": 2,
        "nodes": {
            "start_node": {"type": "start", "edge_order": ["e_start"]},
            "branch": {
                "type": "say",
                "message": {"mode": "literal", "text": "Halo"},
                "edge_order": order,
            },
            "end_a": {"type": "end", "outcome": "success"},
            "end_b": {"type": "end", "outcome": "success"},
        },
        "edges": {
            "e_start": {
                "source": "start_node",
                "target": "branch",
                "forward_condition": {"type": "unconditional"},
            },
            "e_a": {
                "source": "branch",
                "target": "end_a",
                "forward_condition": {
                    "type": "expression",
                    "expr": conditions["e_a"],
                },
            },
            "e_b": {
                "source": "branch",
                "target": "end_b",
                "forward_condition": {
                    "type": "expression",
                    "expr": conditions["e_b"],
                },
            },
        },
    }


def invoke(flow: dict, variables: dict | None = None) -> dict:
    graph = compile_graph(
        flow, llm=lambda messages, text: pytest.fail("expression edges are model-free")
    )
    return graph.invoke(
        {"messages": [], "node_id": "", "variables": variables or {}}
    )


def test_first_satisfied_expression_edge_wins_in_edge_order():
    conditions = {"e_a": {"eq": [1, 1]}, "e_b": {"eq": [2, 2]}}
    assert invoke(branch_flow(["e_a", "e_b"], conditions))["node_id"] == "end_a"
    assert invoke(branch_flow(["e_b", "e_a"], conditions))["node_id"] == "end_b"


def test_expression_branch_reads_variables():
    conditions = {
        "e_a": {"eq": [{"$var": "tier"}, "gold"]},
        "e_b": {"eq": [{"$var": "tier"}, "silver"]},
    }
    assert invoke(branch_flow(["e_a", "e_b"], conditions), {"tier": "gold"})[
        "node_id"
    ] == "end_a"
    assert invoke(branch_flow(["e_a", "e_b"], conditions), {"tier": "silver"})[
        "node_id"
    ] == "end_b"


def test_no_matching_expression_edge_records_no_edge_matched_and_does_not_crash():
    conditions = {
        "e_a": {"eq": [{"$var": "tier"}, "gold"]},
        "e_b": {"eq": [{"$var": "tier"}, "platinum"]},
    }
    final = invoke(branch_flow(["e_a", "e_b"], conditions), {"tier": "silver"})
    assert final["node_id"] == "branch"
    assert final["stop_reason"] == "no_edge_matched"
    assert final["messages"] == [{"role": "assistant", "content": "Halo"}]


def test_runtime_expression_error_is_a_false_edge_not_a_crash():
    conditions = {
        "e_a": {"div": [1, {"$var": "zero"}]},
        "e_b": {"eq": [{"$var": "tier"}, "silver"]},
    }
    final = invoke(branch_flow(["e_a", "e_b"], conditions), {"zero": 0, "tier": "silver"})
    assert final["node_id"] == "end_b"
    assert "stop_reason" not in final


def resume_flow_with_expression_branch() -> dict:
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
                # Always true with the proof's empty initial variables.
                "forward_condition": {
                    "type": "expression",
                    "expr": {"eq": [{"add": [1, 1]}, 2]},
                },
            },
            "e_agent_end": {
                "source": "agent",
                "target": "end_node",
                "forward_condition": {"type": "unconditional"},
            },
        },
    }


def test_run1_resume_proof_still_passes_with_an_expression_branch(tmp_path):
    flow_path = tmp_path / "flow.json"
    flow_path.write_text(
        json.dumps(resume_flow_with_expression_branch()), encoding="utf-8"
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    proc = subprocess.run(
        [
            sys.executable,
            str(PROOF),
            "--flow",
            str(flow_path),
            "--out",
            str(tmp_path / "verdict.json"),
            "--db",
            str(tmp_path / "checkpoints.sqlite"),
            "--resume-at",
            "agent",
        ],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    verdict = json.loads((tmp_path / "verdict.json").read_text(encoding="utf-8"))
    assert verdict["identical"] is True
    assert verdict["checks"]["state_equal"] is True
    assert verdict["checks"]["visited_equal"] is True
    assert verdict["checks"]["resumed_from_killed_node"] is True
