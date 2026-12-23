import math
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from backend.app.core.config import settings
import re
from datetime import datetime, timedelta, timezone

from pydantic import ValidationError

from backend.app.graph.state import EmailAgentState
from backend.app.schemas.action import EMAIL_PATTERN, MeetingProposal, TaskProposal


def propose_actions_node(state: EmailAgentState):
    """Translate untrusted AI output into reviewable, validated action arguments."""
    warnings = list(state.get("warnings", []))
    proposals = []
    confidence = state.get("confidence", 0.0)
    if type(confidence) not in (float, int) or not math.isfinite(confidence) or not 0.7 <= confidence <= 1:
        return {"proposals": proposals, "warnings": warnings + ["AI confidence is insufficient to propose actions."], "is_valid": False}

    if state.get("intent") == "meeting" and state.get("can_propose_meeting", True) and state.get("is_valid", True):
        try:
            entities = state.get("entities", {})
            dates = list(dict.fromkeys(entities.get("dates", [])))
            times = list(dict.fromkeys(entities.get("times", [])))
            duration = entities.get("duration")
            if (len(dates) != 1 or len(times) != 1
                    or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", dates[0])
                    or not re.fullmatch(r"\d{2}:\d{2}", times[0])
                    or type(duration) is not int or not 1 <= duration <= 480):
                raise ValueError("A unique date, time and valid duration are required.")
            text = state.get("subject", "") + " " + state.get("body", "")
            zones = set(re.findall(r"\b[A-Za-z_]+/[A-Za-z_]+(?:/[A-Za-z_]+)?\b|\b(?:UTC|GMT|IST|[ECMP][DS]T|CET|CEST|BST|JST|AEST)\b", text))
            if len(zones) > 1 or re.search(r"(?:UTC|GMT|\d{2}:\d{2})\s*[+-]\d", text):
                raise ValueError("Ambiguous timezone.")
            name = next(iter(zones), settings.TIMEZONE)
            zone = ZoneInfo(name)
            local = datetime.fromisoformat(f"{dates[0]}T{times[0]}:00").replace(tzinfo=zone)
            if local.utcoffset() != local.replace(fold=1).utcoffset():
                raise ValueError("Ambiguous or nonexistent local time.")
            start = local.astimezone(timezone.utc)
            source_text = "\n".join(str(state.get(field, "")) for field in ("sender", "subject", "body"))
            source_addresses = {address.lower() for address in EMAIL_PATTERN.findall(source_text)}
            attendees = entities.get("attendees", [])
            if not isinstance(attendees, list) or not all(isinstance(a, str) and a.lower().strip() in source_addresses for a in attendees):
                raise ValueError("An attendee was not present in the original email.")
            meeting = MeetingProposal(
                summary=("Meeting: " + " ".join(state.get("subject", "").split()))[:255],
                start=start, end=start + timedelta(minutes=duration),
                attendees=attendees, location=entities.get("location") or "Google Meet",
            )
            proposals.append({"kind": "meeting", "payload": meeting.model_dump(mode="json")})
        except (ValueError, TypeError, ValidationError, OverflowError, ZoneInfoNotFoundError):
            warnings.append("Meeting proposal blocked: clear future timing within business hours and verified attendee addresses are required.")

    seen_tasks = set()
    for candidate in state.get("tasks", [])[:25]:
        try:
            task = TaskProposal.model_validate({k: candidate[k] for k in TaskProposal.model_fields if k in candidate})
            key = task.model_dump_json()
            if key not in seen_tasks:
                seen_tasks.add(key)
                proposals.append({"kind": "task", "payload": task.model_dump(mode="json")})
        except (ValidationError, TypeError, KeyError):
            warnings.append("An extracted task was omitted because its fields were invalid.")

    return {"proposals": proposals, "warnings": warnings, "is_valid": not warnings}
