from datetime import datetime, timezone
import time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from googleapiclient.discovery import build

from backend.app.core.config import settings, allowed_google_emails
from backend.app.core.logger import logger
from backend.app.core.security import (
    SESSION_COOKIE, OAUTH_COOKIE, OAUTH_TTL_SECONDS,
    begin_oauth_attempt, consume_oauth_attempt, create_auth_session,
    revoke_auth_session, set_auth_cookie, clear_auth_cookie,
    optional_authenticated_user, require_authenticated_user, token_hash,
)
from backend.app.services.gmail_service import GooglePermissionsError, oauth_gmail
from backend.app.services.account_connections import account_connections
from backend.app.repositories.task_repository import task_db
from backend.app.utils.ai_client import ai_client
from backend.app.core.ai_privacy import approved_destination

router = APIRouter(tags=["Authentication & OAuth"])


@router.get("/auth/status")
def get_system_status(response: Response, user=Depends(optional_authenticated_user)):
    """Expose only application login status to an unauthenticated browser."""
    response.headers["Cache-Control"] = "no-store"
    account = account_connections.get(user.id) if user is not None else None
    if account is None:
        return {"authenticated": False, "gmail_authenticated": False}
    return {
        "authenticated": True,
        "gmail_authenticated": account.gmail.is_authenticated,
        "calendar_authenticated": account.calendar.ensure_service(),
        "database_connected": task_db.is_connected,
        "database_fallback": task_db.using_fallback,
        "ai_engine_configured": ai_client.is_configured(),
        "ai_engine_model": settings.GENERATIVE_ENGINE_MODEL,
        "external_ai_origin": approved_destination(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/auth/url")
def get_oauth_authorization_url(request: Request, response: Response):
    """Start an OAuth transaction from the configured frontend."""
    if request.headers.get("origin") != settings.APP_ORIGIN:
        raise HTTPException(status_code=403, detail="Request origin is not authorized.")
    if not allowed_google_emails():
        raise HTTPException(status_code=503, detail="The authorized Google account has not been configured.")
    try:
        state, browser_token, verifier, nonce = begin_oauth_attempt()
        url = oauth_gmail.get_auth_url(state, verifier, nonce)
    except Exception:
        logger.warning("Could not start Google authentication.")
        raise HTTPException(status_code=503, detail="Google authentication is unavailable.")
    set_auth_cookie(response, OAUTH_COOKIE, browser_token, OAUTH_TTL_SECONDS)
    response.headers["Cache-Control"] = "no-store"
    return {"authorization_url": url}


@router.get("/auth/profile")
@router.get("/api/auth/profile")
def get_user_profile(response: Response, user=Depends(require_authenticated_user)):
    response.headers["Cache-Control"] = "no-store"
    return {
        "authenticated": True,
        "email": user.email,
        "name": user.name,
        "initials": "".join(part[0].upper() for part in user.name.split()[:2]) or "U",
        "status": "connected",
        "csrf_token": user.csrf_token,
        "session_marker": token_hash("browser-session:" + user.id),
        "session_expires_in": max(0, user.expires_at - int(time.time())),
    }


@router.post("/auth/activity")
def session_activity(user=Depends(require_authenticated_user)):
    # Only an explicit, CSRF-checked interaction can extend the idle window.
    if not account_connections.touch(user.id):
        raise HTTPException(401, "Session expired.")
    return {"active": True}


@router.post("/auth/logout")
@router.post("/api/auth/logout")
def logout(response: Response, user=Depends(require_authenticated_user)):
    try:
        with account_connections.session_changes():
            revoke_auth_session(user.id)
            account_connections.disconnect(user.id)
    except Exception:
        logger.error("Could not revoke application session.")
        raise HTTPException(status_code=503, detail="Could not sign out. Please retry.")
    clear_auth_cookie(response, SESSION_COOKIE)
    clear_auth_cookie(response, OAUTH_COOKIE)
    response.headers["Cache-Control"] = "no-store"
    return {"status": "success", "message": "Successfully logged out."}


def callback_response(error: Optional[str] = None):
    location = settings.APP_ORIGIN + "/"
    if error:
        location += f"?auth_error={error}"
    response = RedirectResponse(location, status_code=303)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    clear_auth_cookie(response, OAUTH_COOKIE)
    return response


@router.get("/auth/callback")
@router.get("/oauth2callback")
def oauth2_callback(
    request: Request, code: Optional[str] = None,
    state: Optional[str] = None, error: Optional[str] = None,
):
    """Complete a single-use OAuth transaction and establish an application session."""
    stage = "state_validation"
    try:
        attempt = consume_oauth_attempt(state or "", request.cookies.get(OAUTH_COOKIE, ""))
        if attempt is None:
            return callback_response("invalid_state")
        if error or not code:
            return callback_response("cancelled")
        verifier, nonce = attempt
        stage = "token_exchange_and_identity_verification"
        credentials, claims = oauth_gmail.exchange_oauth_code(code, state, verifier, nonce)
        email = claims["email"].lower()
        if email not in allowed_google_emails():
            return callback_response("unauthorized")
        stage = "gmail_profile"
        service = build("gmail", "v1", credentials=credentials)
        gmail_profile = service.users().getProfile(userId="me").execute()
        if gmail_profile.get("emailAddress", "").lower() != email:
            return callback_response("unauthorized")
        old_token = request.cookies.get(SESSION_COOKIE)
        previous_session = token_hash(old_token) if old_token and len(old_token) <= 128 else None
        stage = "session_creation"
        with account_connections.session_changes():
            session_token, session_id, expires_at = create_auth_session(claims, previous_session)
            account_connections.connect(claims["sub"], session_id, expires_at, credentials, service)
            if previous_session:
                account_connections.disconnect(previous_session)
        response = callback_response()
        set_auth_cookie(response, SESSION_COOKIE, session_token, settings.SESSION_TTL_SECONDS)
        return response
    except GooglePermissionsError:
        logger.warning("Google authentication failed because required permissions were not granted.")
        return callback_response("permissions")
    except Exception as exc:
        logger.warning("Google authentication failed at %s (%s).", stage, type(exc).__name__)
        return callback_response("failed")
