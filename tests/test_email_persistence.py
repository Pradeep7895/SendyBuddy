import pytest
from backend.app.repositories.email_repository import email_db

def test_email_repository_crud(direct_account):
    # 1. Create a sent email
    created = email_db.create_email(
        recipient="client@example.com",
        subject="Important Contract Update [TEST]",
        body="Hi team, please find the signed agreement attached.",
        sender="me",
        folder="sent",
        status="sent"
    )
    try:
        assert created["id"].startswith("db-")
        assert created["subject"] == "Important Contract Update [TEST]"
        assert created["folder"] == "sent"
        assert created["to"] == "client@example.com"
        assert "date" in created

        # 2. Query sent folder
        sent_emails = email_db.get_emails_by_folder(folder="sent")
        assert len(sent_emails) >= 1
        found = [e for e in sent_emails if e["subject"] == "Important Contract Update [TEST]"]
        assert len(found) >= 1
        assert found[0]["body"] == "Hi team, please find the signed agreement attached."

        # 3. Query folder counts
        counts = email_db.get_folder_counts()
        assert counts.get("sent", 0) >= 1
    finally:
        # Clean up test email so tests never pollute user's database
        email_db.delete_email(created["db_id"])

def test_email_send_api_persistence(authenticated_client, auth_provider):
    client = authenticated_client

    payload = {
        "to": "partner@example.com",
        "subject": "Q4 Partnership Kickoff [TEST]",
        "body": "Hello partner team, looking forward to our collaboration this quarter."
    }

    # Dispatch email
    res = client.post("/api/send", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "sent"
    assert "email" in data
    assert data["email"]["subject"] == "Q4 Partnership Kickoff [TEST]"
    assert data["email"]["folder"] == "sent"
    created_db_id = data["email"]["db_id"]

    try:
        # Gmail lists the same message as the local send receipt.
        users = auth_provider[2].users()
        users.messages().list().execute.return_value = {"messages": [{"id": data["message_id"]}]}
        users.messages().get().execute.return_value = {
            "id": data["message_id"], "payload": {"headers": [{"name": "Subject", "value": payload["subject"]}]}
        }
        users.labels().get().execute.return_value = {"messagesTotal": 1}
        get_res = client.get("/api/emails?folder=sent")
        assert get_res.status_code == 200
        mailbox_data = get_res.json()
        assert mailbox_data["folder"] == "sent"
        subjects = [e["subject"] for e in mailbox_data["emails"]]
        assert subjects.count(payload["subject"]) == 1
        assert mailbox_data["emails"][0]["id"] == data["message_id"]

        # Fetch folder counts and verify exact match
        counts_res = client.get("/api/folder-counts")
        assert counts_res.status_code == 200
        folder_counts = counts_res.json()["counts"]
        # Ensure count matches the list count exactly!
        assert folder_counts["sent"] == len(mailbox_data["emails"])
    finally:
        # Clean up test email so tests never pollute user's database
        client.delete(f"/api/emails/db-{created_db_id}")
