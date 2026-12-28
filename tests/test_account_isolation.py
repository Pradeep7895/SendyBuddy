import base64
from unittest.mock import MagicMock
from googleapiclient.errors import HttpError
from httplib2 import Response

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from backend.app.core.account_context import account_scope
from backend.app.core.config import settings
from backend.app.core.security import SESSION_COOKIE, token_hash
from backend.app.database.account_migration import migrate_account_ownership
from backend.app.database.session import db_manager
from backend.app.main import app
from backend.app.models.email import EmailModel, DeletedEmailModel
from backend.app.models.task import TaskModel
from backend.app.repositories.email_repository import email_db
from backend.app.repositories.task_repository import task_db
from backend.app.services.account_connections import account_connections
from backend.app.services.calendar_service import GoogleCalendarAPI
from backend.app.api.endpoints import auth

from conftest import start_login, finish_login


def mock_mailbox(service, label, email):
    messages = service.users().messages()
    body = f"Task: Prepare {label} confidential report"
    message = {
        "id": "shared-gmail-id", "threadId": "shared-thread", "snippet": body,
        "payload": {
            "mimeType": "text/plain",
            "body": {"data": base64.urlsafe_b64encode(body.encode()).decode()},
            "headers": [{"name": "Subject", "value": f"{label} private mailbox"},
                        {"name": "From", "value": "sender@example.invalid"}],
        },
    }
    def get_message(**kwargs):
        if kwargs["id"] == "shared-gmail-id":
            return MagicMock(execute=MagicMock(return_value=message))
        missing = HttpError(Response({"status": "404"}), b'{"error":{"message":"Not found"}}')
        return MagicMock(execute=MagicMock(side_effect=missing))

    def list_messages(**kwargs):
        items = [{"id": "shared-gmail-id"}] if kwargs["labelIds"] == ["INBOX"] else []
        return MagicMock(execute=MagicMock(return_value={"messages": items}))

    messages.get.side_effect = get_message
    messages.list.side_effect = list_messages
    messages.send().execute.return_value = {"id": "shared-sent-id", "threadId": "shared-thread"}
    service.users().getProfile().execute.return_value = {"emailAddress": email}
    return service


def login(client):
    client.headers.pop("X-CSRF-Token", None)
    response = finish_login(client, start_login(client))
    assert response.headers["location"] == settings.APP_ORIGIN + "/"
    profile = client.get("/auth/profile").json()
    client.headers.update({"X-CSRF-Token": profile["csrf_token"]})
    return profile


def connection(client):
    return account_connections.get(token_hash(client.cookies.get(SESSION_COOKIE)))


@pytest.fixture
def two_accounts(auth_client, auth_provider, monkeypatch):
    first_claims, exchange, first_service = auth_provider
    second_claims = {"email": "second@example.com", "sub": "verified-second-sub", "name": "Second Owner"}
    monkeypatch.setattr(settings, "ALLOWED_GOOGLE_EMAILS", "second@example.com")
    second_service = MagicMock()
    mock_mailbox(first_service, "Alice", first_claims["email"])
    mock_mailbox(second_service, "Bob", second_claims["email"])
    exchange.side_effect = [(MagicMock(), first_claims), (MagicMock(), second_claims)]
    auth.build.side_effect = [first_service, second_service]
    login(auth_client)
    with TestClient(app, base_url=settings.APP_ORIGIN) as second:
        login(second)
        yield auth_client, second, first_service, second_service


def test_independent_sessions_and_mailbox_caches(two_accounts):
    first, second, first_service, second_service = two_accounts
    assert first.get("/auth/profile").json()["email"] == "owner@example.com"
    assert second.get("/auth/profile").json()["email"] == "second@example.com"
    assert first.get("/api/emails").json()["emails"][0]["subject"] == "Alice private mailbox"
    assert second.get("/api/emails").json()["emails"][0]["subject"] == "Bob private mailbox"
    assert "Alice" in first.get("/api/emails/shared-gmail-id").json()["email"]["body"]
    assert "Bob" in second.get("/api/emails/shared-gmail-id").json()["email"]["body"]
    assert connection(first).gmail._full_email_cache is not connection(second).gmail._full_email_cache
    assert connection(first).gmail._folder_cache is not connection(second).gmail._folder_cache
    assert first_service.users().messages().get.called and second_service.users().messages().get.called
    assert first.get("/api/emails/only-bobs-id").status_code == 404


