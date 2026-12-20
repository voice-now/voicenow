"""Single-business install: config matrix, claim contract, invitations.

The concurrency test drives :func:`src.install.claim_install` from two threads
through a store that reproduces the Postgres contract of migration 0006: the
singleton ``install_claim`` row is the race breaker, and only the caller that
inserted it creates a tenant. It also asserts the Python layer performs exactly
one claim call per signup, so a check-then-insert pattern cannot creep back in.
A real-Postgres version lives in ``test_install_db_concurrency.py``.
"""

from __future__ import annotations

import json
import re
import threading
import uuid

import pytest

from src import install

UUID_RE = re.compile(r"'([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})'::uuid")
TRUE_FLAG = re.compile(r",\s*true\s*,")


class ConcurrentStore:
    """Minimal Postgres-shaped store for ``claim_install_owner``.

    ``claim_install_owner`` is atomic in Postgres: the primary key on
    ``install_claim`` serializes concurrent callers. This fake reproduces that
    exact arbitration (a lock on the singleton) so the concurrent test exercises
    the caller contract without a database.
    """

    def __init__(self, *, barrier: int | None = None) -> None:
        self.lock = threading.Lock()
        self.barrier = threading.Barrier(barrier) if barrier else None
        self.claim_user: str | None = None
        self.claim_tenant: str | None = None
        self.tenants: dict[str, str] = {}
        self.staff: dict[str, str] = {}
        self.calls: list[str] = []

    def __call__(self, sql: str) -> str:
        self.calls.append(sql)
        if "install_member_role" in sql:
            uid = UUID_RE.search(sql).group(1)
            with self.lock:
                if uid in self.tenants:
                    return json.dumps({"role": "owner", "tenant_id": self.tenants[uid]})
                if uid in self.staff:
                    return json.dumps({"role": "staff", "tenant_id": self.staff[uid]})
                return json.dumps({"role": "none", "tenant_id": None})
        if "claim_install_owner" in sql:
            uid = UUID_RE.search(sql).group(1)
            additional = bool(TRUE_FLAG.search(sql))
            if self.barrier is not None:
                self.barrier.wait(timeout=5)
            with self.lock:
                if uid in self.tenants:
                    return json.dumps({"status": "owner", "tenant_id": self.tenants[uid], "created": False})
                if not additional and self.claim_user is not None:
                    return json.dumps({"status": "claimed", "tenant_id": self.claim_tenant, "created": False})
                tenant = str(uuid.uuid5(uuid.NAMESPACE_URL, f"install:{uid}"))
                if not additional:
                    self.claim_user = uid
                    self.claim_tenant = tenant
                self.tenants[uid] = tenant
                return json.dumps({"status": "owner", "tenant_id": tenant, "created": True})
        if "join_install_staff" in sql:
            uid = UUID_RE.search(sql).group(1)
            with self.lock:
                if self.claim_tenant is None:
                    return json.dumps({"status": "unclaimed"})
                self.staff[uid] = self.claim_tenant
                return json.dumps({"status": "staff", "tenant_id": self.claim_tenant})
        raise AssertionError(f"unexpected SQL: {sql}")


class SameOwnerRaceStore(ConcurrentStore):
    """Reproduces two concurrent claim calls from the SAME account.

    Both requests pass the initial membership lookup before either commits.
    The winner inserts the singleton ``install_claim`` row and creates the
    tenant; the loser's ``claim_install_owner`` call returns ``claimed`` (as
    the Postgres insert-conflict branch does). A later membership lookup must
    then see the committed owner so the loser resolves as owner, not refused.
    """

    def __call__(self, sql: str) -> str:
        self.calls.append(sql)
        if "install_member_role" in sql:
            uid = UUID_RE.search(sql).group(1)
            with self.lock:
                if uid in self.tenants:
                    return json.dumps({"role": "owner", "tenant_id": self.tenants[uid]})
                return json.dumps({"role": "none", "tenant_id": None})
        if "claim_install_owner" in sql:
            uid = UUID_RE.search(sql).group(1)
            if self.barrier is not None:
                self.barrier.wait(timeout=5)
            with self.lock:
                if self.claim_user is not None:
                    return json.dumps({"status": "claimed", "tenant_id": self.claim_tenant, "created": False})
                tenant = str(uuid.uuid5(uuid.NAMESPACE_URL, f"install:{uid}"))
                self.claim_user = uid
                self.claim_tenant = tenant
                self.tenants[uid] = tenant
                return json.dumps({"status": "owner", "tenant_id": tenant, "created": True})
        raise AssertionError(f"unexpected SQL: {sql}")


