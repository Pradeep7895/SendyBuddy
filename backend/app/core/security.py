import hashlib
import secrets
import time

from fastapi import HTTPException, Request, Response
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError

from backend.app.core.account_context import account_scope
from backend.app.core.config import settings, allowed_google_emails
from backend.app.database.session import db_manager
from backend.app.models.email import EmailModel, DeletedEmailModel
from backend.app.models.task import TaskModel
from backend.app.models.session import AuthSession, OAuthAttempt
from backend.app.services.account_connections import account_connections


SESSION_COOKIE = "sendybuddy_session"
OAUTH_COOKIE = "sendybuddy_oauth"
OAUTH_TTL_SECONDS = 600
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def token_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def set_auth_cookie(response: Response, name: str, value: str, max_age: int):
    response.set_cookie(
        name, value, max_age=max_age, httponly=True, samesite="lax",
        secure=settings.APP_ORIGIN.startswith("https://"), path="/"
    )


def clear_auth_cookie(response: Response, name: str):
    response.delete_cookie(
        name, httponly=True, samesite="lax",
        secure=settings.APP_ORIGIN.startswith("https://"), path="/"
    )


def begin_oauth_attempt():
    state = secrets.token_urlsafe(32)
    browser_token = secrets.token_urlsafe(32)
    code_verifier = secrets.token_urlsafe(64)
    nonce = secrets.token_urlsafe(32)
    now = int(time.time())
    with db_manager.get_session() as db:
        db.query(OAuthAttempt).filter(OAuthAttempt.expires_at <= now).delete()
        db.add(OAuthAttempt(
            state_hash=token_hash(state), browser_hash=token_hash(browser_token),
            code_verifier=code_verifier, nonce=nonce, expires_at=now + OAUTH_TTL_SECONDS
        ))
        db.commit()
    return state, browser_token, code_verifier, nonce


def consume_oauth_attempt(state: str, browser_token: str):
    if not state or not browser_token or len(state) > 128 or len(browser_token) > 128:
        return None
    now = int(time.time())
    with db_manager.get_session() as db:
        query = db.query(OAuthAttempt).filter(
            OAuthAttempt.state_hash == token_hash(state),
            OAuthAttempt.browser_hash == token_hash(browser_token),
            OAuthAttempt.expires_at > now,
        )
        attempt = query.first()
        if attempt is None:
            return None
        result = (attempt.code_verifier, attempt.nonce)
        # Only the first callback can consume an attempt, including concurrent callbacks.
        consumed = query.delete(synchronize_session=False)
        db.commit()
        return result if consumed == 1 else None


def _claim_legacy_records(db, subject: str, email: str):
    if not settings.LEGACY_DATA_OWNER_EMAIL or email != settings.LEGACY_DATA_OWNER_EMAIL:
        return
    # Unowned data predates account isolation. Only an explicitly configured, verified
    # legacy owner may claim it, and already-owned records are never reassigned.
    for model in (TaskModel, EmailModel):
        db.query(model).filter(model.account_id.is_(None)).update({model.account_id: subject})
    owned_ids = select(DeletedEmailModel.email_id).where(DeletedEmailModel.account_id == subject)
    db.query(DeletedEmailModel).filter(
        DeletedEmailModel.account_id.is_(None), DeletedEmailModel.email_id.in_(owned_ids)
    ).delete(synchronize_session=False)
    db.query(DeletedEmailModel).filter(DeletedEmailModel.account_id.is_(None)).update(
        {DeletedEmailModel.account_id: subject}
    )


def create_auth_session(claims: dict, previous_browser_session: str | None = None):
    session_token = secrets.token_urlsafe(32)
    session_id = token_hash(session_token)
    now = int(time.time())
    subject = claims["sub"]
    email = claims["email"].lower()
    expires_at = now + settings.SESSION_TTL_SECONDS
    with db_manager.get_session() as db:
        # Re-authentication revokes the same account's old connection and any session
        # replaced in this browser. Other users' sessions remain valid.
        db.query(AuthSession).filter(
            AuthSession.revoked.is_(False),
            or_(AuthSession.google_subject == subject, AuthSession.id == previous_browser_session)
        ).update({AuthSession.revoked: True})
        _claim_legacy_records(db, subject, email)
        db.add(AuthSession(
            id=session_id, google_subject=subject, email=email,
            name=str(claims.get("name") or claims["email"])[:255],
            csrf_token=secrets.token_urlsafe(32), created_at=now,
            expires_at=expires_at, revoked=False,
        ))
        db.commit()
    return session_token, session_id, expires_at


def revoke_auth_session(session_id: str):
    with db_manager.get_session() as db:
        db.query(AuthSession).filter(AuthSession.id == session_id).update({AuthSession.revoked: True})
        db.commit()


def optional_authenticated_user(request: Request):
    token = request.cookies.get(SESSION_COOKIE)
    if not token or len(token) > 128:
        return None

    session_id = token_hash(token)
    # A persisted DB session cannot authorize a different or restarted Google connection.
    account = account_connections.get(session_id)
    if account is None or not account.gmail.is_authenticated:
        return None
    try:
        with db_manager.get_session() as db:
            session = db.get(AuthSession, session_id)
            if session is None or session.revoked or session.expires_at <= int(time.time()):
                return None
            if (
                session.email not in allowed_google_emails()
                or session.google_subject != account.subject
            ):
                raise HTTPException(status_code=403, detail="Account is not authorized.")
            # A browser tab that still holds an earlier session's token must not
            # read data after another tab replaces the shared session cookie.
            csrf = request.headers.get("x-csrf-token")
            if request.method in SAFE_METHODS and csrf is not None and not secrets.compare_digest(
                csrf.encode("utf-8"), session.csrf_token.encode("utf-8")
            ):
                raise HTTPException(status_code=401, detail="Browser session changed.")
            return session
    except (SQLAlchemyError, ConnectionError):
        raise HTTPException(status_code=503, detail="Authentication service unavailable.")


async def require_authenticated_user(request: Request, response: Response):
    from starlette.concurrency import run_in_threadpool
    session = await run_in_threadpool(optional_authenticated_user, request)
    if session is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    response.headers["Cache-Control"] = "no-store"
    if request.method not in SAFE_METHODS:
        origin = request.headers.get("origin")
        csrf_token = request.headers.get("x-csrf-token", "")
        if (origin and origin != settings.APP_ORIGIN) or not secrets.compare_digest(
            csrf_token.encode("utf-8"), session.csrf_token.encode("utf-8")
        ):
            raise HTTPException(status_code=403, detail="Invalid CSRF token or request origin.")
    account = await run_in_threadpool(account_connections.get, session.id)
    if account is None or account.subject != session.google_subject:
        raise HTTPException(status_code=401, detail="Authentication required.")
    from backend.app.core.limits import check_budget
    check_budget(request, account.subject)
    with account_scope(account):
        if request.method in SAFE_METHODS:
            yield session
        else:
            # Serialize this connection's writes so history deletion cannot race
            # a send or approval that would recreate local records afterwards.
            async with account.write_lock:
                if await run_in_threadpool(account_connections.get, session.id) is None:
                    raise HTTPException(status_code=401, detail="Authentication required.")
                yield session
