from datetime import datetime, timezone
from time import time
from uuid import uuid4
from backend.app.services.operations import digest
from sqlalchemy.exc import IntegrityError

from fastapi import HTTPException
from pydantic import ValidationError

from backend.app.core.account_context import current_account
from backend.app.core.logger import logger
from backend.app.database.session import db_manager
from backend.app.models.ai_action import AIAction, ActionEffect, OperationClaim
from backend.app.models.task import TaskModel
from backend.app.schemas.action import MeetingProposal, TaskProposal
from backend.app.services.calendar_service import get_calendar_service


PROPOSAL_TTL_SECONDS = 15 * 60
ACTION_MODELS = {"meeting": MeetingProposal, "task": TaskProposal}


def _view(action: AIAction) -> dict:
    return {
        "id": action.id, "kind": action.kind, "payload": action.payload,
        "status": action.status, "created_at": action.created_at, "expires_at": action.expires_at,
        "result": action.result, "error": action.error,
    }


def _query(db, action_id: str):
    account = current_account()
    return db.query(AIAction).filter(
        AIAction.id == action_id,
        AIAction.account_id == account.subject,
        AIAction.session_id == account.session_id,
    )


def _owned(db, action_id: str) -> AIAction:
    action = _query(db, action_id).first()
    if action is None:
        raise HTTPException(status_code=404, detail="Action proposal not found.")
    return action


def register_proposals(email_id: str, candidates: list[dict]) -> list[dict]:
    """Persist review metadata only. The caller cannot supply an approval state."""
    account = current_account()
    now = int(time())
    proposals = []
    with db_manager.get_session() as db:
        # A fresh analysis supersedes earlier unapproved proposals for this email.
        db.query(AIAction).filter(
            AIAction.account_id == account.subject, AIAction.session_id == account.session_id,
            AIAction.email_id == email_id, AIAction.status == "pending",
        ).update({AIAction.status: "superseded"}, synchronize_session=False)
        for candidate in candidates:
            kind = candidate["kind"]
            model = ACTION_MODELS[kind]
            payload = model.model_validate(candidate["payload"]).model_dump(mode="json")
            action = AIAction(
                id=uuid4().hex, account_id=account.subject, session_id=account.session_id,
                email_id=email_id, kind=kind, payload=payload, status="pending",
                created_at=now, expires_at=now + PROPOSAL_TTL_SECONDS,
            )
            db.add(action)
            proposals.append(_view(action))
        db.commit()
    return proposals


def _transition(db, action_id: str, status: str):
    """Claim a pending action exactly once, before any external or database mutation."""
    now = int(time())
    query = _query(db, action_id)
    action = _owned(db, action_id)
    if action.status != "pending":
        return False, _view(action)
    if action.expires_at <= now:
        query.filter(AIAction.status == "pending").update({AIAction.status: "expired"}, synchronize_session=False)
        db.commit()
        return False, _view(_owned(db, action_id))
    changed = query.filter(AIAction.status == "pending", AIAction.expires_at > now).update(
        {AIAction.status: status}, synchronize_session=False
    )
    db.commit()
    return changed == 1, _view(_owned(db, action_id))


def _finish(action_id: str, status: str, result: dict | None = None, error: str | None = None):
    with db_manager.get_session() as db:
        changed = _query(db, action_id).filter(AIAction.status == "executing").update(
            {AIAction.status: status, AIAction.result: result, AIAction.error: error}, synchronize_session=False
        )
        if changed != 1:
            raise HTTPException(status_code=409, detail="Action execution status could not be confirmed.")
        db.commit()
        return _view(_owned(db, action_id))


