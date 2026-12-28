from datetime import datetime, timedelta, timezone
from backend.app.database.session import db_manager
from backend.app.models.email import EmailModel
from backend.app.models.ai_action import AIAction, OperationClaim
from backend.app.services.retention import purge_history


def add_history(db, account, age, suffix):
    now = datetime.now(timezone.utc)
    email = EmailModel(account_id=account, recipient='synthetic@example.com', subject='Private synthetic', body='Synthetic content', created_at=now-timedelta(days=age))
    action = AIAction(id=suffix, account_id=account, session_id='test', email_id='mail', kind='task', payload={'title':'Synthetic'}, status='executed', created_at=int((now-timedelta(days=age)).timestamp()), expires_at=0)
    db.add_all([email, action])


def test_retention_expires_only_old_history():
    with db_manager.get_session() as db:
        add_history(db, 'retention-a', 31, 'old-a')
        add_history(db, 'retention-a', 29, 'new-a')
        db.add(OperationClaim(key='retained-operation', fingerprint='synthetic'))
        db.commit()
    purge_history()
    with db_manager.get_session() as db:
        assert db.get(AIAction, 'old-a') is None
        assert db.get(AIAction, 'new-a') is not None
        assert db.query(EmailModel).filter_by(account_id='retention-a').count() == 1
        assert db.get(OperationClaim, 'retained-operation') is not None


def test_manual_delete_is_account_scoped_and_signs_out(authenticated_client):
    from backend.app.services.account_connections import account_connections
    account = account_connections.get(next(iter(account_connections._connections)))
    with db_manager.get_session() as db:
        add_history(db, account.subject, 0, 'manual-owner')
        add_history(db, 'different-account', 0, 'manual-other')
        db.commit()
    response = authenticated_client.request('DELETE', '/api/privacy/local-history', json={'confirmed': True})
    assert response.status_code == 200
    assert authenticated_client.get('/api/tasks').status_code == 401
    with db_manager.get_session() as db:
        assert db.get(AIAction, 'manual-owner') is None
        assert db.get(AIAction, 'manual-other') is not None
        assert db.query(EmailModel).filter_by(account_id=account.subject).count() == 0
        assert db.query(EmailModel).filter_by(account_id='different-account').count() == 1


def test_manual_delete_requires_confirmation_and_csrf(authenticated_client):
    assert authenticated_client.request('DELETE', '/api/privacy/local-history', json={'confirmed': False}).status_code == 422
    assert authenticated_client.request('DELETE', '/api/privacy/local-history', json={'confirmed': True}, headers={'X-CSRF-Token':'wrong'}).status_code == 403