def test_task_access_and_assignment_are_account_scoped(two_accounts):
    first, second, _, _ = two_accounts
    a = first.post("/api/tasks", json={"title": "Alice confidential task", "owner": "Shared Assignee"}).json()["task"]
    b = second.post("/api/tasks", json={"title": "Bob confidential task", "owner": "Shared Assignee", "account_id": "verified-google-sub"}).json()["task"]
    a_tasks = first.get("/api/tasks?owner=Shared").json()["tasks"]
    b_tasks = second.get("/api/tasks?owner=Shared").json()["tasks"]
    assert a["id"] in {t["id"] for t in a_tasks} and b["id"] not in {t["id"] for t in a_tasks}
    assert b["id"] in {t["id"] for t in b_tasks} and a["id"] not in {t["id"] for t in b_tasks}
    assert first.put(f"/api/tasks/{b['id']}", json={"status": "completed"}).status_code == 404
    assert second.delete(f"/api/tasks/{a['id']}").status_code == 404
    with db_manager.get_session() as db:
        assert db.get(TaskModel, b["id"]).account_id == "verified-second-sub"
        assert db.get(TaskModel, b["id"]).status == "pending"


def test_sent_email_and_trash_operations_cannot_cross_accounts(two_accounts):
    first, second, first_service, second_service = two_accounts
    payload = {"to": "safe@example.invalid", "subject": "Alice sent", "body": "Alice message"}
    first_send = first_service.users().messages().send
    second_send = second_service.users().messages().send
    initial_first, initial_second = first_send.call_count, second_send.call_count
    a = first.post("/api/send", json=payload).json()["email"]
    assert first_send.call_count == initial_first + 1
    assert second_send.call_count == initial_second
    b = second.post("/api/send", json={**payload, "subject": "Bob sent", "body": "Bob message"}).json()["email"]
    assert first_send.call_count == initial_first + 1
    assert second_send.call_count == initial_second + 1
    first_list = first.get("/api/emails?folder=sent").json()["emails"]
    second_list = second.get("/api/emails?folder=sent").json()["emails"]
    assert b["id"] not in {e["id"] for e in first_list}
    assert a["id"] not in {e["id"] for e in second_list}
    assert first.get(f"/api/emails/{b['id']}").status_code == 404
    assert first.get(f"/api/emails/{b['db_id']}").status_code == 404
    assert first.post(f"/api/emails/{b['id']}/trash").status_code == 404
    assert first.post(f"/api/emails/{b['id']}/restore").status_code == 404
    assert first.delete(f"/api/emails/{b['id']}").status_code == 404
    batch = first.post("/api/emails/delete-permanent", json={"email_ids": [a["id"], b["id"]]})
    assert batch.status_code == 200 and batch.json()['confirmed_ids'] == []
    assert all(row['status'] == 'rejected' for row in batch.json()['outcomes'])
    assert batch.json()['outcomes'][1]['message'] == 'Email not found.'
    assert first.get(f"/api/emails/{a['id']}").status_code == 200
    assert first.post("/api/process", json={"email_data": {"id": b["id"], "body": "fake"}}).status_code == 404
    assert first.post("/api/tasks", json={"title": "foreign link", "email_id": b["id"]}).status_code == 404
    assert first.post(f"/api/emails/{a['id']}/trash").status_code == 200
    assert second.post(f"/api/emails/{b['id']}/trash").status_code == 200
    assert first.post("/api/emails/trash/empty").status_code == 403
    assert first.delete(f"/api/emails/{a['id']}").status_code == 200
    assert second.get(f"/api/emails/{b['id']}").json()["email"]["folder"] == "trash"
    assert first.get(f"/api/emails/{a['id']}").status_code == 404


def test_deleted_message_ids_are_independent(two_accounts):
    first, second, _, _ = two_accounts
    with account_scope(connection(first)):
        email_db.mark_email_deleted(["shared-gmail-id"])
        assert "shared-gmail-id" in email_db.get_deleted_email_ids()
    with account_scope(connection(second)):
        assert "shared-gmail-id" not in email_db.get_deleted_email_ids()
    assert first.get("/api/emails?folder=inbox&refresh=true").json()["count"] == 0
    assert second.get("/api/emails?folder=inbox&refresh=true").json()["count"] == 1
    with account_scope(connection(second)):
        email_db.mark_email_deleted(["shared-gmail-id"])
        assert "shared-gmail-id" in email_db.get_deleted_email_ids()
    with account_scope(connection(first)):
        email_db.unmark_email_deleted(["shared-gmail-id"])
    with account_scope(connection(second)):
        assert "shared-gmail-id" in email_db.get_deleted_email_ids()


