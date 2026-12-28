"""Deployment config contract for Meta social verification.

The live verify path reads ``META_APP_ID`` and ``META_APP_SECRET`` from the API
container environment. Compose must pass both from ``.env`` into ``api``;
otherwise setting them in ``.env`` has no effect.
"""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
COMPOSE_FILES = (
    "docker-compose.yml",
    "deploy/coolify/docker-compose.yml",
)


def _api_environment(relative: str) -> dict:
    compose = yaml.safe_load((REPO_ROOT / relative).read_text(encoding="utf-8"))
    return compose["services"]["api"]["environment"]


def test_root_compose_passes_meta_app_id_and_secret_into_api() -> None:
    env = _api_environment("docker-compose.yml")
    assert env["META_APP_ID"] == "${META_APP_ID:-}"
    assert env["META_APP_SECRET"] == "${META_APP_SECRET:-}"


def test_every_compose_api_that_passes_meta_app_secret_also_passes_meta_app_id() -> None:
    for relative in COMPOSE_FILES:
        env = _api_environment(relative)
        if "META_APP_SECRET" not in env:
            continue
        assert env.get("META_APP_ID") == "${META_APP_ID:-}", relative