@pytest.fixture(autouse=True)
def _default_install_env(monkeypatch):
    for name in (
        "PUBLIC_SIGNUP_MODE",
        "ALLOW_ADDITIONAL_TENANTS",
        "INSTALL_BUSINESS_NAME",
        "INSTALL_BUSINESS_SLUG",
        "INSTALL_BUSINESS_VERTICAL",
        "SMTP_HOST",
    ):
        monkeypatch.delenv(name, raising=False)


def _uid() -> str:
    return str(uuid.uuid4())


# ---------------------------------------------------------------------------
# Configuration matrix
# ---------------------------------------------------------------------------


def test_defaults_are_single_business(monkeypatch):
    assert install.signup_mode() == "owner_only"
    assert install.allow_additional_tenants() is False
    assert install.business_name() == "Voice Now"
    assert install.business_slug() == "voice-now"
    assert install.business_vertical() == "retail"


def test_invalid_mode_fails_safe_to_owner_only(monkeypatch):
    monkeypatch.setenv("PUBLIC_SIGNUP_MODE", "anything-else")
    assert install.signup_mode() == "owner_only"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("1", True), ("true", True), ("yes", True), ("on", True), ("0", False), ("false", False), ("", False)],
)
def test_allow_additional_tenants_parsing(monkeypatch, raw, expected):
    monkeypatch.setenv("ALLOW_ADDITIONAL_TENANTS", raw)
    assert install.allow_additional_tenants() is expected


def test_business_identity_is_install_derived_not_email(monkeypatch):
    monkeypatch.setenv("INSTALL_BUSINESS_NAME", "Puncak Villa")
    assert install.business_name() == "Puncak Villa"
    assert install.business_slug() == "puncak-villa"
    monkeypatch.setenv("INSTALL_BUSINESS_SLUG", "puncak")
    assert install.business_slug() == "puncak"


@pytest.mark.parametrize(
    ("claimed", "mode", "additional", "open_"),
    [
        (False, "owner_only", False, True),
        (True, "owner_only", False, False),
        (True, "staff", False, True),
        (True, "disabled", False, False),
        (False, "disabled", False, False),
        (True, "owner_only", True, True),
    ],
)
def test_signup_open_matrix(monkeypatch, claimed, mode, additional, open_):
    monkeypatch.setenv("PUBLIC_SIGNUP_MODE", mode)
    monkeypatch.setenv("ALLOW_ADDITIONAL_TENANTS", "true" if additional else "false")
    row = {
        "claimed": claimed,
        "business_name": "Acme" if claimed else None,
        "tenant_id": _uid() if claimed else None,
        "tenant_count": 1 if claimed else 0,
    }
    monkeypatch.setattr(install, "_service", lambda sql: json.dumps(row))
    state = install.install_state()
    assert state.signup_open is open_
    assert state.claimed is claimed


# ---------------------------------------------------------------------------
# Claim policy
# ---------------------------------------------------------------------------


def test_owner_only_second_signup_is_refused(monkeypatch):
    monkeypatch.setattr(install, "_service", ConcurrentStore())
    first = install.claim_install(_uid(), "owner@example.com")
    second = install.claim_install(_uid(), "staff@example.com")
    assert first["status"] == "owner"
    assert second["status"] == "refused"
    assert "invitation" in second["message"].lower()


