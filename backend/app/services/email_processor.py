import hashlib
from zoneinfo import ZoneInfo
from backend.app.core.config import settings
from datetime import datetime, timezone
from typing import Any, Dict

from backend.app.core.logger import logger
from backend.app.core.account_context import current_account
from backend.app.graph.state import EmailAgentState
from backend.app.schemas.action import EMAIL_PATTERN


class EmailProcessor:
    """Analyze email content and produce drafts and action proposals for review."""

    def process_email(self, email_data: Dict[str, Any], auto_send: bool = False) -> Dict[str, Any]:
        if auto_send:
            raise ValueError("AI analysis cannot automatically send email.")
        account = current_account()
        email_id = str(email_data.get("id") or "unknown")
        initial_state: EmailAgentState = {
            "email_data": email_data,
            "email_id": email_id,
            "subject": str(email_data.get("subject") or ""),
            "body": str(email_data.get("body") or email_data.get("snippet") or ""),
            "sender": str(email_data.get("sender") or ""),
            "errors": [],
        }
        config = {
            "configurable": {
                "thread_id": hashlib.sha256(f"{account.subject}\0{email_id}".encode("utf-8")).hexdigest()
            },
            "tags": ["email-copilot", "analysis-only"],
        }
        try:
            from backend.app.graph.workflow import email_graph
            state = email_graph.invoke(initial_state, config=config)
        except Exception:
            logger.warning("Analysis graph failed; using deterministic review-only extraction.")
            state = self._fallback_analysis(initial_state)

        return self._response(state)

    def _fallback_analysis(self, state: EmailAgentState):
        from backend.app.agents.classifier import classifier
        from backend.app.agents.entity_extractor import entity_extractor
        from backend.app.agents.task_extractor import task_extractor
        from backend.app.agents.supervisor_agent import supervisor_agent
        from backend.app.agents.smart_reply_generator import smart_reply_generator
        from backend.app.graph.nodes.proposal_node import propose_actions_node

        state = dict(state)
        subject, body, sender = state["subject"], state["body"], state["sender"]
        state.update(classifier._classify_with_heuristics(subject, body))
        state["classification_method"] = "fallback_legacy"
        entities = entity_extractor._extract_with_regex(f"{subject}\n{body}", datetime.now(ZoneInfo(settings.TIMEZONE)))
        entities["attendees"] = list(dict.fromkeys(entities.get("attendees", []) + EMAIL_PATTERN.findall(sender)))
        tasks = task_extractor._extract_with_regex(body, sender)
        state.update({"entities": entities, "tasks": tasks})
        validation = supervisor_agent.validate(state["intent"], entities, tasks, state["confidence"])
        state.update(validation)
        state.update(propose_actions_node(state))
        meeting = next((p["payload"] for p in state["proposals"] if p["kind"] == "meeting"), None)
        proposed_tasks = [p["payload"] for p in state["proposals"] if p["kind"] == "task"]
        state["reply_body"] = smart_reply_generator._generate_with_template(
            email_data=state["email_data"], intent=state["intent"], entities=entities,
            tasks=proposed_tasks, meeting_proposal=meeting, clarifications=state.get("clarifications", []),
        )
        state["reply_mode"] = "template_fallback"
        return state

    def _response(self, state: EmailAgentState):
        entities = state.get("entities", {})
        proposals = state.get("proposals", [])
        has_meeting = any(p["kind"] == "meeting" for p in proposals)
        return {
            "email_id": state["email_id"],
            "analysis": {
                "intent": state.get("intent", "other"),
                "urgency": state.get("urgency", "medium"),
                "confidence": state.get("confidence", 0.0),
                "reasoning": state.get("reasoning", ""),
                "method": state.get("classification_method", "fallback"),
                "tasks_count": len(state.get("tasks", [])),
                "entities_found": bool(entities.get("dates") or entities.get("attendees")),
            },
            "entities": {
                "dates": entities.get("dates", []),
                "times": entities.get("times", []),
                "duration": entities.get("duration", 30),
                "location": entities.get("location", "Google Meet"),
                "attendees": entities.get("attendees", []),
                "natural_phrases": entities.get("natural_phrases", []),
            },
            "actions": {
                "proposals": proposals,
                "meeting_scheduled": {
                    "event_id": None, "htmlLink": None, "slot": None, "alternative_slots": [],
                    "status": "approval_required" if has_meeting else "not_applicable",
                },
                "tasks_created": [],
                "reply": {"body": state.get("reply_body", ""), "mode": state.get("reply_mode", "template_fallback"), "sent": None},
            },
            "clarifications": {
                "is_valid": state.get("is_valid", False),
                "warnings": state.get("warnings", []),
                "questions": state.get("clarifications", []),
            },
        }


email_processor = EmailProcessor()
