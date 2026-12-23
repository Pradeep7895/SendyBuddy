import re
from datetime import datetime, timedelta, timezone
from typing import Dict, Any, List, Optional
from dateutil import parser as date_parser
from backend.app.core.logger import logger
from backend.app.core.exceptions import AIUnavailableError
from backend.app.utils.ai_client import ai_client

class EntityExtractor:
    """
    Extracts dates, times, duration, location, and attendees from email content.
    Supports natural language date parsing ('tomorrow', 'next week', 'Monday at 3pm').
    Uses company Generative Engine OpenAI model with fallback to regex and dateutil.
    """

    EMAIL_PATTERN = re.compile(r"\b[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]*[a-zA-Z0-9]\b")
    DURATION_PATTERN = re.compile(r"(\d+)\s*[-\s]?\s*(mins?|minutes?|hours?|hrs?)\b", re.IGNORECASE)
    LOCATION_PATTERN = re.compile(
        r"(?:at|in|via|location:?)\s+([A-Za-z0-9\s\.\-]{3,40}(?:Room|Office|Floor|Building|Meet|Zoom|Teams|HQ|Lobby|Cafe|Online|Virtual)?[A-Za-z0-9\s\.\-]*)",
        re.IGNORECASE
    )
    TIME_PATTERN = re.compile(r"\b(\d{1,2}(?::\d{2})?\s*(?:am|pm|AM|PM))\b|\b([01]?\d|2[0-3]):([0-5]\d)\b")

    def extract(self, text: str, reference_date: Optional[datetime] = None) -> Dict[str, Any]:
        """Main extraction entry point. Attempts AI extraction first, falling back to regex."""
        ref_dt = reference_date or datetime.now(timezone.utc)
        try:
            return self._extract_with_ai(text, ref_dt)
        except AIUnavailableError as e:
            logger.warning('AI entity extraction unavailable')
            return self._extract_with_regex(text, ref_dt)
        except Exception as e:
            logger.error('Error during AI entity extraction')
            return self._extract_with_regex(text, ref_dt)

    def _extract_with_ai(self, text: str, ref_dt: datetime) -> Dict[str, Any]:
        system_prompt = (
            f"You are an executive meeting & entity extractor. The current reference date/time is {ref_dt.isoformat()}.\n"
            "Analyze the email text and return a strictly valid JSON object with the following fields:\n"
            "- dates: list of ISO date strings (YYYY-MM-DD) for any mentioned meeting dates (resolve 'tomorrow', 'next Monday', etc.)\n"
            "- times: list of 24h time strings (HH:MM) for mentioned meeting start times (e.g. '15:00' for 3pm)\n"
            "- duration_minutes: integer (default 30 if unspecified or 60 if '1 hour')\n"
            "- location: string (e.g. 'Google Meet', 'Room 301', 'Zoom', or 'Virtual' if unspecified)\n"
            "- attendees: list of email addresses mentioned or implied\n"
            "- natural_phrases: list of natural language temporal phrases found (e.g. ['tomorrow at 3pm'])"
        )
        user_prompt = f"Email content:\n{text[:3000]}"

        data = ai_client.generate_json(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            temperature=0.1
        )

        duration = data.get("duration_minutes")
        if not isinstance(duration, int) or duration <= 0:
            duration = 30

        return {
            "dates": data.get("dates", []) or [],
            "times": data.get("times", []) or [],
            "duration": duration,
            "location": data.get("location") or "Google Meet",
            "attendees": data.get("attendees", []) or [],
            "natural_phrases": data.get("natural_phrases", []) or [],
            "method": "ai"
        }

    def _extract_with_regex(self, text: str, ref_dt: datetime) -> Dict[str, Any]:
        """Robust regex + dateutil fallback for entity extraction."""
        attendees = list(set(e.rstrip(".,;:!?)") for e in self.EMAIL_PATTERN.findall(text)))

        # Extract duration
        duration = 30
        dur_match = self.DURATION_PATTERN.search(text)
        if dur_match:
            val = int(dur_match.group(1))
            unit = dur_match.group(2).lower()
            if "hour" in unit or "hr" in unit:
                duration = val * 60
            else:
                duration = val

        # Extract location
        location = "Google Meet"
        if re.search(r"\bzoom\b", text, re.IGNORECASE):
            location = "Zoom"
        elif re.search(r"\bteams\b", text, re.IGNORECASE):
            location = "Microsoft Teams"
        elif re.search(r"\bgoogle meet\b", text, re.IGNORECASE):
            location = "Google Meet"
        else:
            loc_match = self.LOCATION_PATTERN.search(text)
            if loc_match:
                cleaned_loc = loc_match.group(1).strip()
                if len(cleaned_loc) > 2:
                    location = cleaned_loc

        # Extract dates and times
        dates: List[str] = []
        times: List[str] = []
        natural_phrases: List[str] = []
        lower_text = text.lower()

        if "tomorrow" in lower_text:
            tomorrow_dt = ref_dt + timedelta(days=1)
            dates.append(tomorrow_dt.strftime("%Y-%m-%d"))
            natural_phrases.append("tomorrow")

        if "today" in lower_text:
            dates.append(ref_dt.strftime("%Y-%m-%d"))
            natural_phrases.append("today")

        if "next week" in lower_text:
            next_week_dt = ref_dt + timedelta(days=7)
            dates.append(next_week_dt.strftime("%Y-%m-%d"))
            natural_phrases.append("next week")

        weekdays = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
        for idx, day in enumerate(weekdays):
            match = re.search(rf"\b(next\s+)?{day}\b", lower_text)
            if match:
                days_ahead = idx - ref_dt.weekday()
                if days_ahead <= 0 or match.group(1):
                    days_ahead += 7
                target_date = ref_dt + timedelta(days=days_ahead)
                dates.append(target_date.strftime("%Y-%m-%d"))
                natural_phrases.append(match.group(0))

        explicit_dates = re.findall(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}/\d{1,2}/\d{2,4}\b", text)
        for ed in explicit_dates:
            try:
                parsed_d = date_parser.parse(ed, fuzzy=True, default=ref_dt)
                dates.append(parsed_d.strftime("%Y-%m-%d"))
            except Exception:
                pass

        time_matches = self.TIME_PATTERN.findall(text)
        for tm in time_matches:
            raw_time_str = tm[0] or f"{tm[1]}:{tm[2]}"
            if raw_time_str:
                try:
                    parsed_t = date_parser.parse(raw_time_str, default=ref_dt)
                    times.append(parsed_t.strftime("%H:%M"))
                    natural_phrases.append(raw_time_str)
                except Exception:
                    pass



        dates = list(dict.fromkeys(dates))
        times = list(dict.fromkeys(times))

        return {
            "dates": dates,
            "times": times,
            "duration": duration,
            "location": location,
            "attendees": attendees,
            "natural_phrases": natural_phrases,
            "method": "fallback_regex"
        }

entity_extractor = EntityExtractor()

