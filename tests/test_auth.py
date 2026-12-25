import time
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import settings
from backend.app.core.security import SESSION_COOKIE, OAUTH_COOKIE, token_hash
from backend.app.database.session import db_manager
from backend.app.main import app
from backend.app.models.session import AuthSession
from backend.app.services.gmail_service import oauth_gmail

from conftest import start_login, finish_login


def test_oauth_never_uses_a_template_as_fallback(tmp_path, monkeypatch):
    (tmp_path / "credentials.json.template").write_text("{}")
    monkeypatch.setattr(oauth_gmail, "credentials_file", str(tmp_path / "credentials.json"))
    with pytest.raises(FileNotFoundError, match="Google OAuth credentials are missing"):
        oauth_gmail._oauth_flow("state", "verifier")


def test_gmail_credentials_ignore_legacy_token_file(tmp_path, monkeypatch):
    import pickle
    from backend.app.services.gmail_service import GmailAPI

    monkeypatch.chdir(tmp_path)
    legacy_file = tmp_path / "token.pickle"
    legacy_file.write_bytes(b"unused legacy file")
    loader = MagicMock(side_effect=AssertionError("Unexpected token deserialization"))
    monkeypatch.setattr(pickle, "load", loader)

    gmail = GmailAPI()
    assert gmail.creds is None
    credentials = object()
    gmail.activate_credentials(credentials, MagicMock(), "test-session", "test-subject")
    assert gmail.creds is credentials
    gmail.logout()
    assert gmail.creds is None
    assert gmail.service is None
    loader.assert_not_called()
    assert legacy_file.read_bytes() == b"unused legacy file"


@pytest.mark.parametrize("method,path,body", [
    ("GET", "/api/emails", None),
    ("GET", "/api/emails/fake", None),
    ("GET", "/api/folder-counts", None),
    ("POST", "/api/process", {"email_id": "fake"}),
    ("POST", "/api/ai-actions/fake/approve", {"confirmed": True}),
    ("POST", "/api/ai-actions/fake/dismiss", None),
    ("POST", "/api/compose", {"subject": "fake"}),
    ("POST", "/api/send", {"to": "example@example.com", "subject": "fake", "body": "fake"}),
    ("POST", "/api/emails/fake/trash", None),
    ("POST", "/api/emails/trash", {"email_ids": ["fake"]}),
    ("POST", "/api/emails/fake/restore", None),
    ("POST", "/api/emails/restore", {"email_ids": ["fake"]}),
    ("DELETE", "/api/emails/fake", None),
    ("POST", "/api/emails/fake/delete-permanent", None),
    ("POST", "/api/emails/delete-permanent", {"email_ids": ["fake"]}),
    ("POST", "/api/emails/trash/empty", None),
    ("DELETE", "/api/emails/trash/empty", None),
    ("GET", "/api/tasks", None),
    ("POST", "/api/tasks", {"title": "fake"}),
    ("PUT", "/api/tasks/1", {"status": "completed"}),
    ("DELETE", "/api/tasks/1", None),
    ("GET", "/api/scheduled-meetings", None),
    ("GET", "/auth/profile", None),
    ("GET", "/api/auth/profile", None),
    ("POST", "/auth/activity", None),
    ("POST", "/auth/logout", None),
    ("POST", "/api/auth/logout", None),
])
def test_protected_routes_reject_anonymous_requests(auth_client, method, path, body):
    response = auth_client.request(method, path, json=body)
    assert response.status_code == 401


def test_login_requires_configured_owner_and_origin(auth_client, monkeypatch):
    assert auth_client.post("/auth/url").status_code == 403
    assert auth_client.post("/auth/url", headers={"Origin": "https://untrusted.example"}).status_code == 403
    monkeypatch.setattr(settings, "ALLOWED_GOOGLE_EMAIL", "")
    assert auth_client.post("/auth/url", headers={"Origin": settings.APP_ORIGIN}).status_code == 503


