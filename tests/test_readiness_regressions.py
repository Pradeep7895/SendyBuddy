from unittest.mock import MagicMock
from datetime import datetime, timezone
import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.core.config import settings
from backend.app.core.exceptions import RepositoryUnavailableError
from backend.app.repositories.task_repository import TaskDatabase, task_db
from backend.app.services.meeting_timezone import meeting_zone
from backend.app.graph.nodes.proposal_node import propose_actions_node


def test_task_read_outage_is_not_empty(direct_account):
    manager = MagicMock()
    manager.get_session().query.side_effect = RuntimeError('private-database-details')
    with pytest.raises(RepositoryUnavailableError):
        TaskDatabase(manager).get_all_tasks()


def test_task_endpoint_outage_and_recovery(authenticated_client, monkeypatch):
    original = task_db.get_all_tasks
    monkeypatch.setattr(task_db, 'get_all_tasks', MagicMock(side_effect=RepositoryUnavailableError('private details')))
    response = authenticated_client.get('/api/tasks')
    assert response.status_code == 503
    assert 'private' not in response.text
    monkeypatch.setattr(task_db, 'get_all_tasks', lambda **kwargs: [])
    assert authenticated_client.get('/api/tasks').json() == {'tasks': [], 'count': 0}


@pytest.mark.parametrize('zone', ['IST', 'ist', 'IsT', 'PST', 'pst', 'CET', 'cet', 'XYZ', 'xyz'])
def test_ambiguous_timezone_cannot_make_a_proposal(zone, monkeypatch):
    monkeypatch.setattr(settings, 'TIMEZONE', 'UTC')
    state = {'confidence': .9, 'intent': 'meeting', 'is_valid': True, 'subject': 'Review',
             'body': f'Meet at 10:00 {zone} with owner@example.com',
             'entities': {'dates': ['2099-01-05'], 'times': ['10:00'], 'duration': 30,
                          'attendees': ['owner@example.com']}}
    result = propose_actions_node(state)
    assert result['proposals'] == []
    assert result['warnings']


@pytest.mark.parametrize('marker,offset', [('UTC+05:30', 19800), ('utc+0530', 19800),
    ('GMT-04:00', -14400), ('10:00+05:30', 19800), ('Asia/Kolkata', 19800), ('asia/kolkata', 19800)])
def test_explicit_timezone_preserved(marker, offset):
    zone = meeting_zone(marker, 'UTC')
    assert datetime(2099, 1, 5, 10, tzinfo=zone).utcoffset().total_seconds() == offset


@pytest.mark.parametrize('date,time', [('2099-03-08', '02:30'), ('2099-11-01', '01:30')])
def test_dst_ambiguous_or_nonexistent_times_block(date, time, monkeypatch):
    monkeypatch.setattr(settings, 'TIMEZONE', 'America/New_York')
    state = {'confidence': .9, 'intent': 'meeting', 'subject': 'Review',
             'body': 'America/New_York owner@example.com',
             'entities': {'dates': [date], 'times': [time], 'duration': 30, 'attendees': ['owner@example.com']}}
    assert not propose_actions_node(state)['proposals']


def test_mail_detail_refresh_expiry_and_bounds(direct_account, monkeypatch):
    from backend.app.services import gmail_service
    gmail = direct_account.gmail
    gmail.is_authenticated = True
    gmail.service = MagicMock()
    get = gmail.service.users().messages().get().execute
    get.return_value = {'id': 'message'}
    now = [0.0]
    monkeypatch.setattr(gmail_service.time, 'monotonic', lambda: now[0])
    body = ['old']
    monkeypatch.setattr(gmail, '_parse_message_payload', lambda msg, folder: {'id': msg['id'], 'body': body[0]})
    assert gmail.get_email_full('message')['body'] == 'old'
    body[0] = 'new'
    gmail.invalidate_cache('inbox')
    assert gmail.get_email_full('message')['body'] == 'new'
    body[0] = 'expired'
    now[0] = 61
    assert gmail.get_email_full('message')['body'] == 'expired'
    gmail._full_cache_max_entries = 2
    for key in ['a', 'b', 'c']:
        gmail.get_email_full(key)
    assert len(gmail._full_email_cache) == 2
    gmail._full_cache_max_bytes = 20
    gmail.invalidate_cache()
    gmail.get_email_full('large')
    assert gmail._full_email_cache == {}
    gmail.logout()
    assert gmail._full_email_cache == {}


def test_deleted_mail_does_not_return_cached_summary(authenticated_client, monkeypatch):
    from backend.app.services.gmail_service import get_gmail_service
    from backend.app.services.account_connections import account_connections
    gmail = account_connections.get(next(iter(account_connections._connections))).gmail
    gmail._folder_cache['inbox'] = {'emails': [{'id': 'gone', 'body': 'stale'}]}
    monkeypatch.setattr(gmail, 'get_email_full', lambda key: None)
    assert authenticated_client.get('/api/emails/gone').status_code == 404


def test_readiness_database_failure_preserves_liveness(monkeypatch):
    from backend.app.api.endpoints import health
    with TestClient(app) as client:
        assert client.get('/health/ready').status_code == 200
        engine = MagicMock()
        engine.connect.side_effect = RuntimeError('private connection string')
        monkeypatch.setattr(health.db_manager, 'engine', engine)
        response = client.get('/health/ready')
        assert response.status_code == 503 and response.json() == {'status': 'unavailable'}
        assert response.headers['cache-control'] == 'no-store'
        assert client.get('/health/live').status_code == 200
