#!/bin/sh
# ---------------------------------------------------------------------------
# Voice Now — apply migrations/ exactly once.
#
# Runs as the one-shot Compose `db-init` service (docker-compose.yml and the
# Coolify template both mount this file). Before a file is replayed, its
# version is looked up in public.schema_migrations; when it is already there
# the SQL is skipped. That keeps a second `docker compose up` a no-op instead
# of feeding the baseline back into a schema a later migration already
# changed — 0004 renames credit_alerts to usage_alerts and leaves a
# credit_alerts *view* behind, so replaying 0001 used to abort on
# `alter table public.credit_alerts enable row level security`.
#
# Migration SQL files are immutable once recorded, except for the explicitly
# listed rewritten files below (consent removal in 0016 drops their old
# objects). The ledger lives here and reconciles only known released checksums
# of those rewritten files; any other drift fails closed. When 0016 is about to
# delete legacy consent tables, this script prints a clear preflight warning
# because that removal is irreversible and no copy is kept by default.
# ---------------------------------------------------------------------------
set -eu

MIGRATIONS_DIR="${MIGRATIONS_DIR:-/migrations}"
DB_HOST="${DB_HOST:-db}"
DB_PORT="${DB_PORT:-5432}"
DB_USER="${DB_USER:-postgres}"
DB_NAME="${DB_NAME:-${POSTGRES_DB:-postgres}}"

psql_db() {
  psql -v ON_ERROR_STOP=1 -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" "$@"
}

# Read-only probe: an absent ledger must not fail the run.
psql_value() {
  psql -X -A -t -q -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" -c "$1" 2>/dev/null || true
}

row_count() {
  printf '%s' "$1" | tr -d '[:space:]'
}

psql_db -c "
create table if not exists public.schema_migrations (
  version    text primary key,
  checksum   text not null,
  applied_at timestamptz not null default now()
);
do \$\$
begin
  revoke all on public.schema_migrations from public;
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'revoke all on public.schema_migrations from anon';
  end if;
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'revoke all on public.schema_migrations from authenticated';
  end if;
end \$\$;
"

# A canonical object per migration that postdates the baseline. The legacy
# upgrade path must never pre-mark one of these files unless the object it
# creates already exists: an old install can be at 0010 while the ledger is
# empty, and those later tables/flows are genuinely missing.
migration_object() {
  case "$1" in
    0011_flow_checkpoints) printf '%s' "public.flow_checkpoints" ;;
    0012_model_provider_config) printf '%s' "public.tenant_model_config" ;;
    0013_voice_ai_configs) printf '%s' "public.tenant_voice_ai_configs" ;;
    *) printf '%s' "" ;;
  esac
}

# Files whose historical content was rewritten in-place, while 0016 drops the
# legacy objects they used to create. An existing volume that already applied
# the old body only needs its recorded checksum reconciled; every other file
# still fails loudly on drift.
rewritten_migration() {
  case "$1" in
    0001_init|0007_inbox_ai_first) return 0 ;;
  esac
  return 1
}

# Known released legacy checksums for the rewritten files, pinned so
# reconciliation only accepts a genuine v1.0.0/v1.0.1 ledger row. Tags v1.0.0
# (2f119ca) and v1.0.1 (3e26527) ship identical 0001/0007 bytes:
#   0001_init          d7631751e2598d38e7270a00476a112ddc17ae53c326d8e9a5fd40e00d78642e
#   0007_inbox_ai_first cda7107e66a25a047a7477e938132447efe46ecccda521d8f17bd40ad335b369
legacy_rewritten_checksum_matches() {
  version="$1"
  recorded="$2"
  case "$version" in
    0001_init)
      case "$recorded" in
        d7631751e2598d38e7270a00476a112ddc17ae53c326d8e9a5fd40e00d78642e) return 0 ;;
      esac
      ;;
    0007_inbox_ai_first)
      case "$recorded" in
        cda7107e66a25a047a7477e938132447efe46ecccda521d8f17bd40ad335b369) return 0 ;;
      esac
      ;;
  esac
  return 1
}

# Baseline migrations (through 0010) are safe to mark when public.tenants
# exists: the legacy install ran the baseline chain before the ledger existed.
is_baseline_version() {
  case "$1" in
    0001_*|0002_*|0003_*|0004_*|0005_*|0006_*|0007_*|0008_*|0009_*|0010_*)
      return 0
      ;;
  esac
  return 1
}

