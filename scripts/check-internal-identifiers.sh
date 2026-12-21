#!/usr/bin/env bash
#
# Internal identifier guard.
#
# Fails the build when private repository names, developer machine paths, or
# tailnet hostnames leak into this public (Apache-2.0) repository. Runs in CI
# and can be executed locally:
#
#   ./scripts/check-internal-identifiers.sh
#
set -euo pipefail

# Keep this list narrow and explicit: generic words ("staging", "voice-now")
# are legitimate product vocabulary, while these identifiers are not.
PATTERN='(voice-now-sales-engine|voicenow-booking|vn-booking-api|/home/lenovo/|/Users/[A-Za-z0-9._-]+/|[a-z0-9-]+\.ts\.net|[a-z0-9-]+\.tailnet\.ts\.net|100\.88\.[0-9]{1,3}\.[0-9]{1,3})'

# This script necessarily contains the pattern list; everything else is scanned.
if rg --hidden --line-number --color never \
    --glob '!.git' \
    --glob '!.git/**' \
    --glob '!**/node_modules/**' \
    --glob '!.next/**' \
    --glob '!.venv/**' \
    --glob '!.env' \
    --glob '!.env.*' \
    --glob '!uv.lock' \
    --glob '!package-lock.json' \
    --glob '!scripts/check-internal-identifiers.sh' \
    -e "$PATTERN" . ; then
  echo
  echo "ERROR: internal identifier(s) found above. Remove them before merging." >&2
  exit 1
fi

# Commercial SaaS copy guard (fast path). The precise, allow-listed check runs
# in tests/test_oss_copy_guard.py; this catches the unambiguous strings even
# when only the shell gate is executed. The product is self-hosted and sells no
# plans, trials or signup funnels, so these must never come back under src/.
COMMERCIAL_PATTERN='(daftar-(trial|pro|bisnis)|/signup\?plan=|/tier-(starter|pro|business)|paket-(starter|pro|bisnis))'
if rg --line-number --color never -g '*.py' -e "$COMMERCIAL_PATTERN" src/ ; then
  echo
  echo "ERROR: commercial plan/trial/signup copy found above. See tests/test_oss_copy_guard.py." >&2
  exit 1
fi

echo "OK: no internal identifiers found."
echo "OK: no commercial plan/trial/signup copy found in src/."
