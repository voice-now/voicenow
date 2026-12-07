from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from src import storage, ticket_promises as p


NOW = datetime(2026, 11, 24, 4, tzinfo=timezone.utc)
OWNER = '10000000-0000-4000-8000-000000000001'
STAFF = '10000000-0000-4000-8000-000000000002'


@pytest.fixture
def ticket(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, 'DB_PATH', tmp_path / 'promises.sqlite')
    storage.init_db()
    return storage.insert_ticket('restaurant', 'call-example', '{"nama":"Pelanggan"}', tenant_id='business')


def create(ticket):
    return p.save('business', ticket, OWNER, 'owner', revision=0, assignee=STAFF,
                  due=NOW + timedelta(minutes=15), question='Tersedia meja untuk empat?', now=NOW)


def test_one_promise_per_request_and_one_reminder_for_two_workers(ticket):
    first = create(ticket)
    assert create(ticket)['id'] == first['id']
    after = NOW + timedelta(minutes=16)
    with ThreadPoolExecutor(2) as workers:
        assert sum(workers.map(lambda _: p.tick_due(now=after), range(2))) == 1
    assert p.tick_due(now=after) == 0
    notice = p.queue('business', STAFF, now=after)['items'][0]
    assert notice['overdue'] and notice['my_reminder'] and notice['assignee_id'] == STAFF
    assert not p.queue('business', OWNER, now=after)['items'][0]['my_reminder']


def test_decision_before_deadline_and_manual_evidence(ticket):
    row = create(ticket)
    row = p.answer('business', ticket, STAFF, 'staff', row['revision'], 'Buku reservasi',
                   'Ada meja jam 19.00. Apakah ingin saya pesan?', now=NOW)
    assert row['status'] == 'ready' and row['checked_at']
    assert p.tick_due(now=NOW + timedelta(hours=1)) == 0
    final = p.manual('business', ticket, STAFF, 'staff', row['revision'], now=NOW)
    assert final['status'] == 'manual' and final['history'][-1]['actor_id'] == STAFF
    assert storage.get_ticket_by_id(ticket)['status'] == 'open'
    assert p.queue('business', OWNER)['items'] == []


def test_response_loss_reuses_key_and_dispatch_is_not_delivery(ticket):
    row = create(ticket)
    row = p.answer('business', ticket, STAFF, 'staff', row['revision'], 'Admin reservasi', 'Penuh.', now=NOW)
    send = p.begin_send('business', ticket, STAFF, 'staff', row['revision'])
    replay = p.begin_send('business', ticket, STAFF, 'staff', row['revision'])
    assert send['send_key'] == replay['send_key']
    intent = {'id': 7, 'idempotency_key': send['send_key'], 'message': 'Penuh.', 'status': 'sent'}
    p.observe_intent('business', ticket, intent)
    final = p.observe_intent('business', ticket, intent)
    assert final['status'] == 'sent' and len([e for e in final['history'] if e['kind'] == 'sent']) == 1
    assert storage.get_ticket_by_id(ticket)['status'] == 'open'


def test_tenant_revision_and_assignee_fences(ticket):
    row = create(ticket)
    with pytest.raises(p.PromiseError) as exc:
        p.get('other', ticket)
    assert exc.value.status == 404
    with pytest.raises(p.PromiseError) as exc:
        p.answer('business', ticket, 'other-user', 'staff', row['revision'], 'Tim', 'Penuh.')
    assert exc.value.status == 403
    with pytest.raises(p.PromiseError) as exc:
        p.answer('business', ticket, STAFF, 'staff', 0, 'Tim', 'Penuh.')
    assert exc.value.status == 409


def test_reassign_reroutes_single_internal_reminder_and_other_ticket_is_independent(ticket):
    row = create(ticket)
    after = NOW + timedelta(minutes=20)
    assert p.tick_due(now=after) == 1
    row = p.save('business', ticket, OWNER, 'owner', revision=row['revision'], assignee=OWNER,
                 due=after+timedelta(minutes=5), question=row['question'], now=after)
    assert not p.queue('business', OWNER, now=after)['items'][0]['my_reminder']
    assert p.tick_due(now=after+timedelta(minutes=6)) == 0
    assert p.queue('business', OWNER, now=after+timedelta(minutes=6))['items'][0]['my_reminder']
    other = storage.insert_ticket('restaurant','second-call','{"nama":"Pelanggan"}',tenant_id='business')
    create(other)
    assert p.tick_due(now=after+timedelta(minutes=6)) == 1
    assert p.owns_reminder('business','call-example','primary') and not p.owns_reminder('other','call-example','primary')
    assert len([e for e in row['history'] if e['kind'] == 'overdue']) == 1


def test_queue_filters_and_matured_deadline_metrics(ticket):
    other = storage.insert_ticket('restaurant','another-call','{}',tenant_id='business')
    row = create(ticket)
    assert [r['ticket_id'] for r in p.queue('business',OWNER,view='unassigned',now=NOW)['items']] == [other]
    assert not p.queue('business',OWNER,view='mine',now=NOW)['items']
    assert p.queue('business',STAFF,view='mine',now=NOW)['items'][0]['id'] == row['id']
    assert not p.queue('business',STAFF,view='overdue',now=NOW)['items']
    ready = p.answer('business',ticket,STAFF,'staff',row['revision'],'Book','Table available', now=NOW)
    assert p.queue('business',STAFF,view='ready',now=NOW)['items'][0]['id'] == row['id']
    p.manual('business',ticket,STAFF,'staff',ready['revision'],now=NOW+timedelta(minutes=4))
    assert p.metrics('business',now=NOW)['due']==0
    metrics = p.metrics('business',now=NOW+timedelta(hours=1))
    assert (metrics['due'],metrics['final_on_time'],metrics['provider_received'])==(1,1,0)
    assert p.metrics('other',now=NOW+timedelta(hours=1))['due']==0


def test_business_status_only_leaves_one_customer_update_reminder(ticket):
    create(ticket)
    storage.update_ticket(ticket, status='confirmed',tenant_id='business')
    assert p.tick_due(now=NOW+timedelta(hours=1)) == 1
    assert p.tick_due(now=NOW+timedelta(hours=2)) == 0
    assert p.queue('business',STAFF,now=NOW+timedelta(hours=2))['items'][0]['my_reminder']