def test_calendar_clients_and_logout_are_independent(two_accounts, monkeypatch):
    first, second, _, _ = two_accounts
    monkeypatch.setattr(GoogleCalendarAPI, "ensure_service", lambda self: self.service is not None)
    for client, label in ((first, "Alice"), (second, "Bob")):
        calendar = MagicMock()
        calendar.events().list().execute.return_value = {"items": [{
            "id": "same-event-id", "summary": f"{label} private event",
            "start": {"dateTime": "2030-01-01T10:00:00Z"},
            "end": {"dateTime": "2030-01-01T10:30:00Z"},
        }]}
        connection(client).calendar.service = calendar
    assert first.get("/api/scheduled-meetings").json()["meetings"][0]["summary"] == "Alice private event"
    assert second.get("/api/scheduled-meetings").json()["meetings"][0]["summary"] == "Bob private event"
    first_connection = connection(first)
    second_connection = connection(second)
    assert first.post("/auth/logout").status_code == 200
    assert first_connection.gmail._full_email_cache == {}
    assert first_connection.calendar.service is None
    assert first.get("/api/tasks").status_code == 401
    assert second.get("/api/tasks").status_code == 200
    assert second_connection.gmail.is_authenticated
    assert second.get("/api/scheduled-meetings").json()["meetings"][0]["summary"] == "Bob private event"


def test_reconnecting_one_account_does_not_revoke_another(two_accounts, auth_provider):
    first, second, first_service, _ = two_accounts
    first_claims, exchange, _ = auth_provider
    exchange.side_effect = [(MagicMock(), first_claims)]
    auth.build.side_effect = [first_service]
    with TestClient(app, base_url=settings.APP_ORIGIN) as replacement:
        login(replacement)
        assert first.get("/auth/profile").status_code == 401
        assert replacement.get("/auth/profile").json()["email"] == "owner@example.com"
        assert second.get("/auth/profile").json()["email"] == "second@example.com"


def test_ai_graph_processing_does_not_share_state_or_persist_tasks_across_accounts(two_accounts):
    first, second, _, _ = two_accounts
    first_result = first.post("/api/process", json={"email_id": "shared-gmail-id"})
    second_result = second.post("/api/process", json={"email_id": "shared-gmail-id"})
    assert first_result.status_code == second_result.status_code == 200
    first_proposals = first_result.json()["actions"]["proposals"]
    second_proposals = second_result.json()["actions"]["proposals"]
    assert first_result.json()["actions"]["tasks_created"] == []
    assert second_result.json()["actions"]["tasks_created"] == []
    first_tasks = [first.post(f"/api/ai-actions/{p['id']}/approve", json={"confirmed": True}).json()["result"] for p in first_proposals if p["kind"] == "task"]
    second_tasks = [second.post(f"/api/ai-actions/{p['id']}/approve", json={"confirmed": True}).json()["result"] for p in second_proposals if p["kind"] == "task"]
    assert first_tasks and second_tasks
    assert all("Alice" in t["title"] for t in first_tasks)
    assert all("Bob" in t["title"] for t in second_tasks)
    assert not set(t["id"] for t in first_tasks) & set(t["id"] for t in second.get("/api/tasks").json()["tasks"])
    assert not set(t["id"] for t in second_tasks) & set(t["id"] for t in first.get("/api/tasks").json()["tasks"])


def test_ai_calendar_booking_uses_only_current_accounts_calendar(two_accounts, monkeypatch):
    first, second, _, _ = two_accounts
    create_calls = []
    for client, label in ((first, "Alice"), (second, "Bob")):
        calendar = connection(client).calendar
        monkeypatch.setattr(calendar, "check_approved_slot_availability", MagicMock(return_value=True))
        create = MagicMock(side_effect=lambda label=label, **kwargs: {"id": kwargs["event_id"], "htmlLink": f"https://example.invalid/{label}", "mode": "live"})
        monkeypatch.setattr(calendar, "create_calendar_event", create)
        create_calls.append(create)
    payload = {"email_data": {"subject": "Meeting sync", "body": "Let's schedule a 30-minute meeting next Monday at 3pm via Google Meet with alex@example.com.", "sender": "sender@example.com"}}
    a = first.post("/api/process", json=payload)
    assert a.status_code == 200
    assert a.json()["actions"]["meeting_scheduled"]["event_id"] is None
    a_proposal = next(p for p in a.json()["actions"]["proposals"] if p["kind"] == "meeting")
    assert create_calls[0].call_count == create_calls[1].call_count == 0
    assert second.post(f"/api/ai-actions/{a_proposal['id']}/approve", json={"confirmed": True}).status_code == 404
    assert first.post(f"/api/ai-actions/{a_proposal['id']}/approve", json={"confirmed": True}).json()["result"]["id"] == a_proposal["id"]
    assert create_calls[0].call_count == 1 and create_calls[1].call_count == 0
    b = second.post("/api/process", json=payload)
    assert b.status_code == 200
    b_proposal = next(p for p in b.json()["actions"]["proposals"] if p["kind"] == "meeting")
    assert second.post(f"/api/ai-actions/{b_proposal['id']}/approve", json={"confirmed": True}).json()["result"]["id"] == b_proposal["id"]
    assert create_calls[0].call_count == create_calls[1].call_count == 1


