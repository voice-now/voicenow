"""Run-2c4 S3 guards: the Postgres proof can never point at production.

The proof itself needs a live local Postgres and is run as a script (see
``scripts/run2c4_postgres_resume_proof.py``); these tests only pin the safety
checks that run before any connection is opened, so no database is touched.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_proof():
    spec = importlib.util.spec_from_file_location(
        "run2c4_postgres_resume_proof",
        ROOT / "scripts" / "run2c4_postgres_resume_proof.py",
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def read_verdict(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_a_non_local_dsn_is_refused_before_connecting(tmp_path):
    out = tmp_path / "verdict.json"
    code = load_proof().main(
        ["--dsn", "postgresql://user:pass@db.production.example:5432/app", "--out", str(out)]
    )

    assert code == 1
    verdict = read_verdict(out)
    assert verdict["identical"] is False
    assert "refusing non-local Postgres host" in verdict["error"]


def test_the_resume_node_must_be_a_prompt_agent(tmp_path):
    out = tmp_path / "verdict.json"
    code = load_proof().main(["--resume-at", "end_node", "--out", str(out)])

    assert code == 1
    verdict = read_verdict(out)
    assert verdict["identical"] is False
    assert "--resume-at" in verdict["errors"][0]