def test_login_state_is_bound_to_browser_and_consumed_once(auth_client, auth_provider):
    _, exchange, _ = auth_provider
    state = start_login(auth_client)
    browser_token = auth_client.cookies.get(OAUTH_COOKIE)
    with TestClient(app, base_url=settings.APP_ORIGIN) as other:
        assert "invalid_state" in finish_login(other, state).headers["location"]
    assert not exchange.called
    callback = finish_login(auth_client, state)
    assert callback.headers["location"] == settings.APP_ORIGIN + "/"
    assert exchange.call_count == 1
    assert "httponly" in callback.headers["set-cookie"].lower()
    auth_client.cookies.set(OAUTH_COOKIE, browser_token)
    assert "invalid_state" in finish_login(auth_client, state).headers["location"]
    assert exchange.call_count == 1


def test_unauthorized_google_account_cannot_connect(auth_client, auth_provider):
    claims, _, _ = auth_provider
    claims["email"] = "another@example.com"
    callback = finish_login(auth_client, start_login(auth_client))
    assert "unauthorized" in callback.headers["location"]
    assert not oauth_gmail.is_authenticated
    assert auth_client.get("/api/tasks").status_code == 401


def test_verified_session_protects_user_profile_and_api(authenticated_client):
    client = authenticated_client
    assert client.get("/auth/status").json()["authenticated"] is True
    assert client.get("/auth/profile").json()["email"] == "owner@example.com"
    assert client.get("/api/tasks").status_code == 200
    raw = client.cookies.get(SESSION_COOKIE)
    with db_manager.get_session() as db:
        session = db.get(AuthSession, token_hash(raw))
        assert session.google_subject == "verified-google-sub"
        assert db.get(AuthSession, raw) is None
    with TestClient(app, base_url=settings.APP_ORIGIN) as other:
        assert other.get("/auth/status").json() == {"authenticated": False, "gmail_authenticated": False}
        assert other.get("/api/emails").status_code == 401
        other.cookies.set(SESSION_COOKIE, "fabricated")
        assert other.get("/api/tasks").status_code == 401


def test_mutations_require_csrf_and_correct_origin(authenticated_client):
    client = authenticated_client
    headers = client.headers.pop("X-CSRF-Token")
    assert client.post("/api/tasks", json={"title": "Test"}).status_code == 403
    assert client.post("/api/tasks", json={"title": "Test"}, headers={"X-CSRF-Token": "wrong"}).status_code == 403
    client.headers.update({"X-CSRF-Token": headers})
    assert client.post("/auth/logout", headers={"Origin": "https://untrusted.example"}).status_code == 403
    created = client.post("/api/tasks", json={"title": "Authentication Test"})
    assert created.status_code == 200
    assert client.delete(f"/api/tasks/{created.json()['task']['id']}").status_code == 200


def test_logout_revokes_session_and_prevents_replay(authenticated_client):
    client = authenticated_client
    token = client.cookies.get(SESSION_COOKIE)
    assert client.post("/auth/logout").status_code == 200
    assert client.get("/api/tasks").status_code == 401
    with db_manager.get_session() as db:
        assert db.get(AuthSession, token_hash(token)).revoked is True
    client.cookies.set(SESSION_COOKIE, token)
    assert client.get("/api/tasks").status_code == 401


def test_expired_session_is_rejected(authenticated_client):
    client = authenticated_client
    token = client.cookies.get(SESSION_COOKIE)
    with db_manager.get_session() as db:
        db.get(AuthSession, token_hash(token)).expires_at = int(time.time()) - 1
        db.commit()
    assert client.get("/api/tasks").status_code == 401


def test_new_login_revokes_previous_browser_session(authenticated_client):
    first = authenticated_client
    with TestClient(app, base_url=settings.APP_ORIGIN) as other:
        callback = finish_login(other, start_login(other))
        assert callback.headers["location"] == settings.APP_ORIGIN + "/"
        assert other.get("/api/tasks").status_code == 200
        assert first.get("/api/tasks").status_code == 401


def test_old_root_callback_cannot_exchange_code(auth_client, auth_provider):
    _, exchange, _ = auth_provider
    response = auth_client.get("/", params={"code": "fake-code"})
    assert response.status_code == 200
    assert not exchange.called


def test_gmail_profile_mismatch_cannot_connect(auth_client, auth_provider):
    _, _, service = auth_provider
    service.users().getProfile().execute.return_value = {"emailAddress": "other@example.com"}
    callback = finish_login(auth_client, start_login(auth_client))
    assert "unauthorized" in callback.headers["location"]
    assert auth_client.get("/api/tasks").status_code == 401


