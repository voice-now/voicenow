"""Deployment template and launch-asset contract tests.

These checks keep the one-click deploy surface honest:

* ``render.yaml`` is a valid Blueprint with no hardcoded secrets;
* the Railway config-as-code files are valid TOML;
* the Coolify Compose file is valid, has no loopback-only port bindings, and
  passes ``docker compose config -q`` (both from the repository root and from
  Coolify's base directory);
* both Dockerfiles honour a platform-assigned ``$PORT``;
* every relative Markdown link in ``README.md`` and ``docs/`` resolves.

The heavy validation (Compose CLI) is skipped when Docker is unavailable; the
static checks always run.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tomllib
from pathlib import Path
from urllib.parse import unquote

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
DEPLOY_DIR = REPO_ROOT / "deploy"

SECRET_MARKERS = (
    "eyJhbGciOi",  # JWT (demo keys included) must never be in a template
    "-----BEGIN ",
    "PRIVATE KEY-----",
)


def _read(relative: str) -> str:
    return (REPO_ROOT / relative).read_text(encoding="utf-8")


def _load_yaml(relative: str) -> dict:
    return yaml.safe_load(_read(relative))


def _load_toml(relative: str) -> dict:
    return tomllib.loads(_read(relative))


def _assert_no_secret_markers(relative: str) -> None:
    text = _read(relative)
    for marker in SECRET_MARKERS:
        assert marker not in text, f"{relative} contains a hardcoded secret marker: {marker}"


# ---------------------------------------------------------------------------
# Render Blueprint
# ---------------------------------------------------------------------------
def test_render_blueprint_is_valid_and_secret_free() -> None:
    blueprint = _load_yaml("render.yaml")
    services = {service["name"]: service for service in blueprint["services"]}

    assert set(services) == {"voicenow-api", "voicenow-web"}
    for name, service in services.items():
        assert service["type"] == "web", name
        assert service["runtime"] == "docker", name
        assert service["healthCheckPath"].startswith("/"), name

        dockerfile = (REPO_ROOT / service["dockerfilePath"]).resolve()
        context = (REPO_ROOT / service.get("dockerContext", ".")).resolve()
        assert dockerfile.is_file(), f"{name}: missing {dockerfile}"
        assert context.is_dir(), f"{name}: missing {context}"

        for env_var in service.get("envVars", []):
            assert "key" in env_var
            if env_var.get("sync") is False:
                continue
            if "fromService" in env_var or "fromDatabase" in env_var or "fromGroup" in env_var:
                continue
            # Only a short allowlist of non-secret literals is acceptable.
            assert "value" in env_var, f"{name}:{env_var['key']} has no value source"
            assert len(str(env_var["value"])) <= 16, f"{name}:{env_var['key']} looks like a baked secret"

    api = services["voicenow-api"]
    assert api["healthCheckPath"] == "/healthz"
    assert api["dockerfilePath"].lstrip("./") == "Dockerfile"

    web = services["voicenow-web"]
    assert web["healthCheckPath"] == "/login"
    assert web["dockerContext"].lstrip("./") == "web"
    assert web["dockerfilePath"].lstrip("./") == "web/Dockerfile"

    required_secrets = {
        "DATABASE_URL",
        "SUPABASE_URL",
        "SUPABASE_ANON_KEY",
        "SUPABASE_SERVICE_ROLE_KEY",
        "JWT_SECRET",
        "LLM_BASE_URL",
        "LLM_API_KEY",
        "LLM_MODEL",
        "STT_BASE_URL",
        "TTS_BASE_URL",
        "PUBLIC_BASE_URL",
        "META_TOKEN_ENCRYPTION_KEY",
    }
    api_vars = {env["key"]: env for env in api["envVars"]}
    missing = required_secrets - set(api_vars)
    assert not missing, f"render.yaml API service is missing: {sorted(missing)}"
    for key in required_secrets:
        assert api_vars[key].get("sync") is False, f"{key} must use sync: false"

    web_vars = {env["key"]: env for env in web["envVars"]}
    assert web_vars["NEXT_PUBLIC_SUPABASE_URL"].get("sync") is False
    assert web_vars["NEXT_PUBLIC_SUPABASE_ANON_KEY"].get("sync") is False
    assert web_vars["NEXT_PUBLIC_API_BASE_URL"]["value"] == ""
    internal = web_vars["API_INTERNAL_URL"]["fromService"]
    assert internal["type"] == "web"
    assert internal["name"] == "voicenow-api"
    assert internal["property"] == "hostport"

    _assert_no_secret_markers("render.yaml")


# ---------------------------------------------------------------------------
# Railway config-as-code
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("relative", "expected_healthcheck"),
    [
        ("railway.toml", "/healthz"),
        ("deploy/railway/api.railway.toml", "/healthz"),
        ("deploy/railway/web.railway.toml", "/login"),
    ],
)
def test_railway_configs_are_valid_toml(relative: str, expected_healthcheck: str) -> None:
    config = _load_toml(relative)
    assert config["build"]["builder"] == "DOCKERFILE"
    assert config["deploy"]["healthcheckPath"] == expected_healthcheck
    assert config["deploy"]["restartPolicyType"] == "ON_FAILURE"
    _assert_no_secret_markers(relative)


def test_railway_api_config_targets_the_root_dockerfile() -> None:
    assert _load_toml("railway.toml")["build"]["dockerfilePath"] == "Dockerfile"
    assert _load_toml("deploy/railway/api.railway.toml")["build"]["dockerfilePath"] == "Dockerfile"


def test_railway_web_config_documents_the_web_build_context() -> None:
    text = _read("deploy/railway/web.railway.toml")
    # The image must be built from web/ (Railway root directory), never from the
    # repository root, otherwise `COPY package.json` targets the wrong tree.
    assert "web/Dockerfile" in text
    assert "Root Directory" in text
    assert _load_toml("deploy/railway/web.railway.toml")["deploy"]["healthcheckPath"] == "/login"


# ---------------------------------------------------------------------------
# Coolify Compose template
# ---------------------------------------------------------------------------
def test_coolify_compose_is_valid_and_proxy_ready() -> None:
    compose = _load_yaml("deploy/coolify/docker-compose.yml")
    services = compose["services"]

    assert set(services) == {"db", "db-roles", "auth", "rest", "kong", "db-init", "api", "web"}

    for name, service in services.items():
        assert "ports" not in service, f"{name} must not publish host ports; use expose + Coolify proxy"

    expected_expose = {"web": "3001", "api": "3000", "kong": "8000"}
    for name, port in expected_expose.items():
        assert port in {str(value) for value in services[name]["expose"]}, name

    text = _read("deploy/coolify/docker-compose.yml")
    # Relative paths resolve from the Compose file directory (deploy/coolify),
    # so ../.. is the repository root in both plain Compose and Coolify.
    assert "../../docker/kong.yml" in text
    assert "../../migrations" in text
    assert "context: ../.." in text
    assert "context: ../../web" in text

    # Every credential is a required placeholder; nothing is committed.
    for expression in (
        "${JWT_SECRET:?",
        "${SUPABASE_ANON_KEY:?",
        "${SUPABASE_SERVICE_ROLE_KEY:?",
        "${GOTRUE_JWT_KEYS:?",
        "${PGRST_JWT_SECRET:?",
        "${META_TOKEN_ENCRYPTION_KEY:?",
        "${EVENT_INGEST_TOKEN:?",
    ):
        assert expression in text, f"missing required placeholder: {expression}"

    for magic in (
        "SERVICE_PASSWORD_POSTGRES",
        "SERVICE_URL_WEB_3001",
        "SERVICE_FQDN_WEB_3001",
        "SERVICE_URL_API_3000",
        "SERVICE_FQDN_API_3000",
        "SERVICE_URL_KONG_8000",
        "SERVICE_FQDN_KONG_8000",
    ):
        assert magic in text, f"missing Coolify magic variable: {magic}"

    _assert_no_secret_markers("deploy/coolify/docker-compose.yml")


def _docker_compose_available() -> bool:
    docker = shutil.which("docker")
    if not docker:
        return False
    try:
        result = subprocess.run(
            [docker, "compose", "version"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


@pytest.mark.skipif(not _docker_compose_available(), reason="docker compose CLI is not available")
def test_coolify_compose_passes_docker_compose_config() -> None:
    docker = shutil.which("docker")
    assert docker

    # 1) Repository-root invocation (the CI gate).
    from_root = subprocess.run(
        [
            docker,
            "compose",
            "-f",
            "deploy/coolify/docker-compose.yml",
            "--env-file",
            ".env.example",
            "config",
            "-q",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert from_root.returncode == 0, from_root.stderr

    # 2) Coolify invocation: Compose runs with deploy/coolify as the base
    #    directory, which is what the guide instructs operators to configure.
    from_base = subprocess.run(
        [
            docker,
            "compose",
            "-f",
            "docker-compose.yml",
            "--env-file",
            "../../.env.example",
            "config",
            "-q",
        ],
        cwd=DEPLOY_DIR / "coolify",
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert from_base.returncode == 0, from_base.stderr


# ---------------------------------------------------------------------------
# Docker images honour a platform-assigned PORT
# ---------------------------------------------------------------------------
def test_api_dockerfile_is_port_aware() -> None:
    dockerfile = _read("Dockerfile")
    assert '${PORT:-${DASHBOARD_PORT:-3000}}' in dockerfile
    assert "os.environ.get('PORT')" in dockerfile
    assert "os.environ.get('DASHBOARD_PORT')" in dockerfile
    assert "EXPOSE 3000" in dockerfile


def test_web_dockerfile_is_port_aware() -> None:
    dockerfile = _read("web/Dockerfile")
    assert "${PORT:-3001}" in dockerfile
    assert '\nCMD ["node", "server.js"]' in dockerfile
    assert "EXPOSE 3001" in dockerfile


def test_next_config_normalises_internal_api_origin() -> None:
    config = _read("web/next.config.js")
    # Render's fromService.hostport (and Railway private networking) return
    # "host:port" without a scheme; the rewrite target must still be absolute.
    assert "API_INTERNAL_URL" in config
    assert r"/^https?:\/\//i" in config
    assert "http://${raw}" in config


# ---------------------------------------------------------------------------
# Documentation and launch pack
# ---------------------------------------------------------------------------
def test_deploy_and_launch_docs_exist() -> None:
    expected = [
        "docs/deploy/README.md",
        "docs/deploy/coolify.md",
        "docs/deploy/render.md",
        "docs/deploy/railway.md",
        "docs/launch/README.md",
        "docs/launch/demo-video-script.md",
        "docs/launch/release-posts.md",
    ]
    for relative in expected:
        path = REPO_ROOT / relative
        assert path.is_file(), f"missing {relative}"
        assert len(path.read_text(encoding="utf-8")) > 800, f"{relative} looks empty"


def test_readme_links_the_deploy_surface() -> None:
    readme = _read("README.md")
    assert "## One-Click Deploy" in readme
    for link in (
        "(docs/deploy/coolify.md)",
        "(docs/deploy/railway.md)",
        "(docs/deploy/render.md)",
        "(docs/launch/README.md)",
        "(docs/deploy/README.md)",
    ):
        assert link in readme, f"README is missing {link}"

    layout = readme.split("## Repository layout", 1)[1]
    for entry in ("render.yaml", "railway.toml", "deploy/", "docs/deploy/", "docs/launch/"):
        assert entry in layout, f"Repository layout is missing {entry}"


def test_demo_script_covers_the_required_beats() -> None:
    script = _read("docs/launch/demo-video-script.md")
    for beat in ("docker compose up -d", "/setup", "STT", "TTS", "Human Inbox", "HMAC", "booking"):
        assert beat in script, f"demo script is missing {beat}"
    assert "2:30" in script and "3:00" in script


def test_release_posts_cover_every_channel() -> None:
    posts = _read("docs/launch/release-posts.md")
    for channel in (
        "GitHub Release",
        "Show HN",
        "r/selfhosted",
        "r/LocalLLaMA",
        "r/AI_Agents",
        "Product Hunt",
        "n8n",
    ):
        assert channel in posts, f"release posts are missing {channel}"


_FENCE_RE = re.compile(r"^```.*?^```", re.MULTILINE | re.DOTALL)
_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_EXTERNAL_PREFIXES = ("http://", "https://", "mailto:", "#", "<")


def _markdown_files() -> list[Path]:
    files = [REPO_ROOT / "README.md", REPO_ROOT / "CONTRIBUTING.md"]
    files.extend(sorted((REPO_ROOT / "docs").rglob("*.md")))
    return [path for path in files if path.is_file()]


@pytest.mark.parametrize("markdown", _markdown_files(), ids=lambda path: str(path.relative_to(REPO_ROOT)))
def test_relative_markdown_links_resolve(markdown: Path) -> None:
    text = _FENCE_RE.sub("", markdown.read_text(encoding="utf-8"))
    broken: list[str] = []
    for match in _LINK_RE.finditer(text):
        target = match.group(1).strip()
        if target.startswith(_EXTERNAL_PREFIXES):
            continue
        path_part = unquote(target.split("#", 1)[0].strip())
        if not path_part:
            continue
        resolved = (markdown.parent / path_part).resolve()
        if not resolved.exists():
            broken.append(f"{target} -> {resolved}")
    assert not broken, f"{markdown.relative_to(REPO_ROOT)} has broken links: {broken}"
