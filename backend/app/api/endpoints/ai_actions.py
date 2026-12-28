import re
from fastapi import APIRouter, HTTPException

from backend.app.schemas.action import ActionApprovalRequest
from backend.app.services.action_approval import approve_action, dismiss_action, list_action_history, reconcile_action


router = APIRouter(prefix="/api/ai-actions", tags=["AI Action Review"])


@router.get('')
def history():
    return {'actions': list_action_history()}


@router.post('/{action_id}/reconcile')
def reconcile(action_id: str):
    if not re.fullmatch(r'[a-f0-9]{32}', action_id):
        raise HTTPException(404, 'Action not found.')
    try:
        return reconcile_action(action_id)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, 'Action outcome could not be verified. No action was repeated.') from None


@router.post("/{action_id}/approve")
def approve_proposal(action_id: str, approval: ActionApprovalRequest):
    return approve_action(action_id)


@router.post("/{action_id}/dismiss")
def dismiss_proposal(action_id: str):
    return dismiss_action(action_id)
