from unittest.mock import MagicMock

from backend.app.core.account_context import account_scope
from backend.app.database.session import db_manager
from backend.app.models.ai_action import AIAction, ActionEffect
from backend.app.models.task import TaskModel
from backend.app.services.action_approval import register_proposals
from backend.app.services.calendar_service import GoogleCalendarAPI
from test_action_approval import connection, meeting_proposal, task_proposal, approve, task_count
from conftest import start_login, finish_login


def test_uncertain_calendar_recovers_original_event_without_insert(authenticated_client, monkeypatch):
    client = authenticated_client
    calendar = connection(client).calendar
    monkeypatch.setattr(calendar, 'check_approved_slot_availability', lambda *args: True)
    create = MagicMock(side_effect=TimeoutError())
    monkeypatch.setattr(calendar, 'create_calendar_event', create)
    proposal = meeting_proposal(client)
    assert approve(client, proposal).json()['status'] == 'unknown'
    path = f"/api/ai-actions/{proposal['id']}/reconcile"
    get = MagicMock(return_value=None)
    monkeypatch.setattr(calendar, 'get_confirmed_event', get)
    assert client.post(path).json()['status'] == 'unknown'
    get.return_value = {'id': proposal['id'], 'mode': 'live'}
    assert client.post(path).json()['status'] == 'executed'
    get.assert_called_with(proposal['id'])
    create.assert_called_once()
    assert approve(client, meeting_proposal(client)).json()['status'] == 'blocked'
    create.assert_called_once()


def test_calendar_readback_rejects_cancelled_and_wrong_event(authenticated_client, monkeypatch):
    calendar = connection(authenticated_client).calendar
    monkeypatch.setattr(GoogleCalendarAPI, 'ensure_service', lambda self: True)
    calendar.service = MagicMock()
    execute = calendar.service.events().get().execute
    for response in ({'id': 'original', 'status': 'cancelled'}, {'id': 'other', 'status': 'confirmed'}):
        execute.return_value = response
        assert calendar.get_confirmed_event('original') is None
    execute.return_value = {'id': 'original', 'status': 'confirmed'}
    assert calendar.get_confirmed_event('original')['id'] == 'original'
    calendar.service.events().insert.assert_not_called()


def test_task_failure_rolls_back_task_and_effect(authenticated_client, monkeypatch):
    client = authenticated_client
    proposal = task_proposal(client, 'Atomic rollback task')
    before = task_count(client)
    with monkeypatch.context() as patch:
        patch.setattr(TaskModel, 'to_dict', MagicMock(side_effect=RuntimeError('synthetic fault')))
        assert approve(client, proposal).json()['status'] == 'failed'
    assert task_count(client) == before
    with db_manager.get_session() as db:
        assert db.query(ActionEffect).filter_by(action_id=proposal['id']).count() == 0
    assert approve(client, task_proposal(client, 'Atomic rollback task')).json()['status'] == 'executed'
    assert task_count(client) == before + 1


def test_task_identity_preserves_distinct_owners_and_deadlines(authenticated_client):
    client = authenticated_client
    before = task_count(client)
    def proposal(owner, due):
        with account_scope(connection(client)):
            return register_proposals('identity-email', [{'kind': 'task', 'payload': {
                'title': 'Shared task title', 'owner': owner, 'due_date': due}}])[0]
    for owner, due in [('Alice', '2035-01-01T10:00:00Z'), ('Bob', '2035-01-01T10:00:00Z'), ('Alice', '2035-01-02T10:00:00Z')]:
        assert approve(client, proposal(owner, due)).json()['status'] == 'executed'
    assert approve(client, proposal(' alice ', '2035-01-01T10:00:00Z')).json()['status'] == 'blocked'
    assert approve(client, proposal('Alice', '2035-01-01T15:30:00+05:30')).json()['status'] == 'blocked'
    assert task_count(client) == before + 3


def test_recovery_history_survives_signin_but_is_account_scoped(authenticated_client):
    client = authenticated_client
    proposal = task_proposal(client, 'Interrupted before task transaction')
    with db_manager.get_session() as db:
        db.get(AIAction, proposal['id']).status = 'executing'
        db.commit()
    assert client.post('/auth/logout').status_code == 200
    client.headers.pop('X-CSRF-Token', None)
    assert finish_login(client, start_login(client)).status_code == 303
    client.headers['X-CSRF-Token'] = client.get('/auth/profile').json()['csrf_token']
    assert any(a['id'] == proposal['id'] for a in client.get('/api/ai-actions').json()['actions'])
    path = f"/api/ai-actions/{proposal['id']}/reconcile"
    assert client.post(path).json()['status'] == 'failed'
    assert approve(client, proposal).status_code == 404
    with db_manager.get_session() as db:
        db.get(AIAction, proposal['id']).account_id = 'another-account'
        db.commit()
    assert client.post(path).status_code == 404
    assert client.get('/api/ai-actions').json()['actions'] == []


def test_calendar_recovery_error_does_not_disclose_provider_details(authenticated_client, monkeypatch):
    client = authenticated_client
    calendar = connection(client).calendar
    monkeypatch.setattr(calendar, 'check_approved_slot_availability', lambda *args: True)
    monkeypatch.setattr(calendar, 'create_calendar_event', MagicMock(side_effect=TimeoutError()))
    proposal = meeting_proposal(client)
    assert approve(client, proposal).json()['status'] == 'unknown'
    monkeypatch.setattr(calendar, 'get_confirmed_event', MagicMock(side_effect=RuntimeError('private details')))
    response = client.post(f"/api/ai-actions/{proposal['id']}/reconcile")
    assert response.status_code == 503 and 'private' not in response.text