legacy_version_applied() {
  version="$1"
  if is_baseline_version "$version"; then
    return 0
  fi
  object="$(migration_object "$version")"
  if [ -z "$object" ]; then
    # An unknown later migration cannot be assumed applied on a legacy
    # database: let the normal loop run it.
    return 1
  fi
  present="$(row_count "$(psql_value "select to_regclass('$object') is not null")")"
  [ "$present" = "t" ]
}

count="$(row_count "$(psql_value 'select count(*) from public.schema_migrations')")"
schema_exists="$(row_count "$(psql_value "select to_regclass('public.tenants') is not null")")"

if [ "${count:-0}" = "0" ] && [ "$schema_exists" = "t" ]; then
  # Upgrade path: this database was migrated before the ledger existed. The
  # baseline through 0010 already ran, so replaying 0001 would fail. Mark only
  # what actually exists: the baseline, plus a later migration when its
  # canonical object is present. Everything else is applied by the loop below,
  # which is how a volume from an older release gains the newer tables.
  echo "[db-init] existing schema without a ledger — recording migrations whose objects already exist"
  for sql in "$MIGRATIONS_DIR"/*.sql; do
    [ -f "$sql" ] || continue
    version="$(basename "$sql" .sql)"
    if legacy_version_applied "$version"; then
      checksum="$(sha256sum "$sql" | cut -d' ' -f1)"
      echo "[db-init] $version already present — recording it as applied"
      psql_db -c "insert into public.schema_migrations (version, checksum) values ('$version', '$checksum') on conflict (version) do nothing"
    else
      echo "[db-init] $version is not present — leaving it for the apply loop"
    fi
  done
fi

applied=0
for sql in "$MIGRATIONS_DIR"/*.sql; do
  [ -f "$sql" ] || continue
  version="$(basename "$sql" .sql)"
  checksum="$(sha256sum "$sql" | cut -d' ' -f1)"
  recorded="$(row_count "$(psql_value "select checksum from public.schema_migrations where version = '$version'")")"
  if [ -n "$recorded" ]; then
    if [ "$recorded" != "$checksum" ]; then
      if rewritten_migration "$version"; then
        if legacy_rewritten_checksum_matches "$version" "$recorded"; then
          echo "[db-init] $version was rewritten in this release — reconciling known released checksum $recorded -> $checksum without replay"
          psql_db -c "update public.schema_migrations set checksum = '$checksum' where version = '$version'"
          continue
        fi
        echo "[db-init] ERROR: $version is recorded with unknown checksum $recorded (current file $checksum); refusing to reconcile rewritten migration. Restore the released file or resolve public.schema_migrations manually." >&2
        exit 1
      fi
      echo "[db-init] ERROR: $version is recorded but its file changed (recorded $recorded, now $checksum)" >&2
      exit 1
    fi
    echo "[db-init] $version already applied — skipping"
    continue
  fi
  echo "[db-init] applying $version"
  if [ "$version" = "0016_drop_consents" ]; then
    legacy_tables=""
    for table in public.consents public.ai_inbox_consent_evidence public.ai_inbox_consent_revocations; do
      if [ "$(row_count "$(psql_value "select to_regclass('$table') is not null")")" = "t" ]; then
        legacy_tables="${legacy_tables:+$legacy_tables, }$table"
      fi
    done
    if [ -n "$legacy_tables" ]; then
      echo "[db-init] WARNING: 0016_drop_consents permanently and irreversibly deletes legacy consent tables and every row in them ($legacy_tables). No archive or copy is retained by default. Back up or export them BEFORE applying this migration if you need those rows; see README.md and docs/deploy/README.md." >&2
    else
      echo "[db-init] 0016_drop_consents preflight: no legacy consent tables detected; nothing to back up"
    fi
  fi
  psql_db --single-transaction -f "$sql" \
    -c "insert into public.schema_migrations (version, checksum) values ('$version', '$checksum')"
  applied=$((applied + 1))
done

orphan_0003="$(row_count "$(psql_value "select count(*) from public.schema_migrations where version = '0003_consent_policy_versions'")")"
if [ "$orphan_0003" = "1" ]; then
  echo "[db-init] note: ledger row 0003_consent_policy_versions is retired (migration file removed; consent versions no longer exist) — keeping the historical row intact"
fi

echo "[db-init] done ($applied new migration(s))"