@pytest.mark.parametrize("claims", [
    {"nonce": "wrong", "email_verified": True, "sub": "subject", "email": "owner@example.com"},
    {"nonce": "nonce", "email_verified": False, "sub": "subject", "email": "owner@example.com"},
    {"nonce": "nonce", "email_verified": True, "email": "owner@example.com"},
])
def test_oauth_identity_validation_requires_nonce_verified_email_and_subject(monkeypatch, claims):
    from backend.app.services.gmail_service import GmailAPI, id_token

    provider = GmailAPI()
    flow = MagicMock()
    flow.fetch_token.return_value = {}
    flow.credentials.id_token = "example-id-token"
    flow.credentials.client_id = "example-client-id"
    monkeypatch.setattr(provider, "_oauth_flow", MagicMock(return_value=flow))
    verify = MagicMock(return_value=claims)
    monkeypatch.setattr(id_token, "verify_oauth2_token", verify)
    with pytest.raises(ValueError):
        provider.exchange_oauth_code("code", "state", "verifier", "nonce")
    verify.assert_called_once()
    assert verify.call_args.kwargs["audience"] == "example-client-id"


@pytest.mark.parametrize("missing_calendar", [False, True])
def test_oauth_scope_change_requires_every_required_permission(monkeypatch, missing_calendar):
    from backend.app.services.gmail_service import GmailAPI, GooglePermissionsError, SCOPES, id_token

    provider = GmailAPI()
    flow = MagicMock()
    flow.fetch_token.return_value = {}
    flow.credentials.id_token = "example-id-token"
    flow.credentials.client_id = "example-client-id"
    warning = Warning("Scope has changed")
    warning.token = {"access_token": "example-token"}
    warning.new_scope = set(SCOPES) | {"https://www.googleapis.com/auth/gmail.send"}
    if missing_calendar:
        warning.new_scope.remove("https://www.googleapis.com/auth/calendar.events.owned")
    flow.fetch_token.side_effect = warning
    monkeypatch.setattr(provider, "_oauth_flow", MagicMock(return_value=flow))
    verify = MagicMock(return_value={"nonce": "nonce", "email_verified": True,
                                    "sub": "subject", "email": "owner@example.com"})
    monkeypatch.setattr(id_token, "verify_oauth2_token", verify)
    with pytest.raises(GooglePermissionsError):
        provider.exchange_oauth_code("code", "state", "verifier", "nonce")
    verify.assert_not_called()

def test_callback_returns_only_fixed_error(auth_client, auth_provider):
    state = start_login(auth_client)
    response = auth_client.get("/auth/callback", params={"state": state, "error": "provider-detail"},
                               follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == settings.APP_ORIGIN + "/?auth_error=cancelled"
    assert response.content == b""
    assert not auth_provider[1].called

@pytest.mark.parametrize("origin,allowed", [("http://localhost:5173", True), ("https://untrusted.example", False)])
def test_cors_preflight(auth_client, origin, allowed):
    result = auth_client.options("/auth/url", headers={"Origin": origin, "Access-Control-Request-Method": "POST"})
    assert result.headers.get("access-control-allow-origin") == (origin if allowed else None)

def test_requested_google_permissions():
    from backend.app.services.gmail_service import SCOPES
    assert set(SCOPES) == {"openid", "https://www.googleapis.com/auth/userinfo.email",
                          "https://www.googleapis.com/auth/userinfo.profile",
                          "https://www.googleapis.com/auth/gmail.modify",
                          "https://www.googleapis.com/auth/calendar.events.owned",
                          "https://www.googleapis.com/auth/calendar.freebusy"}


def test_idle_window_requires_verified_activity(authenticated_client, monkeypatch):
    import importlib
    connections = importlib.import_module("backend.app.services.account_connections")
    client = authenticated_client
    now = [connections.monotonic()]
    monkeypatch.setattr(connections, "monotonic", lambda: now[0])
    now[0] += 600
    assert client.post("/auth/activity").status_code == 200
    now[0] += 601
    assert client.get("/auth/profile").status_code == 200
    assert client.post("/auth/activity", headers={"X-CSRF-Token": "wrong"}).status_code == 403
    now[0] += 299
    assert client.get("/auth/profile").status_code == 401
    assert client.post("/auth/activity").status_code == 401