def approve_action(action_id: str):
    with db_manager.get_session() as db:
        claimed, action = _transition(db, action_id, "executing")
    if not claimed:
        return action

    try:
        proposal = ACTION_MODELS[action["kind"]].model_validate(action["payload"])
    except (KeyError, ValidationError):
        return _finish(action_id, "blocked", error="The proposed action is no longer valid. Re-analyze the email.")

    with db_manager.get_session() as db:
        email_id = _owned(db, action_id).email_id

    if action["kind"] == "meeting":
        calendar = get_calendar_service()
        try:
            available = calendar.check_approved_slot_availability(proposal.start, proposal.end)
        except Exception:
            return _finish(action_id, "blocked", error="Live calendar availability could not be verified.")
        if not available:
            return _finish(action_id, "blocked", error="The approved time is no longer available. No invitation was sent.")
        if proposal.start <= datetime.now(timezone.utc):
            return _finish(action_id, "blocked", error="The approved start time has passed. No invitation was sent.")
        identity = proposal.start.timestamp()
        key = digest([current_account().subject, 'meeting', [email_id, identity]])
        try:
            with db_manager.get_session() as db:
                claimed = _query(db, action_id).filter(AIAction.status == 'executing').update(
                    {AIAction.status: 'executing'}, synchronize_session=False)
                if claimed != 1:
                    raise HTTPException(409, 'Action status changed before calendar dispatch.')
                if db.get(OperationClaim, key) or db.get(ActionEffect, key):
                    raise ValueError('An earlier attempt exists.')
                db.add(ActionEffect(key=key, account_id=current_account().subject, action_id=action_id,
                                    kind='meeting', status='dispatching'))
                db.commit()
        except (IntegrityError, ValueError):
            return _finish(action_id, "blocked", error="This meeting was already attempted. Check Calendar.")
        try:
            result = calendar.create_calendar_event(
                summary=proposal.summary, start_time=proposal.start, end_time=proposal.end,
                attendees=proposal.attendees, location=proposal.location, event_id=action_id,
            )
            if result.get("mode") != "live" or result.get("id") != action_id:
                raise RuntimeError("Unconfirmed calendar result.")
        except Exception:
            logger.warning("Approved calendar action could not be confirmed.")
            with db_manager.get_session() as db:
                effect = db.get(ActionEffect, key)
                effect.status = 'unknown'
                db.commit()
            return _finish(action_id, "unknown", error="Calendar outcome is unknown. Check the original operation in Delivery status. No retry will send another invitation.")
        with db_manager.get_session() as db:
            effect = db.get(ActionEffect, key)
            effect.status, effect.result = 'confirmed', {'id': result['id']}
            db.commit()
    else:
        try:
            identity = task_identity(proposal.model_dump(mode='json'))
            key = digest([current_account().subject, 'task', [email_id, identity]])
            legacy_key = digest([current_account().subject, 'task', [email_id, identity[0]]])
            with db_manager.get_session() as db:
                if db.get(ActionEffect, key) or db.get(OperationClaim, legacy_key):
                    raise ValueError('An earlier task attempt exists.')
                action_row = _owned(db, action_id)
                if action_row.status != 'executing':
                    raise HTTPException(409, 'Action status changed before task creation.')
                task = TaskModel(account_id=current_account().subject, email_id=email_id,
                                 status='pending', **proposal.model_dump())
                db.add(task)
                db.flush()
                result = task.to_dict()
                db.add(ActionEffect(key=key, account_id=current_account().subject, action_id=action_id,
                                    kind='task', status='confirmed', result={'task_id': task.id}))
                changed = _query(db, action_id).filter(AIAction.status == 'executing').update(
                    {AIAction.status: 'executed', AIAction.result: result}, synchronize_session=False)
                if changed != 1:
                    raise HTTPException(409, 'Action status changed before task creation.')
                db.commit()
                db.refresh(action_row)
                return _view(action_row)
        except (IntegrityError, ValueError):
            return _finish(action_id, 'blocked', error='This task was already attempted. Check Tasks.')
        except Exception:
            logger.warning("Approved task creation could not be confirmed.")
            return _finish(action_id, "failed", error="Task creation could not be confirmed. Check your task list before retrying.")
    return _finish(action_id, "executed", result=result)


def task_identity(payload):
    due = payload.get('due_date')
    if due:
        parsed = datetime.fromisoformat(due.replace('Z', '+00:00'))
        due = (parsed.astimezone(timezone.utc) if parsed.tzinfo else parsed).isoformat()
    return [' '.join(payload['title'].casefold().split()),
            ' '.join((payload.get('owner') or '').casefold().split()), due]


def list_action_history():
    with db_manager.get_session() as db:
        return [_view(a) for a in db.query(AIAction).filter_by(account_id=current_account().subject)
                .order_by(AIAction.created_at.desc(), AIAction.id).limit(50).all()]


def reconcile_action(action_id):
    with db_manager.get_session() as db:
        query = db.query(AIAction).filter_by(id=action_id, account_id=current_account().subject)
        # Serialize recovery with execution before inspecting the effect record.
        # A no-op UPDATE also works on SQLite, where SELECT FOR UPDATE does not.
        query.filter(AIAction.status.in_(['executing', 'unknown', 'failed'])).update(
            {AIAction.status: AIAction.status}, synchronize_session=False)
        action = query.first()
        if action is None:
            raise HTTPException(404, 'Action not found.')
        if action.status not in {'executing', 'unknown', 'failed'}:
            return _view(action)
        effect = db.query(ActionEffect).filter_by(action_id=action_id, account_id=current_account().subject).first()
        if effect and effect.status == 'confirmed':
            action.status, action.result, action.error = 'executed', effect.result, None
        elif effect and effect.kind == 'meeting':
            event = get_calendar_service().get_confirmed_event(effect.action_id)
            if event is None:
                action.status = 'unknown'
                action.error = 'Calendar has not confirmed this operation. No invitation was resent.'
            else:
                effect.status, effect.result = 'confirmed', {'id': event['id']}
                action.status, action.result, action.error = 'executed', event, None
        else:
            # Legacy reservations cannot be reconciled without provider/task evidence.
            identity = datetime.fromisoformat(action.payload['start']).timestamp() if action.kind == 'meeting' else task_identity(action.payload)[0]
            legacy = db.get(OperationClaim, digest([current_account().subject, action.kind, [action.email_id, identity]]))
            if legacy:
                action.status, action.error = 'unknown', 'Legacy operation requires manual outcome verification.'
            else:
                action.status, action.error = 'failed', 'No committed operation exists. Re-analyze and review a new proposal.'
        db.commit()
        return _view(action)


def dismiss_action(action_id: str):
    with db_manager.get_session() as db:
        _, action = _transition(db, action_id, "dismissed")
        return action
