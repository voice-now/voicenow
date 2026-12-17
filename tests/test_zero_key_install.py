"""Contract tests for the documented zero-key install.

`cp .env.example .env && docker compose --profile local up` is the front door of
the project. These tests pin the parts that used to need undocumented
hand-fixes:

* the API provider defaults point at the offline containers;
* the local model is pulled without a manual step;
* the optional services publish configurable, non-conflicting host ports;
* the instance `data/` directory reaches the API container;
* migrations are applied once through a ledger;
* the self-hosted core has no WhatsApp/AI Inbox consent gate or record.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
COMPOSE = REPO_ROOT / "docker-compose.yml"
LOCAL_COMPOSE = REPO_ROOT / "compose.local.yml"
DB_INIT = REPO_ROOT / "docker" / "db-init.sh"
ENTRYPOINT = REPO_ROOT / "docker" / "api-entrypoint.sh"


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _interpolation_default(expression: str) -> str:
    """Value of a `${NAME:-default}` expression."""
    match = re.fullmatch(r"\$\{[A-Z0-9_]+:-(.*)\}", expression)
    assert match, f"not a defaulted expression: {expression!r}"
    return match.group(1)


# ---------------------------------------------------------------------------
# Defect 1 — the local profile points the API at its own services
# ---------------------------------------------------------------------------
def test_api_provider_defaults_target_the_offline_services() -> None:
    env = _load(COMPOSE)["services"]["api"]["environment"]

    assert _interpolation_default(env["LLM_BASE_URL"]) == "http://ollama:11434/v1"
    assert _interpolation_default(env["LLM_API_KEY"]) == "ollama"
    assert _interpolation_default(env["LLM_MODEL"]) == "llama3.2"
    assert _interpolation_default(env["STT_BASE_URL"]) == "http://stt:8080/v1"
    assert _interpolation_default(env["TTS_BASE_URL"]) == "http://tts:8880/v1"


def test_dotenv_example_does_not_override_the_local_model_back_to_empty() -> None:
    values: dict[str, str] = {}
    for line in (REPO_ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    # Empty here means "use the Compose default", which is the offline service.
    assert values["LLM_BASE_URL"] == ""
    assert values["LLM_MODEL"] == ""


# ---------------------------------------------------------------------------
# Defect 2 — the local model gets a realistic read budget and is pulled
# ---------------------------------------------------------------------------
def test_local_profile_read_timeout_fits_a_cold_cpu_model() -> None:
    env = _load(COMPOSE)["services"]["api"]["environment"]
    assert int(_interpolation_default(env["LLM_READ_TIMEOUT_S"])) >= 180

    # .env.example wins over the Compose default after `cp`, so it must agree.
    env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    match = re.search(r"^LLM_READ_TIMEOUT_S=(\d+)$", env_example, re.MULTILINE)
    assert match and int(match.group(1)) >= 180


def test_compose_passes_meta_graph_base_url_to_the_api() -> None:
    env = _load(COMPOSE)["services"]["api"]["environment"]
    assert _interpolation_default(env["META_GRAPH_BASE_URL"]) == ""


def test_local_profile_pulls_the_default_model() -> None:
    services = _load(LOCAL_COMPOSE)["services"]
    pull = services["ollama-pull"]
    api_env = _load(COMPOSE)["services"]["api"]["environment"]
    default_model = _interpolation_default(api_env["LLM_MODEL"])

    assert pull["profiles"] == ["local"]
    assert pull["restart"] == "no"
    assert pull["depends_on"] == {"ollama": {"condition": "service_healthy"}}
    assert pull["environment"]["OLLAMA_MODEL"] == f"${{LLM_MODEL:-{default_model}}}"
    command = pull["command"]
    assert isinstance(command, list) and "ollama pull" in command[0]
    # The pull talks to the ollama container, not a second local server.
    assert pull["environment"]["OLLAMA_HOST"] == "http://ollama:11434"


# ---------------------------------------------------------------------------
# Defect 3 — optional host ports are configurable and cannot abort the stack
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("service", "variable", "host_range", "container_port"),
    [
        ("ollama", "OLLAMA_PORT", "11434-11443", "11434"),
        ("stt", "STT_PORT", "8090-8099", "8080"),
        ("tts", "TTS_PORT", "8880-8889", "8880"),
    ],
)
def test_optional_service_ports_are_configurable_ranges(
    service: str, variable: str, host_range: str, container_port: str
) -> None:
    ports = _load(LOCAL_COMPOSE)["services"][service]["ports"]
    assert ports == [f"127.0.0.1:${{{variable}:-{host_range}}}:{container_port}"]


def test_no_optional_service_hardcodes_host_port_8080() -> None:
    text = LOCAL_COMPOSE.read_text(encoding="utf-8")
    assert ":8080:8080" not in text
    assert "8080 (STT)" not in (REPO_ROOT / "README.md").read_text(encoding="utf-8")


def test_optional_services_never_start_with_the_default_stack() -> None:
    services = _load(LOCAL_COMPOSE)["services"]
    assert {name for name, service in services.items() if service.get("profiles") == ["local"]} == {
        "ollama",
        "ollama-pull",
        "stt",
        "tts",
    }


# ---------------------------------------------------------------------------
# Defect 4 — `cp data/knowledge.example.yaml data/knowledge.yaml` reaches the API
# ---------------------------------------------------------------------------
def test_api_mounts_the_instance_data_directory_read_only() -> None:
    api = _load(COMPOSE)["services"]["api"]
    assert "./data:/app/data-seed:ro" in api["volumes"]
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "docker/api-entrypoint.sh" in dockerfile
    assert 'ENTRYPOINT ["/usr/local/bin/api-entrypoint.sh"]' in dockerfile


def _run_entrypoint(seed: Path, data: Path) -> subprocess.CompletedProcess:
    env = {
        **os.environ,
        "VOICE_NOW_DATA_SEED": str(seed),
        "VOICE_NOW_DATA_DIR": str(data),
    }
    return subprocess.run(
        ["sh", str(ENTRYPOINT), "true"], env=env, capture_output=True, text=True, timeout=30
    )


def test_entrypoint_seeds_knowledge_without_clobbering_runtime_edits(tmp_path: Path) -> None:
    seed = tmp_path / "seed"
    data = tmp_path / "data"
    (seed / "profiles").mkdir(parents=True)
    (data / "profiles").mkdir(parents=True)
    (seed / "knowledge.yaml").write_text("identity:\n  name: Seeded\n", encoding="utf-8")
    (seed / "profiles" / "villa.yaml").write_text("version: 2\n", encoding="utf-8")

    first = _run_entrypoint(seed, data)
    assert first.returncode == 0, first.stderr
    assert (data / "knowledge.yaml").read_text(encoding="utf-8") == "identity:\n  name: Seeded\n"
    assert (data / "profiles" / "villa.yaml").read_text(encoding="utf-8") == "version: 2\n"

    # A dashboard edit to the writable copy wins over the seed on restart.
    (data / "knowledge.yaml").write_text("identity:\n  name: Edited\n", encoding="utf-8")
    second = _run_entrypoint(seed, data)
    assert second.returncode == 0, second.stderr
    assert (data / "knowledge.yaml").read_text(encoding="utf-8") == "identity:\n  name: Edited\n"

    # With no seed mount (Render, Railway, plain `docker run`) nothing happens.
    empty = tmp_path / "missing"
    via_seed = _run_entrypoint(empty, data)
    assert via_seed.returncode == 0
    assert (data / "knowledge.yaml").read_text(encoding="utf-8") == "identity:\n  name: Edited\n"


def test_knowledge_loader_treats_an_absent_default_file_as_an_empty_block(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The loader's documented behaviour when no instance file was copied."""
    from src.prompts import knowledge

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DEMO_KNOWLEDGE_PATH", raising=False)
    monkeypatch.setattr(knowledge, "_EMPTY_KB_WARNED", False)
    monkeypatch.setattr(knowledge, "DEFAULT_PATH", Path("data/knowledge.yaml"))

    # The bare default path degrades to a valid empty block (no error marker in
    # the prompt); an explicit path remains an operator error.
    assert knowledge.load_yaml() == knowledge.empty_kb()
    with pytest.raises(FileNotFoundError):
        knowledge.load_yaml(tmp_path / "missing.yaml")