def test_stale_browser_session_header_does_not_allow_reads_from_replacement_account(two_accounts):
    first, second, _, _ = two_accounts
    second_token = second.cookies.get(SESSION_COOKIE)
    with TestClient(app, base_url=settings.APP_ORIGIN) as stale:
        stale.cookies.set(SESSION_COOKIE, second_token)
        stale.headers.update({"X-CSRF-Token": first.headers["X-CSRF-Token"]})
        assert stale.get("/api/tasks").status_code == 401
        assert stale.get("/auth/profile").status_code == 401


def test_repository_access_requires_an_account_context():
    with pytest.raises(RuntimeError):
        task_db.get_all_tasks()
    with pytest.raises(RuntimeError):
        email_db.get_emails_by_folder("inbox")
    with pytest.raises(RuntimeError):
        email_db.get_deleted_email_ids()


@pytest.mark.parametrize("legacy_constraint", [False, True])
def test_legacy_schema_migration_is_repeatable_and_preserves_rows(legacy_constraint):
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as db:
        db.execute(text("CREATE TABLE tasks (id INTEGER PRIMARY KEY, title TEXT)"))
        db.execute(text("CREATE TABLE emails (id INTEGER PRIMARY KEY, subject TEXT)"))
        constraint = " UNIQUE" if legacy_constraint else ""
        db.execute(text(f"CREATE TABLE deleted_emails (id INTEGER PRIMARY KEY, email_id VARCHAR(120) NOT NULL{constraint}, created_at DATETIME)"))
        if not legacy_constraint:
            db.execute(text("CREATE UNIQUE INDEX ix_deleted_emails_email_id ON deleted_emails(email_id)"))
        db.execute(text("INSERT INTO tasks VALUES (1, 'legacy task')"))
        db.execute(text("INSERT INTO emails VALUES (1, 'legacy email')"))
        db.execute(text("INSERT INTO deleted_emails (id,email_id) VALUES (1, 'legacy-id')"))
    migrate_account_ownership(engine)
    migrate_account_ownership(engine)
    with engine.begin() as db:
        assert db.execute(text("SELECT account_id FROM tasks WHERE id=1")).scalar() is None
        assert db.execute(text("SELECT account_id FROM emails WHERE id=1")).scalar() is None
        assert db.execute(text("SELECT email_id FROM deleted_emails WHERE id=1")).scalar() == "legacy-id"
        db.execute(text("INSERT INTO deleted_emails (account_id,email_id) VALUES ('subject-a','same-id'), ('subject-b','same-id')"))
        assert db.execute(text("SELECT COUNT(*) FROM deleted_emails")).scalar() == 3
    engine.dispose()


def test_legacy_records_are_hidden_until_verified_owner_claims_them(auth_client, auth_provider, monkeypatch):
    with db_manager.get_session() as db:
        legacy = TaskModel(title="Legacy ownership test", account_id=None)
        legacy_email = EmailModel(subject="Legacy ownership test", recipient="unknown", body="legacy", account_id=None)
        db.add_all([legacy, legacy_email, DeletedEmailModel(email_id="legacy-owned-marker", account_id=None)])
        db.commit()
        task_id, email_id = legacy.id, legacy_email.id
    login(auth_client)
    assert task_id not in {t["id"] for t in auth_client.get("/api/tasks").json()["tasks"]}
    assert auth_client.get(f"/api/emails/db-{email_id}").status_code == 404
    assert auth_client.post("/auth/logout").status_code == 200
    monkeypatch.setattr(settings, "LEGACY_DATA_OWNER_EMAIL", "owner@example.com")
    login(auth_client)
    assert task_id in {t["id"] for t in auth_client.get("/api/tasks").json()["tasks"]}
    assert auth_client.get(f"/api/emails/db-{email_id}").status_code == 200
    with account_scope(connection(auth_client)):
        assert "legacy-owned-marker" in email_db.get_deleted_email_ids()
