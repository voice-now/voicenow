#!/bin/sh
# ---------------------------------------------------------------------------
# API container entrypoint.
#
# Compose bind-mounts the clone's ./data directory read-only at /app/data-seed;
# the image's own /app/data stays writable so the dashboard can keep writing
# knowledge versions. Seed the writable copy from the read-only one here so
# the documented
#
#   cp data/knowledge.example.yaml data/knowledge.yaml
#   docker compose up
#
# actually reaches the running agent (data/ is baked into the image, so a copy
# made after the build used to have no effect).
#
# knowledge.yaml is seeded only when the writable copy does not exist yet:
# edits made in the dashboard are runtime state and must survive a restart.
# To push a fresh host copy into a running container:
#
#   docker compose cp data/knowledge.yaml api:/app/data/knowledge.yaml
#   docker compose restart api
#
# Without the mount (Render, Railway, a plain `docker run`) the seed directory
# is absent and the image's baked data/ is used unchanged.
# ---------------------------------------------------------------------------
set -eu

seed_dir="${VOICE_NOW_DATA_SEED:-/app/data-seed}"
data_dir="${VOICE_NOW_DATA_DIR:-/app/data}"

if [ -d "$seed_dir" ] && [ -d "$data_dir" ]; then
  # Vertical/profile files may be edited in the clone; refresh them every boot.
  if [ -d "$seed_dir/profiles" ]; then
    mkdir -p "$data_dir/profiles"
    cp -R "$seed_dir/profiles/." "$data_dir/profiles/"
  fi
  # The static knowledge base is a seed, not a sync: never clobber the
  # writable copy the dashboard has been editing.
  if [ -f "$seed_dir/knowledge.yaml" ] && [ ! -f "$data_dir/knowledge.yaml" ]; then
    cp "$seed_dir/knowledge.yaml" "$data_dir/knowledge.yaml"
    echo "[entrypoint] seeded $data_dir/knowledge.yaml from $seed_dir"
  fi
fi

exec "$@"