def test_staff_mode_joins_the_existing_business(monkeypatch):
    monkeypatch.setenv("PUBLIC_SIGNUP_MODE", "staff")
    store = ConcurrentStore()
    monkeypatch.setattr(install, "_service", store)
    first = install.claim_install(_uid(), "owner@example.com")
    second = install.claim_install(_uid(), "staff@example.com")
    assert first["status"] == "owner"
    assert second["status"] == "staff"
    assert second["tenant_id"] == first["tenant_id"]
    assert len(store.staff) == 1
    assert len(store.tenants) == 1


def test_disabled_mode_makes_no_store_call(monkeypatch):
    monkeypatch.setenv("PUBLIC_SIGNUP_MODE", "disabled")
    store = ConcurrentStore()
    monkeypatch.setattr(install, "_service", store)
    result = install.claim_install(_uid(), "someone@example.com")
    assert result["status"] == "disabled"
    assert [sql for sql in store.calls if "claim_install_owner" in sql] == []


def test_additional_tenants_restores_legacy_behaviour(monkeypatch):
    monkeypatch.setenv("ALLOW_ADDITIONAL_TENANTS", "true")
    store = ConcurrentStore()
    monkeypatch.setattr(install, "_service", store)
    first = install.claim_install(_uid(), "one@example.com")
    second = install.claim_install(_uid(), "two@example.com")
    assert first["status"] == "owner" and second["status"] == "owner"
    assert first["tenant_id"] != second["tenant_id"]
    assert store.claim_user is None  # the singleton is never written
    assert len(store.tenants) == 2


def test_claim_is_idempotent_for_the_owner(monkeypatch):
    store = ConcurrentStore()
    monkeypatch.setattr(install, "_service", store)
    uid = _uid()
    first = install.claim_install(uid, "owner@example.com")
    again = install.claim_install(uid, "owner@example.com")
    assert first["status"] == again["status"] == "owner"
    assert first["tenant_id"] == again["tenant_id"]
    assert len(store.tenants) == 1


def test_existing_members_keep_access_when_public_signup_is_disabled(monkeypatch):
    monkeypatch.setenv("PUBLIC_SIGNUP_MODE", "staff")
    store = ConcurrentStore()
    monkeypatch.setattr(install, "_service", store)
    owner_id, staff_id = _uid(), _uid()
    assert install.claim_install(owner_id, "owner@example.com")["status"] == "owner"
    assert install.claim_install(staff_id, "staff@example.com")["status"] == "staff"

    # A later sign-in must not be refused just because the operator closed
    # public signup after the team was created.
    monkeypatch.setenv("PUBLIC_SIGNUP_MODE", "disabled")
    assert install.claim_install(staff_id, "staff@example.com")["status"] == "staff"
    assert install.claim_install(owner_id, "owner@example.com")["status"] == "owner"


