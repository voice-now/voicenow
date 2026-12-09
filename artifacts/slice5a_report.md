# Slice 5a — ticketing and audit split (item 39)

Base tree: `c7628c9` (main). Split commit: `9ca95feeea8839512630345a3499d1bb9878e678`.
No push, no tag, no deploy. Excluded paths untouched; no test file changed.

## 1. The two `ticket_wa` modules

`src/ticket_wa.py` is the **tenant-facing message layer** for a ticket. It turns
ticket slots into the text staff review (`build_draft`: spoken date/time
resolution, locale, business-hours state, clarification-vs-final), decides the
recipient from server-side evidence only (`resolve_recipient` /
`recipient_view`, reading `calls.caller` and the verified inbox thread), and runs
the sender worker (`process_pending_intents`) that drains queued intents through
the Meta channel seam (`src/channels/whatsapp_meta.send_text`) behind
`WA_TICKET_SENDER`, with an actor fence and idempotency so an ambiguous send is
left `unknown` for staff reconciliation. `src/storage/ticket_wa.py` is the
**SQLite persistence** for that queue: the additive
`ticket_wa_intents` / `ticket_wa_intent_events` schema and its `user_version`
upgrade, the atomic `enqueue_intent` transaction, the claim / heartbeat / fence /
complete attempt lifecycle, staff reconciliation (`resolve_intent`), and the
local ticket-addressing helpers used to map host and container tickets
(`get_ticket_by_call`, `get_ticket_by_source`, `ticket_source`,
`resolve_ticket_status`). They overlap only in the one-way dependency the
transport layer has on the store (`src.ticket_wa` imports
`src.storage.ticket_wa`), never in responsibility, and neither is dead or a
thin duplicate: both are imported from live paths (`src/routes/tickets/*`,
`src/automation`, `src/flow`, `src/storage/schema.py`,
`src/storage/reservations.py`, `src/retention/plan.py`). They were deliberately
not merged; the only wart worth naming is that the store also owns the local
ticket-addressing helpers, which is not an intent-queue concern.

## 2. Split approach per file

All four are facade + source parts, loaded with `src/_source_parts.load_parts`
(never submodules). Reasons:

- `src/audit.py` — **required**: `tests/conftest.py` patches `_submit` on the
  module path. A submodule-imported call site would silently ignore it.
- `src/ticket.py` — routes bind `create_ticket`/`update_ticket` at import and
  tools import per call; tests and callers patch/import names on the module
  path. One namespace keeps `dir()` and every patch target intact.
- `src/ticket_wa.py` — the sender loop is exercised by patching
  `send_via_channel` on the module (the fixture does exactly that), and routes
  import drafting/recipient helpers lazily from the module path.
- `src/storage/ticket_wa.py` — imported lazily by routes, `src/storage` schema
  loading, retention and tickets; `SCHEMA` / `REVIEW01_SCHEMA` /
  `dispatch_ownership` stay module attributes and `attempt_lease_seconds` stays
  patchable (the fixture patches it to prove the seam).

Because `load_parts` executes each part into the facade's `globals()`, every
function still resolves names through the one facade dict at call time. Imports
between parts are eager `from src.<facade> import <name>` statements for names
defined by an earlier part, and only for names that already exist in the
original module namespace, so the public lock is byte-identical.

One honest deviation from source order: in `src/ticket.py`, `_call_id_of` /
`_tenant_of` (originally after `update_ticket`) are hoisted into the `common`
part, and in `src/ticket_wa.py` `_sender_tick_lock` lives in the `sender` part.
The statement **set** is identical; only those shared definitions load earlier
than their original position. `src/storage/ticket_wa.py` and `src/audit.py`
keep the original statement order exactly. Each part's header is new
(docstring + imports); all moved statements are byte-identical to the base.

## 3. Module tree and line budget

| Module | Before | After (parts) | Facade |
|---|---|---:|---:|
| `src/ticket.py` | 722 | common 107, slots 214, capture 236, escalate 88, intent 133 | 27 |
| `src/ticket_wa.py` | 672 | drafting 288, hours 57, recipients 119, sender 217 | 43 |
| `src/storage/ticket_wa.py` | 580 | schema 106, intents 228, attempts 193, tickets 74 | 37 |
| `src/audit.py` | 710 | catalog 241, writer 124, middleware 185, router 205 | 40 |

No file exceeds 400 lines (largest part 288; largest facade 43).

Responsibilities: `ticket` = honorific/tenant/call helpers + relay (`common`),
typed slot operations (`slots`), NR-16 record-as-is + merge + hours gate
(`capture`), NR-04 escalation + duplicate guard (`escalate`), HUM-03 intent
detector (`intent`). `ticket_wa` = spoken date/time + draft (`drafting`),
business-hours state (`hours`), recipient identity/view (`recipients`), channel
seam + sender worker (`sender`). `storage.ticket_wa` = schema/lock (`schema`),
intent reads + atomic enqueue (`intents`), attempt lifecycle + reconciliation
(`attempts`), local ticket addressing (`tickets`). `audit` = categories/routes
catalog (`catalog`), insert + background pool (`writer`), ASGI tee + middleware
(`middleware`), HTTP routes (`router`).

