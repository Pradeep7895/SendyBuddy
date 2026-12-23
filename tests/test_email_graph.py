import pytest
from backend.app.graph.workflow import email_graph
from backend.app.graph.state import EmailAgentState
from backend.app.services.email_processor import email_processor

pytestmark = pytest.mark.usefixtures("direct_account")

def test_email_graph_compilation():
    """Verify that the LangGraph StateGraph compiles and contains all required nodes."""
    nodes = email_graph.nodes
    expected_nodes = [
        "classify",
        "extract",
        "supervisor",
        "propose_actions",
        "smart_reply"
    ]
    for n in expected_nodes:
        assert n in nodes, f"Expected node '{n}' was not found in email_graph."

def test_email_graph_meeting_flow():
    """Test full LangGraph execution for a meeting email with complete details."""
    initial_state: EmailAgentState = {
        "email_data": {
            "id": "graph-test-meeting-1",
            "subject": "Q4 Project Sync",
            "sender": "sarah@example.com",
            "body": "Hi, let's schedule a 30-minute sync next Monday at 3pm via Google Meet with alex@example.com."
        },
        "auto_send": False,
        "email_id": "graph-test-meeting-1",
        "subject": "Q4 Project Sync",
        "body": "Hi, let's schedule a 30-minute sync next Monday at 3pm via Google Meet with alex@example.com.",
        "sender": "sarah@example.com",
        "errors": []
    }

    config = {"configurable": {"thread_id": "test-graph-thread-1"}}
    final_state = email_graph.invoke(initial_state, config=config)

    assert final_state["intent"] == "meeting"
    assert "entities" in final_state
    assert len(final_state["entities"].get("dates", [])) > 0
    assert final_state["can_propose_meeting"] is True
    assert any(proposal["kind"] == "meeting" for proposal in final_state["proposals"])
    assert final_state["reply_body"] != ""

def test_email_graph_ambiguous_meeting_flow():
    """Test LangGraph flow when meeting details are missing (supervisor safety gate)."""
    initial_state: EmailAgentState = {
        "email_data": {
            "id": "graph-test-ambiguous-1",
            "subject": "Quick meeting sometime",
            "sender": "partner@example.com",
            "body": "Can we meet sometime next month?"
        },
        "auto_send": False,
        "email_id": "graph-test-ambiguous-1",
        "subject": "Quick meeting sometime",
        "body": "Can we meet sometime next month?",
        "sender": "partner@example.com",
        "errors": []
    }

    config = {"configurable": {"thread_id": "test-graph-thread-2"}}
    final_state = email_graph.invoke(initial_state, config=config)

    # Supervisor should catch ambiguity
    if final_state["intent"] == "meeting":
        assert final_state["can_propose_meeting"] is False
        assert len(final_state["warnings"]) > 0
        assert len(final_state["clarifications"]) > 0
        # Meeting should NOT be scheduled
        assert not any(proposal["kind"] == "meeting" for proposal in final_state["proposals"])

def test_email_processor_adapter_response_schema():
    """Verify that email_processor.process_email returns the strict ProcessResultResponse schema."""
    email_data = {
        "id": "graph-adapter-test",
        "subject": "Action items for website release",
        "sender": "techlead@example.com",
        "body": "Please finish the following:\n- Action item: Update frontend CSS (Owner: Alex, high priority)\n- Task: Deploy backend container"
    }

    res = email_processor.process_email(email_data=email_data, auto_send=False)

    assert res["email_id"] == "graph-adapter-test"
    assert "analysis" in res
    assert "entities" in res
    assert "actions" in res
    assert "clarifications" in res

    # Schema checks
    assert "intent" in res["analysis"]
    assert "urgency" in res["analysis"]
    assert "confidence" in res["analysis"]
    assert "method" in res["analysis"]

    assert "dates" in res["entities"]
    assert "attendees" in res["entities"]

    assert "meeting_scheduled" in res["actions"]
    assert "tasks_created" in res["actions"]
    assert "reply" in res["actions"]
    assert res["actions"]["tasks_created"] == []
    assert res["actions"]["reply"]["sent"] is None

    assert "is_valid" in res["clarifications"]
    assert "warnings" in res["clarifications"]
    assert "questions" in res["clarifications"]
