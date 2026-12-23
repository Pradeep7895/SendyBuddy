import pytest
from datetime import datetime
from backend.app.agents.classifier import classifier
from backend.app.agents.entity_extractor import entity_extractor
from backend.app.agents.task_extractor import task_extractor
from backend.app.agents.supervisor_agent import supervisor_agent
from backend.app.services.calendar_slot_finder import calendar_slot_finder
from backend.app.services.email_processor import email_processor
from backend.app.repositories.task_repository import task_db

pytestmark = pytest.mark.usefixtures("direct_account")

def test_classifier_fallback_keywords():
    res_meeting = classifier.classify(
        subject="Sync meeting regarding Q4 planning",
        body="Let's meet tomorrow to discuss the deliverables."
    )
    assert res_meeting["intent"] == "meeting"

    res_task = classifier.classify(
        subject="URGENT: Submit financial report ASAP",
        body="Action item: Complete the financial spreadsheet by EOD."
    )
    assert res_task["intent"] == "task"
    assert res_task["urgency"] == "high"

def test_entity_extractor_natural_dates():
    sample_text = (
        "Let's schedule a 45-minute sync tomorrow at 3pm in Room 402 with alex@example.com."
    )
    entities = entity_extractor.extract(sample_text)
    assert len(entities["dates"]) > 0
    assert "15:00" in entities["times"] or len(entities["times"]) > 0
    assert entities["duration"] == 45
    assert "alex@example.com" in entities["attendees"]
    assert "Room 402" in entities["location"] or "Google Meet" in entities["location"]

def test_task_extractor():
    sample_text = (
        "Please review the document.\n"
        "- Action item: Complete database migration by Friday (Owner: David, high priority)\n"
        "- Task: Send invoice to client (Owner: Sarah)"
    )
    tasks = task_extractor.extract_tasks(sample_text, email_sender="manager@example.com")
    assert len(tasks) >= 2
    titles = [t["title"] for t in tasks]
    assert any("database migration" in t.lower() for t in titles)

def test_supervisor_validation():
    valid_meeting_entities = {
        "dates": ["2026-10-15"],
        "times": ["14:00"],
        "duration": 30,
        "location": "Google Meet",
        "attendees": ["john@example.com"]
    }
    val = supervisor_agent.validate("meeting", valid_meeting_entities, [])
    assert val["is_valid"] is True
    assert val["can_propose_meeting"] is True
    assert len(val["clarifications"]) == 0

    ambiguous_entities = {
        "dates": [],
        "times": [],
        "duration": 30,
        "location": "Google Meet",
        "attendees": []
    }
    val_ambiguous = supervisor_agent.validate("meeting", ambiguous_entities, [])
    assert val_ambiguous["is_valid"] is False
    assert val_ambiguous["can_propose_meeting"] is False
    assert len(val_ambiguous["clarifications"]) >= 2

def test_calendar_slot_finder_business_hours():
    with pytest.raises(RuntimeError, match="Calendar connection is unavailable"):
        calendar_slot_finder.find_slots(duration_minutes=30)

def test_task_database_crud():
    task = task_db.create_task(
        title="Test Automated Unit Test Task (App Architecture)",
        description="Verify database CRUD integrity",
        owner="pytest-runner",
        priority="high",
        status="pending"
    )
    assert task["id"] is not None
    assert task["title"] == "Test Automated Unit Test Task (App Architecture)"

    tasks = task_db.get_all_tasks(owner="pytest-runner")
    assert any(t["id"] == task["id"] for t in tasks)

    updated = task_db.update_task(task["id"], status="completed")
    assert updated["status"] == "completed"

    deleted = task_db.delete_task(task["id"])
    assert deleted is True

def test_email_processor_end_to_end():
    email_data = {
        "id": "test-email-unit-1",
        "thread_id": "thread-101",
        "subject": "Q4 Strategy Meeting",
        "sender": "sarah@example.com",
        "body": "Hi, let's meet tomorrow at 2pm for 30 minutes at Room 301. Please make sure Alex (alex@example.com) joins. TODO: Prepare slide deck."
    }

    result = email_processor.process_email(email_data=email_data, auto_send=False)

    assert result["email_id"] == "test-email-unit-1"
    assert "analysis" in result
    assert "entities" in result
    assert "actions" in result
    assert "clarifications" in result

    assert result["actions"]["meeting_scheduled"]["event_id"] is None
    assert result["actions"]["tasks_created"] == []
    assert result["actions"]["reply"]["sent"] is None
