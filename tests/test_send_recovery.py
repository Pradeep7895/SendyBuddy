import base64
from email import policy
from email.parser import BytesParser
from unittest.mock import MagicMock
import pytest
from backend.app.services import send_operations
from backend.app.services.account_connections import account_connections
from backend.app.database.session import db_manager
from backend.app.models.ai_action import SendOperation
from backend.app.schemas.email import SendEmailRequest


def payload(request='first'):
    return {'request_id':request,'to':'test@example.com','subject':'Recovery test','body':'Synthetic content'}


def current():
    return account_connections.get(next(iter(account_connections._connections)))


def test_unknown_send_blocks_different_tab_request_id(authenticated_client,auth_provider):
    send=auth_provider[2].users().messages().send().execute
    send.side_effect=TimeoutError('private provider text')
    response=authenticated_client.post('/api/send',json=payload())
    assert response.status_code==502
    second=authenticated_client.post('/api/send',json=payload('another-tab'))
    assert second.status_code==409 and second.json()['detail']['status']=='unknown'
    assert send.call_count==1
    assert 'private' not in response.text


def test_confirmed_identical_send_requires_explicit_new_copy(authenticated_client,auth_provider):
    c=authenticated_client
    first=c.post('/api/send',json=payload()).json()
    assert first['status']=='sent'
    assert c.post('/api/send',json=payload()).json()['replayed'] is True
    assert c.post('/api/send',json=payload('tab-two')).status_code==409
    repeated=c.post('/api/send',json={**payload('intentional-new-copy'),'resend_of':first['operation_id']})
    assert repeated.status_code==200
    assert auth_provider[2].users().messages().send().execute.call_count==2


def test_reconcile_after_lost_response_never_resends(authenticated_client,auth_provider):
    c=authenticated_client
    messages=auth_provider[2].users().messages()
    messages.send().execute.side_effect=TimeoutError()
    result=c.post('/api/send',json=payload())
    operation=result.json()['detail']['operation_id']
    raw=messages.send.call_args.kwargs['body']['raw']
    parsed=BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(raw))
    assert parsed['Message-ID']==send_operations.outbound_message_id(operation)
    messages.list().execute.return_value={'messages':[]}
    unresolved=c.post(f'/api/send-operations/{operation}/reconcile')
    assert unresolved.json()['status']=='unknown'
    messages.list().execute.return_value={'messages':[{'id':'accepted'}]}
    messages.get().execute.return_value={'id':'accepted','threadId':'thread','labelIds':['SENT'],
       'payload':{'headers':[{'name':'Message-ID','value':parsed['Message-ID']}]}}
    recovered=c.post(f'/api/send-operations/{operation}/reconcile')
    assert recovered.status_code==200 and recovered.json()['status']=='confirmed'
    assert recovered.json()['result']['message_id']=='accepted'
    assert messages.send().execute.call_count==1
    assert c.get('/api/send-operations').json()['operations'][0]['status']=='confirmed'


def test_never_dispatched_operation_is_safe_to_retry(authenticated_client):
    from backend.app.core.account_context import account_scope
    with account_scope(current()):
        key,_=send_operations.begin_send(SendEmailRequest(**payload()))
    c=authenticated_client
    assert c.post(f'/api/send-operations/{key}/reconcile').json()['status']=='failed'
    assert c.post('/api/send',json=payload('new-attempt')).status_code==200


def test_send_status_is_account_scoped(authenticated_client):
    result=authenticated_client.post('/api/send',json=payload()).json()
    key=result['operation_id']
    with db_manager.get_session() as db:
        db.get(SendOperation,key).account_id='different-owner'
        db.commit()
    assert authenticated_client.get('/api/send-operations').json()['operations']==[]
    assert authenticated_client.post(f'/api/send-operations/{key}/reconcile').status_code==404


def test_draft_search_hit_is_not_delivery_confirmation(authenticated_client,auth_provider):
    messages=auth_provider[2].users().messages()
    messages.send().execute.side_effect=TimeoutError()
    key=authenticated_client.post('/api/send',json=payload()).json()['detail']['operation_id']
    messages.list().execute.return_value={'messages':[{'id':'draft'}]}
    messages.get().execute.return_value={'id':'draft','labelIds':['DRAFT'],
      'payload':{'headers':[{'name':'Message-ID','value':send_operations.outbound_message_id(key)}]}}
    assert authenticated_client.post(f'/api/send-operations/{key}/reconcile').json()['status']=='unknown'


def test_provider_acceptance_survives_confirmation_write_failure(authenticated_client, auth_provider, monkeypatch):
    original = send_operations.transition
    def fail_confirmation(key, status, result=None):
        if status == 'confirmed':
            raise RuntimeError('synthetic database outage after Gmail acceptance')
        return original(key, status, result)
    with monkeypatch.context() as patch:
        patch.setattr(send_operations, 'transition', fail_confirmation)
        response = authenticated_client.post('/api/send', json=payload())
    assert response.status_code == 502
    key = response.json()['detail']['operation_id']
    messages = auth_provider[2].users().messages()
    messages.list().execute.return_value = {'messages': [{'id': 'accepted'}]}
    messages.get().execute.return_value = {'id': 'accepted', 'labelIds': ['SENT'], 'payload': {
        'headers': [{'name': 'Message-ID', 'value': send_operations.outbound_message_id(key)}]}}
    assert authenticated_client.post(f'/api/send-operations/{key}/reconcile').json()['status'] == 'confirmed'
    assert authenticated_client.post('/api/send', json=payload('second-tab')).status_code == 409
    assert messages.send().execute.call_count == 1


def test_send_guard_survives_new_database_connection_and_login(authenticated_client, auth_provider):
    from conftest import start_login, finish_login
    client = authenticated_client
    messages = auth_provider[2].users().messages()
    messages.send().execute.side_effect = TimeoutError()
    key = client.post('/api/send', json=payload()).json()['detail']['operation_id']
    assert client.post('/auth/logout').status_code == 200
    client.headers.pop('X-CSRF-Token', None)
    db_manager.engine.dispose()
    assert finish_login(client, start_login(client)).status_code == 303
    client.headers['X-CSRF-Token'] = client.get('/auth/profile').json()['csrf_token']
    assert client.post('/api/send', json=payload('after-restart')).status_code == 409
    assert client.get('/api/send-operations').json()['operations'][0]['operation_id'] == key
    assert messages.send().execute.call_count == 1


def test_recovery_cannot_downgrade_saved_receipt(authenticated_client):
    from backend.app.core.account_context import account_scope
    first = authenticated_client.post('/api/send', json=payload()).json()
    with account_scope(current()):
        assert send_operations.transition(first['operation_id'], 'unknown')['status'] == 'confirmed'
        result = send_operations.transition(first['operation_id'], 'confirmed', {'local_record_saved': False})
    assert result['result']['local_record_saved'] is True
