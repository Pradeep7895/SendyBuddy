from typing import Literal
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict
from backend.app.core.account_context import current_account
from backend.app.core.security import revoke_auth_session, clear_auth_cookie, SESSION_COOKIE
from backend.app.services.account_connections import account_connections
from backend.app.services.retention import purge_history

router = APIRouter(prefix='/api/privacy', tags=['Local privacy'])


class DeleteHistoryRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    confirmed: Literal[True]


@router.delete('/local-history')
def delete_history(payload: DeleteHistoryRequest, response: Response):
    account = current_account()
    try:
        counts = purge_history(account_id=account.subject, all_history=True)
        account.gmail.invalidate_cache()
        revoke_auth_session(account.session_id)
        account_connections.disconnect(account.session_id)
        clear_auth_cookie(response, SESSION_COOKIE)
        return {'status': 'deleted', **counts}
    except Exception:
        raise HTTPException(503, 'Local history deletion could not be confirmed. Please retry.') from None
