def test_tenants_mine_lists_owner_tenants(monkeypatch):
    from unittest.mock import MagicMock
    import src.unified_server as us
    monkeypatch.setenv("SUPABASE_URL", "http://stub")
    monkeypatch.setattr(us, "_verify_jwt", lambda tok: {"sub": "user-1"})
    chain = MagicMock()
    chain.execute.return_value = MagicMock(data=[
        {"id": "t-active", "name": "Klinik", "vertical": "clinic", "status": "active", "updated_at": "2026-09-01"},
        {"id": "t-draft", "name": "Draft", "vertical": "villa", "status": "draft", "updated_at": "2026-08-01"},
    ])
    chain.eq.return_value = chain
    chain.neq.return_value = chain
    chain.order.return_value = chain
    table = MagicMock(); table.select.return_value = chain
    client = MagicMock(); client.table.return_value = table
    monkeypatch.setattr(us, "_rag_supabase", lambda: client)
    from fastapi.testclient import TestClient
    r = TestClient(us.app).get("/api/tenants/mine", headers={"Authorization": "Bearer t"})
    assert r.status_code == 200, r.text
    assert [t["id"] for t in r.json()["tenants"]] == ["t-active", "t-draft"]

def test_tenants_mine_no_token_401(monkeypatch):
    import src.unified_server as us
    monkeypatch.setenv("SUPABASE_URL", "http://stub")
    from fastapi.testclient import TestClient
    r = TestClient(us.app).get("/api/tenants/mine")
    assert r.status_code == 401
