from unittest.mock import MagicMock
import pytest
from backend.app.core.account_context import account_scope
from backend.app.repositories.email_repository import email_db
from test_action_approval import connection


def local(client, folder='trash', sender='me'):
    with account_scope(connection(client)):
        return email_db.create_email(recipient='synthetic@example.com', subject='Mailbox test', body='Synthetic', folder=folder, sender=sender)


def test_partial_batch_reports_each_item_and_deduplicates(authenticated_client, monkeypatch):
    client = authenticated_client
    a, b, c = [local(client, folder='inbox') for _ in range(3)]
    original = email_db.update_email_folder
    def update(pk, folder):
        if pk == b['db_id']:
            raise RuntimeError('private database diagnostic')
        return original(pk, folder)
    monkeypatch.setattr(email_db, 'update_email_folder', update)
    result = client.post('/api/emails/trash', json={'email_ids': [a['id'], b['id'], c['id'], a['id']]}).json()
    assert result['status'] == 'partial'
    assert result['confirmed_ids'] == [a['id'], c['id']]
    assert result['retryable_ids'] == [b['id']]
    assert len(result['outcomes']) == 3 and 'private' not in str(result)
    assert client.get('/api/emails/' + b['id']).json()['email']['folder'] == 'inbox'


@pytest.mark.parametrize('labels,expected', [(['SENT'], ['sent']), ([], ['archive']), (['INBOX','SENT'], ['inbox','sent'])])
def test_restore_reports_actual_gmail_labels(authenticated_client, auth_provider, monkeypatch, labels, expected):
    gmail = connection(authenticated_client).gmail
    monkeypatch.setattr(gmail, 'get_email_full', lambda key: {'id': key})
    messages = auth_provider[2].users().messages()
    messages.untrash().execute.return_value = {'id':'remote'}
    messages.get().execute.return_value = {'id':'remote', 'labelIds': labels}
    result = authenticated_client.post('/api/emails/restore', json={'email_ids':['remote']}).json()
    assert result['outcomes'][0]['folders'] == expected
    assert result['outcomes'][0]['status'] == 'confirmed'
    messages.modify.assert_not_called()


def test_delayed_labels_are_unconfirmed_and_cache_is_invalidated(authenticated_client, auth_provider, monkeypatch):
    gmail = connection(authenticated_client).gmail
    monkeypatch.setattr(gmail, 'get_email_full', lambda key: {'id':key})
    clear = MagicMock()
    monkeypatch.setattr(gmail, 'invalidate_cache', clear)
    messages = auth_provider[2].users().messages()
    messages.untrash().execute.return_value = {'id':'remote'}
    messages.get().execute.return_value = {'id':'remote', 'labelIds':['TRASH','SENT']}
    result = authenticated_client.post('/api/emails/restore', json={'email_ids':['remote']}).json()
    assert result['confirmed_ids'] == [] and result['retryable_ids'] == ['remote']
    assert result['outcomes'][0]['status'] == 'unconfirmed'
    clear.assert_called_once()


def test_mixed_delete_only_deletes_local_copies(authenticated_client, auth_provider, monkeypatch):
    client = authenticated_client
    record = local(client)
    monkeypatch.setattr(connection(client).gmail, 'get_email_full', lambda key: {'id':key})
    result = client.post('/api/emails/delete-permanent', json={'email_ids':[record['id'], 'remote']}).json()
    assert result['status'] == 'partial' and result['confirmed_ids'] == [record['id']]
    assert result['outcomes'][1]['status'] == 'rejected'
    assert result['retryable_ids'] == []
    auth_provider[2].users().messages().delete.assert_not_called()
    assert client.get('/api/emails/' + record['id']).status_code == 404


def test_local_sent_restore_and_scope(authenticated_client):
    client = authenticated_client
    sent = local(client)
    response = client.post('/api/emails/restore', json={'email_ids':[sent['id'], 'db-99999999']})
    result = response.json()
    assert result['outcomes'][0]['folders'] == ['sent']
    assert result['outcomes'][1]['status'] == 'rejected'
    assert client.get('/api/emails/' + sent['id']).json()['email']['can_delete_local'] is True
    assert client.post('/api/emails/delete-permanent', json={'email_ids':[sent['id']]}).json()['confirmed_ids'] == []
    assert client.post('/api/emails/restore', json={'email_ids':[sent['id']], 'target_folder':'inbox'}).status_code == 422
