import re
from typing import Dict, Any
from backend.app.core.logger import logger
from backend.app.core.exceptions import AIUnavailableError
from backend.app.utils.ai_client import ai_client

class EmailClassifier:
    """
    Classifies email subject and body to determine:
    1. Intent: 'meeting', 'task', 'question', 'other'
    2. Urgency: 'high', 'medium', 'low'
    Uses Generative Engine OpenAI JSON model with fallback to keyword heuristics.
    """

    MEETING_KEYWORDS = [
        r"\bmeet\b", r"\bmeeting\b", r"\bsync\b", r"\bcatch up\b", r"\b1:1\b",
        r"\bcalendar\b", r"\bschedule\b", r"\bcall\b", r"\bzoom\b", r"\bteams\b",
        r"\bgoogle meet\b", r"\bappointment\b", r"\bhangout\b"
    ]

    TASK_KEYWORDS = [
        r"\btodo\b", r"\bto-do\b", r"\baction item\b", r"\baction required\b",
        r"\bdeliverable\b", r"\bdeadline\b", r"\bassigned\b", r"\bplease review\b",
        r"\bplease complete\b", r"\bby eod\b", r"\btask\b", r"\bfollow up on\b"
    ]

    QUESTION_KEYWORDS = [
        r"\?", r"\bcan you\b", r"\bcould you\b", r"\bwhat is\b", r"\bhow do\b",
        r"\bwhere is\b", r"\bwhen will\b", r"\bwhy is\b", r"\bany update\b"
    ]

    URGENT_HIGH_KEYWORDS = [
        r"\burgent\b", r"\basap\b", r"\bemergency\b", r"\bcritical\b",
        r"\bimmediately\b", r"\btime sensitive\b", r"\btoday\b", r"\bblocker\b"
    ]

    URGENT_MED_KEYWORDS = [
        r"\bsoon\b", r"\bthis week\b", r"\bimportant\b", r"\breminder\b",
        r"\bpriority\b", r"\bneeded\b"
    ]

    def classify(self, subject: str, body: str) -> Dict[str, Any]:
        """Classifies the email using AI if available, falling back to rule-based heuristics."""
        try:
            return self._classify_with_ai(subject, body)
        except AIUnavailableError as e:
            logger.warning('AI classifier unavailable')
            return self._classify_with_heuristics(subject, body)
        except Exception as e:
            logger.error('Unexpected error in AI classification')
            return self._classify_with_heuristics(subject, body)

    def _classify_with_ai(self, subject: str, body: str) -> Dict[str, Any]:
        system_prompt = (
            "You are an expert executive email classifier. Analyze the subject and body.\n"
            "Return a strictly valid JSON object with:\n"
            "- intent: exactly one of ['meeting', 'task', 'question', 'other']\n"
            "- urgency: exactly one of ['high', 'medium', 'low']\n"
            "- confidence: float between 0.0 and 1.0\n"
            "- reasoning: short 1-sentence explanation"
        )
        user_prompt = f"Subject: {subject}\n\nBody:\n{body[:3000]}"

        result = ai_client.generate_json(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            temperature=0.1
        )

        intent = str(result.get("intent", "other")).lower()
        if intent not in ["meeting", "task", "question", "other"]:
            intent = "other"

        urgency = str(result.get("urgency", "medium")).lower()
        if urgency not in ["high", "medium", "low"]:
            urgency = "medium"

        confidence = float(result.get("confidence", 0.85))
        reasoning = result.get("reasoning", "Classified via Generative Engine.")

        return {
            "intent": intent,
            "urgency": urgency,
            "confidence": confidence,
            "reasoning": reasoning,
            "method": "ai"
        }

    def _classify_with_heuristics(self, subject: str, body: str) -> Dict[str, Any]:
        combined_text = f"{subject}\n{body}".lower()

        meeting_score = sum(1 for p in self.MEETING_KEYWORDS if re.search(p, combined_text))
        task_score = sum(1 for p in self.TASK_KEYWORDS if re.search(p, combined_text))
        question_score = sum(1 for p in self.QUESTION_KEYWORDS if re.search(p, combined_text))

        if meeting_score >= max(task_score, question_score, 1):
            intent = "meeting"
            reason = f"Keyword matches for meeting: {meeting_score}"
        elif task_score >= max(question_score, 1):
            intent = "task"
            reason = f"Keyword matches for task: {task_score}"
        elif question_score >= 1 or "?" in subject:
            intent = "question"
            reason = f"Question patterns detected: {question_score}"
        else:
            intent = "other"
            reason = "No distinctive keywords found; classified as other"

        if any(re.search(p, combined_text) for p in self.URGENT_HIGH_KEYWORDS):
            urgency = "high"
        elif any(re.search(p, combined_text) for p in self.URGENT_MED_KEYWORDS):
            urgency = "medium"
        else:
            urgency = "low"

        return {
            "intent": intent,
            "urgency": urgency,
            "confidence": 0.70,
            "reasoning": reason,
            "method": "fallback_keywords"
        }

classifier = EmailClassifier()

