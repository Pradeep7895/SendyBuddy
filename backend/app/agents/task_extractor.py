import re
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from dateutil import parser as date_parser
from backend.app.core.logger import logger
from backend.app.core.exceptions import AIUnavailableError
from backend.app.utils.ai_client import ai_client

class TaskExtractor:
    """
    Identifies action items and tasks from email content.
    Extracts: title, owner, due_date, priority (high/medium/low), description.
    Uses Generative Engine OpenAI model with fallback to regex pattern matching.
    """

    ACTION_BULLET_PATTERN = re.compile(
        r"(?:^|\n)\s*(?:[-*•]|\d+\.|\bTODO:?|\bAction item:?|\bTask:?)\s*(.+?)(?=\n|$)",
        re.IGNORECASE
    )
    OWNER_PATTERN = re.compile(
        r"(?:assigned to|owner:?|assignee:?|responsible:?)\s*([A-Za-z0-9_.+-]+(?:@[A-Za-z0-9-]+\.[A-Za-z0-9-.]+)?|[A-Za-z\s]{2,20})",
        re.IGNORECASE
    )
    DUE_DATE_PATTERN = re.compile(
        r"(?:due(?:\s+by|\s+on|\s+date:?)?|deadline:?|by)\s+([A-Za-z0-9\s,\/]+(?:eod|tomorrow|\d{1,2}(?:st|nd|rd|th)?|\d{4}))",
        re.IGNORECASE
    )

    def extract_tasks(self, text: str, email_sender: Optional[str] = None) -> List[Dict[str, Any]]:
        """Extracts tasks using Generative Engine AI with regex fallback."""
        try:
            return self._extract_with_ai(text, email_sender)
        except AIUnavailableError as e:
            logger.warning('AI task extraction unavailable')
            return self._extract_with_regex(text, email_sender)
        except Exception as e:
            logger.error('Error during AI task extraction')
            return self._extract_with_regex(text, email_sender)

    def _extract_with_ai(self, text: str, email_sender: Optional[str] = None) -> List[Dict[str, Any]]:
        now_str = datetime.now(timezone.utc).isoformat()
        system_prompt = (
            f"You are an executive assistant extracting action items and tasks from an email.\n"
            f"Reference timestamp: {now_str}\n"
            "Return a strictly valid JSON object with the format:\n"
            "{\n"
            '  "tasks": [\n'
            '    {\n'
            '      "title": "Concise summary of task",\n'
            '      "description": "Contextual details and action required",\n'
            '      "owner": "Assignee name or email address (or null if unstated)",\n'
            '      "due_date": "ISO format date/time or null",\n'
            '      "priority": "high" | "medium" | "low"\n'
            '    }\n'
            '  ]\n'
            "}"
        )
        user_prompt = f"Sender: {email_sender or 'Unknown'}\n\nEmail Text:\n{text[:3000]}"

        data = ai_client.generate_json(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            temperature=0.1
        )

        tasks = data.get("tasks", [])
        validated_tasks: List[Dict[str, Any]] = []

        for item in tasks:
            title = str(item.get("title", "")).strip()
            if not title:
                continue
            priority = str(item.get("priority", "medium")).lower()
            if priority not in ["high", "medium", "low"]:
                priority = "medium"

            validated_tasks.append({
                "title": title,
                "description": item.get("description") or title,
                "owner": item.get("owner"),
                "due_date": item.get("due_date"),
                "priority": priority,
                "method": "ai"
            })

        return validated_tasks

    def _extract_with_regex(self, text: str, email_sender: Optional[str] = None) -> List[Dict[str, Any]]:
        """Regex fallback for task and action item extraction."""
        tasks: List[Dict[str, Any]] = []
        matches = self.ACTION_BULLET_PATTERN.findall(text)

        request_matches = re.findall(
            r"(?:please|kindly|make sure to|could you)\s+([A-Za-z0-9\s,\.\-]{10,120})(?=\.|\n|$)",
            text,
            re.IGNORECASE
        )
        candidates = list(set(matches + request_matches))

        for raw_line in candidates:
            cleaned = raw_line.strip()
            if len(cleaned) < 5:
                continue

            priority = "medium"
            if re.search(r"\b(urgent|asap|high priority|critical)\b", cleaned, re.IGNORECASE):
                priority = "high"
            elif re.search(r"\b(low priority|whenever|optional)\b", cleaned, re.IGNORECASE):
                priority = "low"

            owner = None
            owner_match = self.OWNER_PATTERN.search(cleaned)
            if owner_match:
                owner = owner_match.group(1).strip()
            elif email_sender:
                owner = email_sender

            due_date = None
            due_match = self.DUE_DATE_PATTERN.search(cleaned)
            if due_match:
                raw_due = due_match.group(1).strip()
                try:
                    parsed_due = date_parser.parse(raw_due, fuzzy=True)
                    due_date = parsed_due.isoformat()
                except Exception:
                    pass

            title = cleaned[:80].strip()

            tasks.append({
                "title": title,
                "description": cleaned,
                "owner": owner,
                "due_date": due_date,
                "priority": priority,
                "method": "fallback_regex"
            })

        return tasks

task_extractor = TaskExtractor()

