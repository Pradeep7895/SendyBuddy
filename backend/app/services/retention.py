"""Local mail and AI history retention. No provider calls or task deletion."""
import asyncio
from datetime import datetime, timedelta, timezone
from contextlib import asynccontextmanager
from backend.app.database.session import db_manager
from backend.app.models.email import EmailModel
from backend.app.models.ai_action import AIAction
from backend.app.models.session import AuthSession, OAuthAttempt
from backend.app.core.logger import logger

RETENTION_DAYS = 30


def purge_history(*, account_id=None, now=None, all_history=False):
    if all_history and not account_id:
        raise ValueError('Manual deletion requires an account.')
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=RETENTION_DAYS)
    with db_manager.get_session() as db:
        mail = db.query(EmailModel)
        actions = db.query(AIAction)
        if account_id is not None:
            mail = mail.filter(EmailModel.account_id == account_id)
            actions = actions.filter(AIAction.account_id == account_id)
        if not all_history:
            mail = mail.filter(EmailModel.created_at < cutoff)
            actions = actions.filter(AIAction.created_at < int(cutoff.timestamp()))
        counts = {'local_emails': mail.delete(synchronize_session=False),
                  'ai_actions': actions.delete(synchronize_session=False)}
        if not all_history:
            db.query(OAuthAttempt).filter(OAuthAttempt.expires_at < int(now.timestamp())).delete()
            db.query(AuthSession).filter(AuthSession.expires_at < int(cutoff.timestamp())).delete()
        db.commit()
        return counts


@asynccontextmanager
async def retention_lifespan(app):
    async def sweep():
        try:
            await asyncio.to_thread(purge_history)
        except Exception:
            logger.error('Local history retention cleanup failed.')
    await sweep()
    async def recurring():
        while True:
            await asyncio.sleep(3600)
            await sweep()
    task = asyncio.create_task(recurring())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
