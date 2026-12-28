import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock
from urllib.parse import parse_qs, urlencode, urlparse

import pytest


# Set these before test modules import the application and initialize the database.
_test_directory = TemporaryDirectory(prefix="sendybuddy-tests-")
os.environ["SENDYBUDDY_HOME"] = _test_directory.name
os.environ["CREDENTIALS_FILE"] = str(Path(_test_directory.name) / "absent.json")
os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = os.environ["CREDENTIALS_FILE"]
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["DATABASE_URL"] = f"sqlite:///{(Path(_test_directory.name) / 'test.db').as_posix()}"
os.environ["GENERATIVE_ENGINE_API_KEY"] = ""
os.environ["LANGCHAIN_API_KEY"] = ""
os.environ["LANGCHAIN_TRACING_V2"] = "false"


@pytest.fixture(autouse=True)
def offline_only(monkeypatch):
    import socket

    def guard(original):
        def connect(sock, address):
            if isinstance(address, tuple) and address[0] in ("127.0.0.1", "::1"):
                return original(sock, address)
            raise AssertionError("External network disabled in tests")
        return connect

    for method in ("connect", "connect_ex"):
        monkeypatch.setattr(socket.socket, method, guard(getattr(socket.socket, method)))
    from backend.app.core.limits import limiter
    limiter.clear()


def pytest_sessionfinish(session, exitstatus):
    database = sys.modules.get("backend.app.database.session")
    if database is not None and database.db_manager.engine is not None:
        database.db_manager.engine.dispose()
    _test_directory.cleanup()


@pytest.fixture
def auth_provider(monkeypatch):
    from backend.app.core.config import settings
    from backend.app.services.gmail_service import oauth_gmail
    from backend.app.services.calendar_service import GoogleCalendarAPI
    from backend.app.services.account_connections import account_connections
    from backend.app.api.endpoints import auth
    from backend.app.models.ai_action import OperationClaim, SendOperation, SendContentGuard, ActionEffect, AIAction
    from backend.app.database.session import db_manager
    from backend.app.models.email import EmailModel, DeletedEmailModel
    from backend.app.models.task import TaskModel

    with db_manager.get_session() as db:
        db.query(EmailModel).delete()
        db.query(DeletedEmailModel).delete()
        db.query(TaskModel).delete()
        db.query(OperationClaim).delete()
        db.query(SendContentGuard).delete()
        db.query(SendOperation).delete()
        db.query(ActionEffect).delete()
        db.query(AIAction).delete()
        db.commit()

    for session_id in list(account_connections._connections):
        account_connections.disconnect(session_id)
    monkeypatch.setattr(settings, "ALLOWED_GOOGLE_EMAIL", "owner@example.com")
    monkeypatch.setattr(settings, "ALLOWED_GOOGLE_EMAILS", "")
    monkeypatch.setattr(settings, "LEGACY_DATA_OWNER_EMAIL", "")
    monkeypatch.setattr(settings, "APP_ORIGIN", "http://localhost:5173")
    monkeypatch.setattr(settings, "SESSION_TTL_SECONDS", 3600)

    claims = {"email": "owner@example.com", "sub": "verified-google-sub", "name": "Test Owner"}
    exchange = MagicMock(return_value=(MagicMock(), claims))
    monkeypatch.setattr(oauth_gmail, "exchange_oauth_code", exchange)
    monkeypatch.setattr(oauth_gmail, "get_auth_url", lambda state, verifier, nonce:
                        "https://accounts.example.invalid/authorize?" + urlencode({"state": state}))
    service = MagicMock()
    service.users().getProfile().execute.return_value = {"emailAddress": claims["email"]}
    service.users().messages().send().execute.return_value = {"id": "mock-message", "threadId": "mock-thread"}
    service.users().messages().list().execute.return_value = {"messages": []}
    monkeypatch.setattr(auth, "build", MagicMock(return_value=service))
    monkeypatch.setattr(GoogleCalendarAPI, "ensure_service", lambda self: False)

    yield claims, exchange, service

    for session_id in list(account_connections._connections):
        account_connections.disconnect(session_id)


@pytest.fixture
def auth_client(auth_provider):
    from fastapi.testclient import TestClient
    from backend.app.main import app

    with TestClient(app, base_url="http://localhost:5173") as client:
        yield client


def start_login(client):
    response = client.post("/auth/url", headers={"Origin": "http://localhost:5173"})
    assert response.status_code == 200
    state = parse_qs(urlparse(response.json()["authorization_url"]).query)["state"][0]
    return state


def finish_login(client, state):
    return client.get("/auth/callback", params={"code": "fake-code", "state": state}, follow_redirects=False)


@pytest.fixture
def authenticated_client(auth_client):
    callback = finish_login(auth_client, start_login(auth_client))
    assert callback.status_code == 303
    assert callback.headers["location"] == "http://localhost:5173/"
    profile = auth_client.get("/auth/profile")
    assert profile.status_code == 200
    auth_client.headers.update({"X-CSRF-Token": profile.json()["csrf_token"]})
    return auth_client


@pytest.fixture
def direct_account():
    from backend.app.core.account_context import AccountContext, account_scope
    from backend.app.services.gmail_service import GmailAPI
    from backend.app.services.calendar_service import GoogleCalendarAPI

    gmail = GmailAPI()
    account = AccountContext("direct-test-account", "direct-test-session", gmail, GoogleCalendarAPI(gmail))
    with account_scope(account):
        yield account
