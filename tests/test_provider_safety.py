import base64
import os
from email import policy
from email.parser import BytesParser
from unittest.mock import MagicMock

import pytest

from backend.app.database import session
from backend.app.services.gmail_service import GmailAPI


def test_disconnected_services_fail(direct_account):
    gmail = GmailAPI()
    with pytest.raises(RuntimeError):
        gmail.send_email("test@example.com", "subject", "body")
    with pytest.raises(RuntimeError):
        gmail.fetch_emails()
    with pytest.raises(RuntimeError):
        direct_account.calendar.query_upcoming_meetings()


def test_attachment_bytes_reach_gmail(authenticated_client, auth_provider):
    data = bytes(range(256))
    payload = {"to": "test@example.com", "subject": "Private subject", "body": "Private body",
               "attachments": [{"name": "report.bin", "content": base64.b64encode(data).decode()}]}
    response = authenticated_client.post("/api/send", json=payload)
    assert response.status_code == 200
    raw = auth_provider[2].users().messages().send.call_args.kwargs["body"]["raw"]
    message = BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(raw))
    part, = message.iter_attachments()
    assert part.get_filename() == "report.bin"
    assert part.get_payload(decode=True) == data


@pytest.mark.parametrize("attachment", ["only-name.txt", {"name": "../bad", "content": "YQ=="},
                                         {"name": "test", "content": "private-invalid!"}])
def test_invalid_attachment_rejected_before_send(authenticated_client, auth_provider, attachment):
    send = auth_provider[2].users().messages().send
    send.reset_mock()
    response = authenticated_client.post("/api/send", json={
        "to": "test@example.com", "subject": "secret", "body": "secret", "attachments": [attachment]})
    assert response.status_code == 422
    assert "private-invalid" not in response.text
    send.assert_not_called()


def test_database_failure_does_not_switch_stores(monkeypatch):
    factory = MagicMock(side_effect=RuntimeError("private connection details"))
    monkeypatch.setattr(session, "create_engine", factory)
    with pytest.raises(ConnectionError) as exc:
        session.DatabaseManager("postgresql://example.invalid/db")
    assert "private" not in str(exc.value)
    factory.assert_called_once()
    assert os.environ["LANGSMITH_TRACING"] == "false"
    assert os.environ["LANGCHAIN_TRACING_V2"] == "false"


def test_provider_error_and_request_data_stay_private(authenticated_client, auth_provider, monkeypatch):
    import io
    import logging
    from backend.app.core.logger import logger

    output = io.StringIO()
    handler = logging.StreamHandler(output)
    logger.addHandler(handler)
    try:
        service = auth_provider[2]
        service.users().messages().send().execute.side_effect = RuntimeError("private-provider-detail")
        result = authenticated_client.post("/api/send", json={
            "to": "private-recipient@example.com", "subject": "private-subject", "body": "private-body"})
        assert result.status_code == 502
        assert "private-" not in output.getvalue() + result.text
    finally:
        logger.removeHandler(handler)


def test_tentative_calendar_event_is_not_confirmed(direct_account):
    from datetime import datetime, timedelta, timezone

    calendar = direct_account.calendar
    calendar.service = MagicMock()
    calendar.service.events().insert().execute.return_value = {"id": "testevent", "status": "tentative"}
    start = datetime.now(timezone.utc) + timedelta(days=1)
    with pytest.raises(RuntimeError, match="confirm"):
        calendar.create_calendar_event("Test", start, start + timedelta(minutes=30), event_id="testevent")