def test_concurrent_first_signup_exactly_one_owner(monkeypatch):
    """Two simultaneous first signups: one owner, one refusal, one tenant.

    This is the race the requirement calls out. Both threads reach the store at
    the same instant (barrier); the singleton claim row is what decides. If the
    Python layer ever regressed to check-then-insert, both would report owner
    or the store would see a pre-check query — this test fails in both cases.
    """
    monkeypatch.setenv("PUBLIC_SIGNUP_MODE", "owner_only")
    store = ConcurrentStore(barrier=2)
    monkeypatch.setattr(install, "_service", store)
    users = [_uid(), _uid()]
    results: dict[int, dict] = {}
    errors: list[BaseException] = []

    def signup(index: int) -> None:
        try:
            results[index] = install.claim_install(users[index], f"user{index}@example.com")
        except BaseException as exc:  # noqa: BLE001 - surfaced by the assertion below
            errors.append(exc)

    threads = [threading.Thread(target=signup, args=(i,)) for i in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert not errors
    assert len(results) == 2
    statuses = sorted(result["status"] for result in results.values())
    assert statuses == ["owner", "refused"]
    assert len(store.tenants) == 1
    claim_calls = [sql for sql in store.calls if "claim_install_owner" in sql]
    assert len(claim_calls) == 2  # exactly one atomic claim call per signup
    owners = [result for result in results.values() if result["status"] == "owner"]
    assert owner_tenant(owners[0]) == store.claim_tenant


def test_concurrent_same_owner_claim_is_idempotent(monkeypatch):
    """A duplicate concurrent claim by the winning owner stays an owner.

    The race loser gets ``claimed`` from the insert-conflict branch, but the
    committed membership row proves the caller is the owner. It must resolve
    to the same tenant (never ``refused``), so the client does not sign the
    new owner out or bounce them to ``/login``.
    """
    monkeypatch.setenv("PUBLIC_SIGNUP_MODE", "owner_only")
    store = SameOwnerRaceStore(barrier=2)
    monkeypatch.setattr(install, "_service", store)
    uid = _uid()
    results: dict[int, dict] = {}
    errors: list[BaseException] = []

    def claim(index: int) -> None:
        try:
            results[index] = install.claim_install(uid, "owner@example.com")
        except BaseException as exc:  # noqa: BLE001 - surfaced by the assertion below
            errors.append(exc)

    threads = [threading.Thread(target=claim, args=(i,)) for i in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert not errors
    assert len(results) == 2
    assert [result["status"] for result in results.values()] == ["owner", "owner"]
    assert {str(result["tenant_id"]) for result in results.values()} == {store.claim_tenant}
    assert len(store.tenants) == 1
    claim_calls = [sql for sql in store.calls if "claim_install_owner" in sql]
    assert len(claim_calls) == 2


def test_different_second_user_after_claim_is_still_refused(monkeypatch):
    monkeypatch.setenv("PUBLIC_SIGNUP_MODE", "owner_only")
    store = ConcurrentStore()
    monkeypatch.setattr(install, "_service", store)
    owner = install.claim_install(_uid(), "owner@example.com")
    second = install.claim_install(_uid(), "second@example.com")
    assert owner["status"] == "owner"
    assert second["status"] == "refused"
    assert "invitation" in second["message"].lower()


def owner_tenant(result: dict) -> str:
    return str(result["tenant_id"])


# ---------------------------------------------------------------------------
# Invitation tokens
# ---------------------------------------------------------------------------


def test_invite_token_is_random_and_only_the_hash_is_stored(monkeypatch):
    first_raw, first_hash, expires = install.new_invite_token()
    second_raw, second_hash, _ = install.new_invite_token()
    assert first_raw != second_raw
    assert first_hash != second_hash
    assert len(first_raw) >= 32
    assert first_hash == install.hash_invite_token(first_raw)
    assert first_raw not in first_hash
    assert expires.tzinfo is not None


def test_email_delivery_is_reported_as_unconfigured(monkeypatch):
    assert install.email_delivery_configured() is False
    assert install.send_invite_email("staff@example.com", "Acme", "http://localhost:3001/invite/x") is False


def test_invite_link_uses_public_base(monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://voice.example.com/")
    assert install.invite_link("abc") == "https://voice.example.com/invite/abc"


def test_verify_invite_token_returns_pending_row(monkeypatch):
    token, digest, _ = install.new_invite_token()
    seen: list[str] = []

    def service(sql: str) -> str:
        seen.append(sql)
        return json.dumps({"status": "pending", "email": "s@example.com", "business": "Acme", "tenant_id": _uid()})

    monkeypatch.setattr(install, "_service", service)
    found = install.verify_invite_token(token)
    assert found["status"] == "pending"
    assert digest in seen[0]
    assert token not in seen[0]