# ---------------------------------------------------------------------------
# Defect 5 — migrations run once, through a ledger
# ---------------------------------------------------------------------------
def test_db_init_uses_a_ledger_shared_by_the_coolify_template() -> None:
    compose_init = _load(COMPOSE)["services"]["db-init"]
    assert "./docker/db-init.sh:/usr/local/bin/db-init.sh:ro" in compose_init["volumes"]
    assert compose_init["entrypoint"] == ["/bin/sh", "/usr/local/bin/db-init.sh"]

    coolify = (REPO_ROOT / "deploy" / "coolify" / "docker-compose.yml").read_text(encoding="utf-8")
    assert "../../docker/db-init.sh:/usr/local/bin/db-init.sh:ro" in coolify

    script = DB_INIT.read_text(encoding="utf-8")
    assert "public.schema_migrations" in script
    assert "--single-transaction" in script
    assert "already applied — skipping" in script


def test_migration_files_are_not_edited_by_the_ledger() -> None:
    """The ledger lives in the runner; the SQL files stay historical."""
    for migration in sorted((REPO_ROOT / "migrations").glob("*.sql")):
        text = migration.read_text(encoding="utf-8")
        assert "schema_migrations" not in text, migration.name


# ---------------------------------------------------------------------------
# End-to-end guard: the documented command parses
# ---------------------------------------------------------------------------
@pytest.mark.skipif(shutil.which("docker") is None, reason="docker CLI is not available")
def test_documented_compose_command_is_valid() -> None:
    result = subprocess.run(
        [
            shutil.which("docker") or "docker",
            "compose",
            "--env-file",
            ".env.example",
            "--profile",
            "local",
            "config",
            "-q",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_readme_documents_the_zero_key_path() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "cp .env.example .env" in readme
    assert "docker compose --profile local up" in readme
    # The model pull is automatic now; the manual one-off step must be gone.
    assert "docker compose exec ollama ollama pull" not in readme


def test_web_proxy_outlives_the_local_llm_budget() -> None:
    """A slow local turn must reach the API's typed error, not a proxy 500.

    Next's rewrite proxy defaults to 30 s; the local model can need more than
    that on the first turn, so the proxy budget has to stay above
    `LLM_READ_TIMEOUT_S`.
    """
    config = (REPO_ROOT / "web" / "next.config.js").read_text(encoding="utf-8")
    match = re.search(r"proxyTimeout:\s*([0-9_]+)", config)
    assert match, "web/next.config.js does not set experimental.proxyTimeout"

    llm = _load(COMPOSE)["services"]["api"]["environment"]["LLM_READ_TIMEOUT_S"]
    assert int(match.group(1).replace("_", "")) > int(_interpolation_default(llm)) * 1000
