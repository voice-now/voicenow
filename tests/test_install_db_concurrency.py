"""Real-Postgres proof that two concurrent first signups cannot both win.

Skipped unless ``VN_TEST_DATABASE_URL`` points at a database with
``migrations/0001`` and ``migrations/0006`` applied (the docker compose stack
does this automatically). The default suite uses the store-contract test in
``test_install.py`` instead.

Run it against a fresh stack, before the first interactive signup:

    VN_TEST_DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:54521/postgres \
      .venv/bin/pytest -q tests/test_install_db_concurrency.py
"""

from __future__ import annotations

import json
import os
import threading
import uuid

import pytest

DSN = os.environ.get("VN_TEST_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not DSN, reason="VN_TEST_DATABASE_URL not set (real Postgres concurrency test)"
)


def _connect():
    import psycopg

    return psycopg.connect(DSN, autocommit=True)


def test_two_concurrent_first_signups_produce_one_owner():
    users = [str(uuid.uuid4()), str(uuid.uuid4())]
    results: dict[str, dict] = {}
    errors: list[BaseException] = []
    barrier = threading.Barrier(2)

    with _connect() as setup:
        already = setup.execute("select count(*) from public.install_claim").fetchone()[0]
        if already:
            pytest.skip("install already claimed; run against a fresh database")
        for user in users:
            setup.execute(
                "insert into public.profiles (id, email, full_name) values (%s, %s, %s)",
                (user, f"{user}@concurrency.test", "Concurrency Test"),
            )

    def signup(user: str) -> None:
        try:
            with _connect() as conn:
                barrier.wait(timeout=10)
                row = conn.execute(
                    "select public.claim_install_owner(%s::uuid, %s, %s, %s, false, %s)::text",
                    (user, "Concurrency Test", "retail", "concurrency-test", f"{user}@concurrency.test"),
                ).fetchone()[0]
                results[user] = json.loads(row)
        except BaseException as exc:  # noqa: BLE001 - asserted below
            errors.append(exc)

    threads = [threading.Thread(target=signup, args=(user,)) for user in users]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    try:
        assert not errors, errors
        statuses = sorted(result["status"] for result in results.values())
        assert statuses == ["claimed", "owner"], results
        owner = next(result for result in results.values() if result["status"] == "owner")

        with _connect() as check:
            tenant_count = check.execute(
                "select count(*) from public.tenants where owner_id = any(%s::uuid[])",
                (users,),
            ).fetchone()[0]
            claim = check.execute(
                "select tenant_id::text, claimed_by::text from public.install_claim where id"
            ).fetchone()
        assert tenant_count == 1
        assert claim is not None
        assert claim[0] == owner["tenant_id"]
        assert claim[1] == next(user for user, result in results.items() if result["status"] == "owner")
    finally:
        with _connect() as cleanup:
            cleanup.execute("delete from public.install_claim")
            cleanup.execute("delete from public.tenants where owner_id = any(%s::uuid[])", (users,))
            cleanup.execute("delete from public.profiles where id = any(%s::uuid[])", (users,))
