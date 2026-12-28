import base64
import socket
import sqlite3
from email import policy
from email.parser import BytesParser
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine, text

from backend.app.core import limits
from backend.app.database.migrations import migrate, UPGRADES
from backend.app.database.session import Base
from backend.move_runtime import move_runtime


@pytest.mark.parametrize("subject,reply,expected", [
    ("New", None, "New"), ("News", "<id@example.org>", "Re: News"),
    ("RE: News", "<id@example.org>", "RE: News"),
])
def test_wire_subject(authenticated_client, auth_provider, subject, reply, expected):
    result = authenticated_client.post("/api/send", json={
        "subject": subject, "body": "Hello", "to": "recipient@example.org", "in_reply_to": reply})
    assert result.status_code == 200
    assert result.json()["email"]["subject"] == expected
    raw = auth_provider[2].users().messages().send.call_args.kwargs["body"]["raw"]
    parsed = BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(raw))
    assert parsed["Subject"] == expected


def test_gmail_cursor_and_total(authenticated_client, auth_provider):
    users = auth_provider[2].users()
    messages = users.messages()
    messages.list().execute.side_effect = [
        {"messages": [{"id": "first"}], "nextPageToken": "token+/="},
        {"messages": [{"id": "second"}]},
    ]
    messages.get().execute.side_effect = [{"id": "first"}, {"id": "second"}]
    users.labels().get().execute.return_value = {"messagesTotal": 204}
    first = authenticated_client.get("/api/emails?limit=40").json()
    assert messages.list.call_args.kwargs["maxResults"] == 40
    second = authenticated_client.get("/api/emails", params={"cursor": first["next_cursor"]}).json()
    assert messages.list.call_args.kwargs["pageToken"] == "token+/="
    assert second["emails"][0]["id"] == "second" and second["next_cursor"] is None
    assert authenticated_client.get("/api/folder-counts").json()["counts"]["inbox"] == 204


def test_calendar_second_page(direct_account):
    calendar = direct_account.calendar
    calendar.service = MagicMock()
    events = calendar.service.events()
    events.list().execute.return_value = {"items": [{"id": str(i)} for i in range(50)], "nextPageToken": "p"}
    events.list_next().execute.return_value = {"items": [{"id": "51"}]}
    result = calendar.query_upcoming_meetings()
    assert len(result) == 51 and result[-1]["id"] == "51"


@pytest.mark.parametrize("bad", [{"title": "   "}, {"status": "unknown"}, {"priority": "super"},
                                {"due_date": "2025-02-30"}, {"due_date": "later"}, {"owner": "x"*121}])
def test_task_boundaries(authenticated_client, bad):
    assert authenticated_client.post("/api/tasks", json={"title": "x", **bad}).status_code == 422
    assert authenticated_client.put("/api/tasks/3", json=bad).status_code == 422


def test_invalid_requests(authenticated_client):
    c = authenticated_client
    assert c.get("/api/tasks?status=invalid").status_code == 422
    assert c.post("/api/emails/trash", json={"email_ids": ["x"]*101}).status_code == 422
    assert c.post("/api/send", json={"to": "a@example.org", "subject": "a\nb", "body": "b"}).status_code == 422
    assert c.post("/api/tasks", content=b"x" * (1024**2+1)).status_code == 413
    assert c.post("/api/tasks", content=iter([b"x" * 800000, b"y" * 300000])).status_code == 413


def test_budget_and_expiry(authenticated_client, monkeypatch):
    clock = [0]
    monkeypatch.setattr(limits, "monotonic", lambda: clock[0])
    for _ in range(12):
        assert authenticated_client.post("/api/compose", json={}).status_code == 422
    blocked = authenticated_client.post("/api/process", json={})
    assert blocked.status_code == 429 and blocked.headers["retry-after"] == "60"
    clock[0] = 61
    assert authenticated_client.post("/api/compose", json={}).status_code == 422


