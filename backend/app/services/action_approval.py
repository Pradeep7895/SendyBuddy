from datetime import datetime, timezone
from time import time
from uuid import uuid4
from backend.app.services.operations import reserve

from fastapi import HTTPException
from pydantic import ValidationError

from backend.app.core.account_context import current_account
from backend.app.core.logger import logger
from backend.app.database.session import db_manager
from backend.app.models.ai_action import AIAction
from backend.app.repositories.task_repository import task_db
from backend.app.schemas.action import MeetingProposal, TaskProposal
from backend.app.services.calendar_service import get_calendar_service


PROPOSAL_TTL_SECONDS = 15 * 60
ACTION_MODELS = {"meeting": MeetingProposal, "task": TaskProposal}


def _view(action: AIAction) -> dict:
    return {
        "id": action.id, "kind": action.kind, "payload": action.payload,
        "status": action.status, "expires_at": action.expires_at,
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

    def claim_effect(identity):
        try:
            reserve(action["kind"], [email_id, identity], identity)
            return True
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
            return False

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
        if not claim_effect(proposal.start.timestamp()):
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
            return _finish(action_id, "failed", error="Calendar execution could not be confirmed. Check your calendar before proposing another invitation.")
    else:
        try:
            if not claim_effect(" ".join(proposal.title.casefold().split())):
                return _finish(action_id, "blocked", error="This task was already attempted. Check Tasks.")
            result = task_db.create_task(**proposal.model_dump(), email_id=email_id, status="pending")
        except Exception:
            logger.warning("Approved task creation could not be confirmed.")
            return _finish(action_id, "failed", error="Task creation could not be confirmed. Check your task list before retrying.")
    return _finish(action_id, "executed", result=result)


def dismiss_action(action_id: str):
    with db_manager.get_session() as db:
        _, action = _transition(db, action_id, "dismissed")
        return action
