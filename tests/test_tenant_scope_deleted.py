"""LF-106: owner requests never resolve to a deleted business."""
from src import tenant_scope


def test_resolver_skips_deleted_businesses(monkeypatch):
    monkeypatch.delenv('VN_TENANT_RUNTIME', raising=False)
    monkeypatch.setenv('SUPABASE_URL', 'http://sb.local')
    monkeypatch.setattr(tenant_scope, '_sub_from_request', lambda request: '11111111-1111-4111-8111-111111111111')
    seen = []
    monkeypatch.setattr(tenant_scope, '_psql_with_retry',
                        lambda sql: seen.append(sql) or '22222222-2222-4222-8222-222222222222\n')
    assert tenant_scope.resolve_tenant_strict(object()) == '22222222-2222-4222-8222-222222222222'
    assert "status <> 'deleted'" in seen[0]
