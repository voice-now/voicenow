"""``docker/db-init.sh`` must not pre-mark migrations whose objects are absent.

The bug: on a volume migrated before ``public.schema_migrations`` existed, the
script recorded *every* shipped SQL file as applied. A legacy install at 0010
therefore never received ``public.flow_checkpoints`` (0011) or
``public.tenant_model_config`` (0012), and the runtime then failed on a table
the ledger claimed existed.

These tests run the real shell script against a fake ``psql`` that keeps a
tiny JSON-free ledger in a temporary directory. No Postgres, no network.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "docker" / "db-init.sh"
MIGRATIONS = ROOT / "migrations"

_FAKE_PSQL = '''#!/usr/bin/env python3
"""Minimal psql stand-in: ledger + object probes for docker/db-init.sh tests."""
from __future__ import annotations

import hashlib
import os
import pathlib
import re
import sys

state = pathlib.Path(os.environ["DBINIT_STATE"])
ledger = state / "ledger.tsv"
objects = state / "objects.txt"
calls = state / "calls.log"
ledger.touch(exist_ok=True)

args = sys.argv[1:]
sqls = [args[i + 1] for i, arg in enumerate(args[:-1]) if arg == "-c"]
files = [args[i + 1] for i, arg in enumerate(args[:-1]) if arg == "-f"]
present = {
    line.strip()
    for line in objects.read_text().splitlines()
    if line.strip()
}


def ledger_rows() -> dict[str, str]:
    rows: dict[str, str] = {}
    for line in ledger.read_text().splitlines():
        if not line.strip():
            continue
        version, checksum = line.split("\\t", 1)
        rows[version] = checksum
    return rows


def remember(version: str, checksum: str) -> None:
    rows = ledger_rows()
    if version in rows:
        return
    rows[version] = checksum
    ledger.write_text(
        "".join(f"{name}\\t{value}\\n" for name, value in rows.items()),
        encoding="utf-8",
    )


def replace_checksum(version: str, checksum: str) -> None:
    rows = ledger_rows()
    rows[version] = checksum
    ledger.write_text(
        "".join(f"{name}\\t{value}\\n" for name, value in rows.items()),
        encoding="utf-8",
    )


def log(kind: str, value: str) -> None:
    with calls.open("a", encoding="utf-8") as handle:
        handle.write(f"{kind}\\t{value}\\n")


def apply_file(path: str) -> None:
    file_path = pathlib.Path(path)
    version = file_path.stem
    remember(version, hashlib.sha256(file_path.read_bytes()).hexdigest())
    log("apply", version)


def run_sql(sql: str) -> None:
    if "create table if not exists public.schema_migrations" in sql:
        return
    match = re.search(
        r"select count\\(\\*\\) from public\\.schema_migrations where version = '([^']+)'",
        sql,
    )
    if match:
        print(1 if match.group(1) in ledger_rows() else 0)
        return
    match = re.search(r"select count\\(\\*\\) from public.schema_migrations", sql)
    if match:
        print(len(ledger_rows()))
        return
    match = re.search(r"to_regclass\\('([^']+)'\\) is not null", sql)
    if match:
        print("t" if match.group(1) in present else "f")
        return
    match = re.search(
        r"select checksum from public.schema_migrations where version = '([^']+)'",
        sql,
    )
    if match:
        checksum = ledger_rows().get(match.group(1))
        if checksum:
            print(checksum)
        return
    match = re.search(
        r"insert into public.schema_migrations \\(version, checksum\\) "
        r"values \\('([^']+)', '([^']+)'\\)",
        sql,
    )
    if match:
        replace_checksum(match.group(1), match.group(2))
        return
    match = re.search(
        r"update public\\.schema_migrations set checksum = '([^']+)' "
        r"where version = '([^']+)'",
        sql,
    )
    if match:
        replace_checksum(match.group(2), match.group(1))
        return
    # revoke/do blocks and comments are intentionally no-ops here.


for path in files:
    apply_file(path)
for sql in sqls:
    run_sql(sql)
'''

_VERSIONS = sorted(path.stem for path in MIGRATIONS.glob("*.sql"))


def _write_fake_psql(bin_dir: Path) -> None:
    target = bin_dir / "psql"
    target.write_text(_FAKE_PSQL, encoding="utf-8")
    target.chmod(0o755)


def _run(
    tmp_path: Path,
    objects: list[str],
    migrations: Path | None = None,
    initial_ledger: dict[str, str] | None = None,
    expect_ok: bool = True,
):
    state = tmp_path / "state"
    state.mkdir(parents=True, exist_ok=True)
    (state / "objects.txt").write_text("\n".join(objects), encoding="utf-8")
    if initial_ledger is not None:
        (state / "ledger.tsv").write_text(
            "".join(f"{version}\t{checksum}\n" for version, checksum in initial_ledger.items()),
            encoding="utf-8",
        )
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    _write_fake_psql(bin_dir)
    workdir = migrations or MIGRATIONS
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
        "DBINIT_STATE": str(state),
        "MIGRATIONS_DIR": str(workdir),
        "DB_HOST": "fake-db",
    }
    result = subprocess.run(
        ["sh", str(SCRIPT)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if expect_ok:
        assert result.returncode == 0, result.stderr + result.stdout
    ledger_rows = states(state)
    calls = [
        tuple(line.split("\t", 1))
        for line in (state / "calls.log").read_text().splitlines()
        if line.strip()
    ] if (state / "calls.log").exists() else []
    return result, ledger_rows, calls, state


def states(state: Path) -> dict[str, str]:
    rows: dict[str, str] = {}
    for line in (state / "ledger.tsv").read_text().splitlines():
        if not line.strip():
            continue
        version, checksum = line.split("\t", 1)
        rows[version] = checksum
    return rows


def _applied_versions(calls: list[tuple[str, str]]) -> list[str]:
    return [value for kind, value in calls if kind == "apply"]


def _checksum(version: str) -> str:
    return hashlib.sha256((MIGRATIONS / f"{version}.sql").read_bytes()).hexdigest()


# Released v1.0.0 (2f119ca) and v1.0.1 (3e26527) legacy checksums for the two
# rewritten baseline files; docker/db-init.sh accepts only these on reconciliation.
LEGACY_CHECKSUMS = {
    "0001_init": "d7631751e2598d38e7270a00476a112ddc17ae53c326d8e9a5fd40e00d78642e",
    "0007_inbox_ai_first": "cda7107e66a25a047a7477e938132447efe46ecccda521d8f17bd40ad335b369",
}


def test_fresh_database_applies_every_migration(tmp_path: Path) -> None:
    result, ledger, calls, _ = _run(tmp_path, objects=[])
    assert sorted(ledger) == _VERSIONS
    assert _applied_versions(calls) == _VERSIONS
    assert "existing schema without a ledger" not in result.stdout
    for version in _VERSIONS:
        assert ledger[version] == _checksum(version)


def test_legacy_0010_volume_gets_the_newer_tables_instead_of_a_fake_ledger(
    tmp_path: Path,
) -> None:
    """The exact regression: tenants exists, ledger empty, newer objects absent."""
    result, ledger, calls, _ = _run(tmp_path, objects=["public.tenants"])
    assert "existing schema without a ledger" in result.stdout
    # Baseline through 0010 is recorded without replay; it ran long ago.
    for version in _VERSIONS:
        if version <= "0010_meta_onboarding":
            assert version in ledger
            assert version not in _applied_versions(calls)
    # Later migrations must actually run because their objects are absent.
    assert _applied_versions(calls) == [
        version for version in _VERSIONS if version > "0010_meta_onboarding"
    ]
    assert "0011_flow_checkpoints is not present" in result.stdout
    assert "0012_model_provider_config is not present" in result.stdout
    assert "0013_voice_ai_configs is not present" in result.stdout
    for version in _VERSIONS:
        assert ledger[version] == _checksum(version)


def test_legacy_volume_with_flow_checkpoints_does_not_replay_0011(
    tmp_path: Path,
) -> None:
    _, ledger, calls, _ = _run(
        tmp_path, objects=["public.tenants", "public.flow_checkpoints"]
    )
    assert "0011_flow_checkpoints" in ledger
    assert _applied_versions(calls) == [
        "0012_model_provider_config",
        "0013_voice_ai_configs",
        # 0014 only adds columns to tenant_model_config. A table-existence probe
        # cannot prove the columns are there, so the idempotent file is replayed.
        "0014_custom_model_destination",
        # 0015 likewise only adds columns (lead_tag/lead_context) to inbox_threads.
        "0015_sales_lite_lead_tags",
        # 0016 drops legacy consent objects; its object probe is unknown, so it runs.
        "0016_drop_consents",
        # 0017 only adds columns/index to channel_bindings, so it runs idempotently.
        "0017_messenger_social_channels",
        # 0018 only adds the linked Page ID column to channel_bindings.
        "0018_instagram_dm_page_link",
        # 0019 only adds nullable Hub metadata columns to channel_bindings.
        "0019_social_hub_binding_metadata",
    ]
    assert ledger["0011_flow_checkpoints"] == _checksum("0011_flow_checkpoints")


def test_legacy_volume_with_every_object_is_recorded_without_replay(
    tmp_path: Path,
) -> None:
    result, ledger, calls, _ = _run(
        tmp_path,
        objects=[
            "public.tenants",
            "public.flow_checkpoints",
            "public.tenant_model_config",
            "public.tenant_voice_ai_configs",
        ],
    )
    # Every table exists, but 0014 adds columns that a to_regclass probe cannot
    # see; it is applied once (idempotently) instead of being pre-marked.
    assert _applied_versions(calls) == [
        "0014_custom_model_destination",
        "0015_sales_lite_lead_tags",
        "0016_drop_consents",
        "0017_messenger_social_channels",
        "0018_instagram_dm_page_link",
        "0019_social_hub_binding_metadata",
    ]
    assert sorted(ledger) == _VERSIONS
    assert "6 new migration(s)" in result.stdout


def test_second_run_is_a_no_op(tmp_path: Path) -> None:
    migrations = tmp_path / "migrations"
    shutil.copytree(MIGRATIONS, migrations)
    _, _, first_calls, state = _run(
        tmp_path, objects=["public.tenants"], migrations=migrations
    )
    assert _applied_versions(first_calls) == [
        version for version in _VERSIONS if version > "0010_meta_onboarding"
    ]
    # Re-use the same state (and therefore the same ledger) for the second run.
    state_dir = state
    bin_dir = tmp_path / "bin"
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
        "DBINIT_STATE": str(state_dir),
        "MIGRATIONS_DIR": str(migrations),
    }
    (state_dir / "calls.log").write_text("", encoding="utf-8")
    second = subprocess.run(
        ["sh", str(SCRIPT)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert second.returncode == 0, second.stderr + second.stdout
    assert "0 new migration(s)" in second.stdout
    assert (state_dir / "calls.log").read_text() == ""


def test_unknown_later_migration_is_never_pre_marked(tmp_path: Path) -> None:
    """A future file without a known canonical object must still run."""
    migrations = tmp_path / "migrations"
    shutil.copytree(MIGRATIONS, migrations)
    (migrations / "0014_future_feature.sql").write_text(
        "create table if not exists public.future_feature (id int);\n",
        encoding="utf-8",
    )
    result, ledger, calls, _ = _run(
        tmp_path, objects=["public.tenants"], migrations=migrations
    )
    assert _applied_versions(calls) == [
        "0011_flow_checkpoints",
        "0012_model_provider_config",
        "0013_voice_ai_configs",
        "0014_custom_model_destination",
        "0014_future_feature",
        "0015_sales_lite_lead_tags",
        "0016_drop_consents",
        "0017_messenger_social_channels",
        "0018_instagram_dm_page_link",
        "0019_social_hub_binding_metadata",
    ]
    assert ledger["0014_future_feature"] == hashlib.sha256(
        (migrations / "0014_future_feature.sql").read_bytes()
    ).hexdigest()
    assert "0014_future_feature is not present" in result.stdout


def _released_ledger(**overrides: str) -> dict[str, str]:
    ledger = {
        version: _checksum(version)
        for version in _VERSIONS
        if version != "0016_drop_consents"
    }
    ledger.update(overrides)
    return ledger


@pytest.mark.parametrize("version", sorted(LEGACY_CHECKSUMS))
def test_known_released_legacy_checksum_is_reconciled(tmp_path: Path, version: str) -> None:
    """A recorded released v1.0.x checksum is the only drift accepted without replay."""
    ledger_in = _released_ledger(**{version: LEGACY_CHECKSUMS[version]})
    ledger_in["0003_consent_policy_versions"] = "0" * 64
    result, ledger, calls, _ = _run(
        tmp_path, objects=["public.consents"], initial_ledger=ledger_in
    )
    assert _applied_versions(calls) == ["0016_drop_consents"]
    assert ledger[version] == _checksum(version)
    assert ledger["0003_consent_policy_versions"] == "0" * 64
    assert (
        f"reconciling known released checksum {LEGACY_CHECKSUMS[version]} -> {_checksum(version)}"
        in result.stdout
    )
    assert "0016_drop_consents permanently and irreversibly deletes legacy consent tables" in result.stderr
    assert "public.consents" in result.stderr
    assert "0003_consent_policy_versions is retired" in result.stdout


@pytest.mark.parametrize("version", sorted(LEGACY_CHECKSUMS))
def test_unknown_rewritten_checksum_fails_closed(tmp_path: Path, version: str) -> None:
    recorded = "f" * 64
    ledger_in = _released_ledger(**{version: recorded})
    result, ledger, calls, _ = _run(
        tmp_path, objects=[], initial_ledger=ledger_in, expect_ok=False
    )
    assert result.returncode != 0
    assert f"{version} is recorded with unknown checksum {recorded}" in result.stderr
    assert "refusing to reconcile rewritten migration" in result.stderr
    assert ledger[version] == recorded
    assert _applied_versions(calls) == []
    assert "0016_drop_consents" not in ledger


def test_0016_preflight_logs_clear_warning_or_nothing_to_back_up(tmp_path: Path) -> None:
    fresh_result, _, _, _ = _run(tmp_path / "fresh", objects=[])
    assert "0016_drop_consents preflight: no legacy consent tables detected; nothing to back up" in fresh_result.stdout


@pytest.mark.parametrize("version", ["0011_flow_checkpoints", "0012_model_provider_config", "0013_voice_ai_configs"])
def test_version_object_probes_are_declared(version: str) -> None:
    script = SCRIPT.read_text(encoding="utf-8")
    assert version in script
