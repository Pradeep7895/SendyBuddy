"""Durable send outcomes and content guards across tabs and application sessions."""
from time import time
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from backend.app.core.account_context import current_account
from backend.app.database.session import db_manager
from backend.app.models.ai_action import SendOperation, SendContentGuard, OperationClaim
from backend.app.services.operations import digest


def view(op):
    return {'operation_id': op.id, 'status': op.status, 'created_at': op.created_at,
            'updated_at': op.updated_at, 'result': op.result}


def owned(db, operation_id):
    op = db.get(SendOperation, operation_id)
    if op is None or op.account_id != current_account().subject:
        raise HTTPException(404, 'Send operation not found.')
    return op


def conflict(op):
    raise HTTPException(409, {'code': 'already_sent' if op.status == 'confirmed' else 'send_unresolved',
                             'message': 'An identical send was already confirmed.' if op.status == 'confirmed' else 'An earlier attempt needs an outcome check. No message was resent.',
                             **view(op)})


def begin_send(payload):
    account = current_account().subject
    content = payload.model_dump(exclude={'request_id', 'resend_of'})
    fingerprint = digest(content)
    identity = payload.request_id or fingerprint
    key = digest([account, 'send', identity])
    guard_key = digest([account, 'send-content', fingerprint])
    with db_manager.get_session() as db:
        # Old reservations remain authoritative during upgrade.
        legacy = db.get(OperationClaim, key)
        if legacy is not None:
            if legacy.fingerprint != fingerprint or legacy.result is None:
                raise HTTPException(409, 'An earlier send attempt needs manual verification in Gmail. No message was resent.')
            return None, legacy.result
        previous = db.get(SendOperation, key)
        if previous:
            if previous.fingerprint != fingerprint:
                raise HTTPException(409, 'Operation key already used for different content.')
            if previous.status == 'confirmed':
                return previous.id, previous.result
            conflict(previous)
        guard = db.get(SendContentGuard, guard_key)
        if guard is not None:
            prior = owned(db, guard.operation_id)
            if prior.status not in {'confirmed', 'failed'}:
                conflict(prior)
            if prior.status == 'confirmed' and payload.resend_of != prior.id:
                conflict(prior)
            changed = db.query(SendContentGuard).filter_by(key=guard_key, operation_id=prior.id).update({'operation_id': key})
            if changed != 1:
                raise HTTPException(409, 'Another send request is being processed. Check delivery status.')
        else:
            if payload.resend_of:
                raise HTTPException(409, 'The original send operation does not match this message.')
            db.add(SendContentGuard(key=guard_key, operation_id=key))
        now = int(time())
        db.add(SendOperation(id=key, account_id=account, fingerprint=fingerprint,
                             status='pending', created_at=now, updated_at=now))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, 'Another send request is being processed. Check delivery status.') from None
    return key, None


def transition(operation_id, status, result=None):
    with db_manager.get_session() as db:
        op = owned(db, operation_id)
        if status == 'dispatching':
            changed = db.query(SendOperation).filter_by(id=op.id, status='pending').update(
                {'status': status, 'updated_at': int(time())}, synchronize_session=False)
            if changed != 1:
                raise HTTPException(409, 'Send operation is no longer pending.')
            db.commit()
            db.refresh(op)
            return view(op)
        # Lock the durable row before deciding whether a later outcome may replace it.
        db.query(SendOperation).filter_by(id=op.id).update(
            {'status': SendOperation.status}, synchronize_session=False)
        db.refresh(op)
        # Confirmation cannot be downgraded by a later failure handler.
        if op.status == 'confirmed' and status != 'confirmed':
            return view(op)
        if op.status == 'confirmed' and op.result and op.result.get('local_record_saved'):
            return view(op)
        if status == 'unknown' and op.status not in {'dispatching', 'unknown'}:
            return view(op)
        op.status, op.updated_at = status, int(time())
        if result is not None:
            op.result = result
        db.commit()
        return view(op)


def outbound_message_id(operation_id):
    return f'<sendybuddy.{operation_id}@sendybuddy.invalid>'


def list_operations(limit=50):
    with db_manager.get_session() as db:
        return [view(op) for op in db.query(SendOperation).filter_by(account_id=current_account().subject)
                .order_by(SendOperation.created_at.desc(), SendOperation.id).limit(limit).all()]


def reconcile(operation_id, gmail):
    with db_manager.get_session() as db:
        op = owned(db, operation_id)
        if op.status in {'confirmed', 'failed'}:
            return view(op)
        if op.status == 'pending':
            # Dispatch is only entered after its state change commits.
            changed = db.query(SendOperation).filter_by(id=op.id, status='pending').update(
                {'status': 'failed', 'updated_at': int(time()), 'result': {'reason': 'not_dispatched'}}, synchronize_session=False)
            db.commit()
            db.refresh(op)
            if changed:
                return view(op)
    found = gmail.find_sent_message(outbound_message_id(operation_id))
    if found:
        return transition(operation_id, 'confirmed', {'status': 'sent', 'mode': 'live',
                          'message_id': found['message_id'], 'thread_id': found.get('thread_id'),
                          'local_record_saved': False, 'operation_id': operation_id})
    # Search absence can reflect indexing delay. It never authorizes a retry.
    return transition(operation_id, 'unknown')
