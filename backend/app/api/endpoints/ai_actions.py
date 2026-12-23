from fastapi import APIRouter

from backend.app.schemas.action import ActionApprovalRequest
from backend.app.services.action_approval import approve_action, dismiss_action


router = APIRouter(prefix="/api/ai-actions", tags=["AI Action Review"])


@router.post("/{action_id}/approve")
async def approve_proposal(action_id: str, approval: ActionApprovalRequest):
    return approve_action(action_id)


@router.post("/{action_id}/dismiss")
async def dismiss_proposal(action_id: str):
    return dismiss_action(action_id)