def test_external_connections_blocked():
    with socket.socket() as sock, pytest.raises(AssertionError, match="External network"):
        sock.connect(("example.invalid", 443))


def test_versioned_upgrade(tmp_path):
    engine = create_engine("sqlite:///" + (tmp_path / "version.db").as_posix())
    try:
        migrate(engine, Base.metadata)
        migrate(engine, Base.metadata)
        with engine.begin() as conn:
            assert conn.execute(text("SELECT version FROM sendy_schema ORDER BY version")).scalars().all() == list(range(1, len(UPGRADES) + 1))
            conn.execute(text('INSERT INTO sendy_schema VALUES (:v)'), {'v': len(UPGRADES) + 1})
        with pytest.raises(RuntimeError, match="Unsupported"):
            migrate(engine, Base.metadata)
    finally:
        engine.dispose()


def test_private_home_migration(tmp_path):
    root, home = tmp_path / "checkout", tmp_path / "private"
    root.mkdir()
    (root / ".env").write_text("DATABASE_URL=sqlite:///tasks_fallback.db")
    (root / "credentials.json").write_text("{}")
    db = sqlite3.connect(root / "tasks_fallback.db")
    db.execute("CREATE TABLE sample (n INTEGER)")
    db.execute("INSERT INTO sample VALUES (44)")
    db.commit()
    db.close()
    move_runtime(root, home)
    assert not list(root.iterdir())
    db = sqlite3.connect(home / "tasks_fallback.db")
    assert db.execute("SELECT n FROM sample").fetchone() == (44,)
    db.close()


def test_blocking_database_work_runs_outside_event_loop(authenticated_client, monkeypatch):
    import asyncio
    from backend.app.repositories.task_repository import task_db

    def check_worker(**kwargs):
        with pytest.raises(RuntimeError, match="no running event loop"):
            asyncio.get_running_loop()
        return []

    monkeypatch.setattr(task_db, "get_all_tasks", check_worker)
    assert authenticated_client.get("/api/tasks").status_code == 200


def test_provider_to_local_cursor_boundary(direct_account, monkeypatch):
    from backend.app.api.endpoints.emails import mailbox_page
    from backend.app.repositories.email_repository import email_db

    monkeypatch.setattr(direct_account.gmail, "fetch_page", lambda *args: ([{"id": "remote"}], None))
    local = email_db.create_email(recipient="one@example.org", subject="Draft", body="text", folder="drafts")
    try:
        first, cursor = mailbox_page("drafts", 1, False, None)
        assert first == [{"id": "remote"}] and cursor.startswith("db:")
        second, cursor = mailbox_page("drafts", 1, False, cursor)
        assert second[0]["id"] == local["id"] and cursor is None
    finally:
        email_db.delete_email(local["db_id"])


def test_runtime_move_refuses_destination_collision(tmp_path):
    root, home = tmp_path / "repo", tmp_path / "private"
    root.mkdir()
    home.mkdir()
    (root / ".env").write_text("DATABASE_URL=sqlite:///tasks_fallback.db")
    (root / "credentials.json").write_text("{}")
    (root / "tasks_fallback.db").touch()
    (home / "credentials.json").write_text("existing")
    with pytest.raises(FileExistsError):
        move_runtime(root, home)
    assert (home / "credentials.json").read_text() == "existing"
    assert (root / ".env").is_file()
    assert (root / "credentials.json").read_text() == "{}"
    assert (root / "tasks_fallback.db").is_file()


def test_caller_limits_are_independent_and_expire(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(limits, "monotonic", lambda: now[0])
    windows = limits.SlidingWindows()
    assert windows.retry_after(("delivery", "alice"), 1) == 0
    assert windows.retry_after(("delivery", "alice"), 1) == 60
    assert windows.retry_after(("delivery", "bob"), 1) == 0
    assert windows.retry_after(("read", "alice"), 1) == 0
    now[0] += 60
    assert windows.retry_after(("delivery", "alice"), 1) == 0
