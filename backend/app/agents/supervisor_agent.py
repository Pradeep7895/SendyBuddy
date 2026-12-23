import re
from typing import Dict, Any, List
from backend.app.core.logger import logger
from backend.app.utils.ai_client import ai_client

class SupervisorAgent:
    """
    Validates meeting data (dates, times, attendees) and task data (owner, due dates).
    Generates clarification questions when critical information is missing or ambiguous.
    """

    EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")

    def validate(
        self,
        intent: str,
        entities: Dict[str, Any],
        tasks: List[Dict[str, Any]],
        confidence: float = 0.7
    ) -> Dict[str, Any]:
        """Performs validation and builds clarification questions."""
        warnings: List[str] = []
        clarifications: List[str] = []
        can_propose_meeting = False

        dates = entities.get("dates", [])
        times = entities.get("times", [])
        attendees = entities.get("attendees", [])

        # 1. Validate Meeting Requirements
        if intent == "meeting":
            has_date = bool(dates and len(dates) > 0)
            has_time = bool(times and len(times) > 0)
            valid_attendees = [a for a in attendees if self.EMAIL_REGEX.match(a.strip())]

            if not has_date:
                warnings.append("Meeting request detected, but no specific date was found.")
                clarifications.append("Could you clarify which date you would prefer for this meeting (e.g., tomorrow, next Monday)?")

            if not has_time:
                warnings.append("No specific meeting start time or timezone was mentioned.")
                clarifications.append("What time of day suits you best (e.g., 10:00 AM or 3:00 PM)?")

            if not valid_attendees:
                warnings.append("No attendee email addresses were detected in the message.")
                clarifications.append("Could you please confirm the email addresses of the attendees who should receive the invite?")

            if has_date and has_time and valid_attendees and len(valid_attendees) == len(attendees):
                can_propose_meeting = True
            elif has_date and not valid_attendees:
                can_propose_meeting = False
                warnings.append("Cannot propose a calendar invite without valid attendee email addresses.")

        # 2. Validate Task Data
        for idx, task in enumerate(tasks, start=1):
            title = task.get("title", f"Task #{idx}")
            owner = task.get("owner")
            due_date = task.get("due_date")

            if not owner or owner.strip() == "":
                warnings.append(f"Task '{title}' has no designated owner.")
                clarifications.append(f"Who should be assigned as the owner for the task: '{title}'?")

            if not due_date or str(due_date).strip() == "":
                warnings.append(f"Task '{title}' is missing a specific deadline.")
                clarifications.append(f"When is the target completion date for '{title}'?")

        if clarifications and ai_client.is_configured():
            try:
                clarifications = self._polish_clarifications_with_ai(intent, clarifications)
            except Exception as e:
                logger.debug('AI polishing skipped')

        if type(confidence) not in (float, int) or not 0.7 <= confidence <= 1:
            warnings.append("Insufficient classification confidence.")
        is_valid = len(warnings) == 0

        return {
            "is_valid": is_valid,
            "can_propose_meeting": can_propose_meeting and is_valid,
            "warnings": warnings,
            "clarifications": clarifications
        }

    def _polish_clarifications_with_ai(self, intent: str, questions: List[str]) -> List[str]:
        try:
            prompt = (
                "You are an executive assistant. Consolidate and refine the following list of clarification questions "
                "into concise, courteous questions. Return a JSON object with key 'questions' as a list of strings.\n"
                f"Questions: {questions}"
            )
            res = ai_client.generate_json(
                messages=[
                    {"role": "system", "content": "You are a professional executive supervisor."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.2
            )
            return res.get("questions", questions)
        except Exception:
            return questions

supervisor_agent = SupervisorAgent()