## 4. Proof

### 4.1 Public API lock — diffs empty

`scripts/check_public_api.py` prints a byte-identical lock for all four paths on
the base tree and on the split tree:

| Path | diff |
|---|---|
| `src.ticket` | empty (367 lines) |
| `src.ticket_wa` | empty (239 lines) |
| `src.storage.ticket_wa` | empty (143 lines) |
| `src.audit` | empty (1143 lines) |

Locks are committed under `artifacts/slice5a_api/base/` and
`artifacts/slice5a_api/after/`.

The checker could not lock `src.audit` at all on the base tree (`TypeError:
unhashable type: 'list'`): `audit.ROUTES` is keyed by `(method, path)` tuples,
which `_json_value` normalised to lists and then used as dict keys. The
minimal fix in `scripts/check_public_api.py` records such a key as its JSON
text; output for hashable keys is unchanged (the other three locks, captured
with the old and the fixed script, are identical).

### 4.2 Behavioural fixture — byte-identical

`scripts/slice5a_tickets_fixture.py` (new) captures 121 scenarios with fixed
inputs:

- ticket create (confirmed, duplicate/retry, missing slot, honorific name,
  unconfirmed, bad args), update (writable, unknown slot, non-writable, wrong
  call, bad id, missing ticket), list (by name, all, other tenant);
- capture request (initial, merge/correction, over-long, no call id, outside
  business hours with a stubbed tenant KB), escalate (existing call, no call),
  `has_ticket_for_call`, `detect_caller_intent` samples;
- WhatsApp drafting: final/clarification/outside/missing/past/locale variants,
  spoken date resolution, time normalisation, customer name, human date,
  business-hours state, recipient resolution/view;
- WhatsApp queue: insert/get/list/pending, atomic enqueue incl. duplicate and
  conflict outcomes, claim/touch/fence/complete, revise, set status,
  hold-before-submit, staff resolve (lease held vs expired), local ticket
  addressing and status update;
- sender sync: disabled tick, one `sent` tick through a stubbed channel seam,
  and a `ChannelSendUnavailable` tick that must end `failed`.

The database is a throwaway SQLite file set up exactly like the existing test
fixtures (`VOICE_AGENT_DB` + `storage.DB_PATH` + `storage.init_db()`); no live
store, no network. The channel seam and the tenant KB are stubbed in-process.
Only timestamps, the sender loop's random attempt token and lock-file detail
text are normalised.

`artifacts/slice5a_base.json` and `artifacts/slice5a_after.json` are
byte-identical (`cmp` clean), sha256
`96756430af99e46817a97a11a79aae0f0383f298c624714cfc6cc560d752b799`
for both.

### 4.3 Code movement

AST comparison against `c7628c9`: every top-level statement of the four
originals appears unchanged in exactly one part — 27/27 (`ticket`), 35/35
(`ticket_wa`), 31/31 (`storage.ticket_wa`), 45/45 (`audit`). `storage.ticket_wa`
and `audit` also keep statement order; in the other two only the two shared
definitions noted in §2 moved earlier. All comment-only gaps in the originals
are blank lines or header lines.

### 4.4 Gates

```
uvx ruff@0.16.8 check --select E9,F63,F7,F82 .   -> All checks passed!
bash scripts/check-internal-identifiers.sh       -> OK (both guards)
```

The project-default ruff selection on the changed files is also clean
(no F401/F811 in the new parts).

## 5. Tests and suite

- No existing test file changed (`git status -- tests/` empty); no test added,
  so the count is directly comparable.
- Pre-split tree: `1189 passed, 1 skipped in 29.23s`.
- Split tree: `1189 passed, 1 skipped in 34.59s`.
- `PYTHONPATH=<worktree> <venv>/bin/python -m pytest -q`, run alone (no other
  pytest or process using the fixed sqlite path).

## 6. What I could not verify

- **Audit against a real Postgres**: `_insert`, `_page`, `_deletion` and the
  middleware's psql path were not executed against a live/`psql_service` store.
  This OSS suite has no audit behavioural test (`tests/conftest.py` merely
  stubs `_submit`), so for `src/audit.py` the evidence is the API lock plus the
  full suite, not a behaviour fixture.
- **Real Meta transport**: `send_via_channel` was exercised only through a
  stubbed seam; `_whatsapp_binding` (psql) and the real
  `src.channels.whatsapp_meta.send_text` were never called.
- **Container/tenant runtime**: the fixture runs host-dev (no `TENANT_ID`
  container authority) except the explicitly stubbed business-hours block; no
  container image was built.
- **Lock/route registration order**: coverage of the audit middleware's
  `_enqueue` dispatch is by inspection and the suite; no new assertion was
  added (it would have changed the required suite count).

## 7. Commit

Split commit: `9ca95feeea8839512630345a3499d1bb9878e678`
(`refactor(tickets,audit): split ticket, ticket-wa and audit into source parts`).
This report is committed immediately after it.
