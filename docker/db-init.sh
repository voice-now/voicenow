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
# The migration SQL files are never edited: the ledger lives only here.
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

count="$(row_count "$(psql_value 'select count(*) from public.schema_migrations')")"
schema_exists="$(row_count "$(psql_value "select to_regclass('public.tenants') is not null")")"

if [ "${count:-0}" = "0" ] && [ "$schema_exists" = "t" ]; then
  # Upgrade path: this database was migrated before the ledger existed. An
  # install that has public.tenants ran the baseline at least once, and
  # replaying 0001 now would fail. Record the shipped files as applied; only
  # migrations added in later releases will run. Operators with a hand-edited
  # or half-applied schema can drop the ledger table and re-run.
  echo "[db-init] existing schema without a ledger — recording the shipped migrations as applied"
  for sql in "$MIGRATIONS_DIR"/*.sql; do
    [ -f "$sql" ] || continue
    version="$(basename "$sql" .sql)"
    checksum="$(sha256sum "$sql" | cut -d' ' -f1)"
    psql_db -c "insert into public.schema_migrations (version, checksum) values ('$version', '$checksum') on conflict (version) do nothing"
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
      echo "[db-init] ERROR: $version is recorded but its file changed (recorded $recorded, now $checksum)" >&2
      exit 1
    fi
    echo "[db-init] $version already applied — skipping"
    continue
  fi
  echo "[db-init] applying $version"
  psql_db --single-transaction -f "$sql" \
    -c "insert into public.schema_migrations (version, checksum) values ('$version', '$checksum')"
  applied=$((applied + 1))
done

echo "[db-init] done ($applied new migration(s))"
