"""Loopback callback relay for existing Google OAuth clients registered on port 8080."""

from urllib.parse import urlencode

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import RedirectResponse

from backend.app.core.config import settings

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/")
async def relay_callback(
    request: Request,
    state: str = Query(..., max_length=128),
    code: str | None = Query(None, max_length=2048),
    error: str | None = Query(None, max_length=128),
):
    if request.url.hostname not in {"localhost", "127.0.0.1"}:
        raise HTTPException(status_code=403, detail="Loopback callback required.")
    if not state or bool(code) == bool(error):
        raise HTTPException(status_code=400, detail="Invalid OAuth callback.")

    # The main application alone exchanges the code and validates browser state,
    # PKCE, nonce, the authorized account, and session ownership.
    params = {"state": state, "code": code} if code else {"state": state, "error": "access_denied"}
    response = RedirectResponse(f"{settings.APP_ORIGIN}/auth/callback?{urlencode(params)}", status_code=303)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response
