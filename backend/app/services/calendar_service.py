from backend.app.core.provider_lock import serialized
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Any, Optional
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from backend.app.core.logger import logger
from backend.app.services.gmail_service import GmailAPI
from backend.app.core.account_context import current_account

class GoogleCalendarAPI:
    """
    Google Calendar API v3 wrapper for free/busy checking, event creation,
    and 30-day meeting queries with attendee formatting and link generation.
    """
    def __init__(self, gmail: GmailAPI):
        self.gmail = gmail
        self.provider_lock = gmail.provider_lock
        self.service = None

    def _init_service(self):
        """Initializes Calendar API client from GmailAPI credentials if available."""
        if self.gmail.is_authenticated and self.gmail.creds:
            try:
                self.service = build("calendar", "v3", credentials=self.gmail.creds)
                logger.info("GoogleCalendarAPI client initialized successfully.")
            except Exception as e:
                logger.error('Failed to build Google Calendar service')
                self.service = None

    @serialized
    def ensure_service(self):
        """Re-checks service availability."""
        if not self.service and self.gmail.is_authenticated and self.gmail.creds:
            self._init_service()
        return self.service is not None

    @serialized
    def find_free_busy_slots(
        self,
        time_min: datetime,
        time_max: datetime,
        calendar_ids: Optional[List[str]] = None
    ) -> List[Dict[str, str]]:
        """Queries free/busy times for calendar within given window."""
        if not self.ensure_service():
            raise RuntimeError("Calendar connection is unavailable.")

        cals = calendar_ids or ["primary"]
        body = {
            "timeMin": time_min.isoformat(),
            "timeMax": time_max.isoformat(),
            "items": [{"id": c} for c in cals]
        }

        try:
            result = self.service.freebusy().query(body=body).execute()
            calendars_data = result.get("calendars", {})
            busy_intervals = []
            for cal_id in cals:
                calendar = calendars_data.get(cal_id)
                if result.get("errors") or not isinstance(calendar, dict) or calendar.get("errors") or not isinstance(calendar.get("busy"), list):
                    raise RuntimeError("Incomplete calendar availability.")
                cal_busy = calendar["busy"]
                busy_intervals.extend(cal_busy)
            return busy_intervals
        except HttpError as e:
            logger.error("Calendar free/busy query failed (HTTP %s).", e.resp.status)
            raise RuntimeError("Calendar availability could not be verified.") from None
        except Exception as e:
            logger.error("Calendar free/busy query failed (%s).", type(e).__name__)
            raise RuntimeError("Calendar availability could not be verified.") from None

    @serialized
    def check_approved_slot_availability(self, start: datetime, end: datetime) -> bool:
        """Return availability only after a successful, complete live free/busy check."""
        if not self.ensure_service():
            raise RuntimeError("Calendar connection is unavailable.")
        response = self.service.freebusy().query(body={
            "timeMin": start.isoformat(), "timeMax": end.isoformat(),
            "items": [{"id": "primary"}],
        }).execute()
        primary = response.get("calendars", {}).get("primary")
        if response.get("errors") or not isinstance(primary, dict) or primary.get("errors") \
                or not isinstance(primary.get("busy"), list):
            raise RuntimeError("Calendar availability could not be verified.")
        for interval in primary["busy"]:
            busy_start = datetime.fromisoformat(interval["start"].replace("Z", "+00:00"))
            busy_end = datetime.fromisoformat(interval["end"].replace("Z", "+00:00"))
            if busy_start.tzinfo is None or busy_end.tzinfo is None or busy_end <= busy_start:
                raise RuntimeError("Calendar returned an invalid availability interval.")
            if busy_start < end and busy_end > start:
                return False
        return True

    @serialized
    def create_calendar_event(
        self,
        summary: str,
        start_time: datetime,
        end_time: datetime,
        attendees: Optional[List[str]] = None,
        description: Optional[str] = None,
        location: Optional[str] = None,
        *, event_id: str
    ) -> Dict[str, Any]:
        """Create the exact previously approved event in a live calendar."""
        if not self.ensure_service():
            raise RuntimeError("Calendar connection is unavailable.")

        attendee_list = [{"email": a.strip()} for a in (attendees or []) if a and "@" in a]

        event_body = {
            "id": event_id,
            "summary": summary,
            "description": description or "Scheduled after user approval.",
            "location": location or "Google Meet",
            "start": {
                "dateTime": start_time.isoformat(),
                "timeZone": "UTC"
            },
            "end": {
                "dateTime": end_time.isoformat(),
                "timeZone": "UTC"
            },
            "attendees": attendee_list,
        }
        if (location or "Google Meet").strip().lower() == "google meet":
            event_body["conferenceData"] = {
                "createRequest": {
                    "requestId": event_id,
                    "conferenceSolutionKey": {"type": "hangoutsMeet"}
                }
            }

        try:
            event = self.service.events().insert(
                calendarId="primary",
                body=event_body,
                sendUpdates="all",
                conferenceDataVersion=1
            ).execute()

            if event.get("id") != event_id or event.get("status") != "confirmed":
                raise RuntimeError("Calendar did not confirm event creation.")
            logger.info('Calendar event successfully created')
            return {
                "id": event.get("id"),
                "summary": event.get("summary"),
                "start": event.get("start", {}).get("dateTime"),
                "end": event.get("end", {}).get("dateTime"),
                "htmlLink": event.get("htmlLink", ""),
                "location": event.get("location", location),
                "attendees": [a.get("email") for a in event.get("attendees", [])],
                "mode": "live"
            }
        except HttpError as e:
            logger.error('Google Calendar API event creation failed')
            raise
        except Exception as e:
            logger.error('Unexpected error in create_calendar_event')
            raise

    @serialized
    def get_confirmed_event(self, event_id: str):
        """Read the original operation only; recovery never inserts an event."""
        if not self.ensure_service():
            raise RuntimeError("Calendar connection is unavailable.")
        try:
            event = self.service.events().get(calendarId='primary', eventId=event_id).execute()
        except HttpError as exc:
            if exc.resp.status in (404, 410):
                return None
            raise RuntimeError('Calendar outcome could not be verified.') from None
        if event.get('id') != event_id or event.get('status') != 'confirmed':
            return None
        return {'id': event_id, 'summary': event.get('summary'),
                'start': event.get('start', {}).get('dateTime'),
                'end': event.get('end', {}).get('dateTime'),
                'htmlLink': event.get('htmlLink', ''), 'mode': 'live'}

    @serialized
    def query_upcoming_meetings(self, days: int = 30) -> List[Dict[str, Any]]:
        """Queries upcoming meetings for next N days."""
        now = datetime.now(timezone.utc)
        time_min = now.isoformat()
        time_max = (now + timedelta(days=days)).isoformat()

        if not self.ensure_service():
            raise RuntimeError("Calendar connection is unavailable.")

        try:
            events = self.service.events()
            query = events.list(
                calendarId="primary",
                timeMin=time_min,
                timeMax=time_max,
                maxResults=50,
                singleEvents=True,
                orderBy="startTime"
            )
            formatted_events = []
            while query is not None:
                page = query.execute()
                formatted_events.extend(self._format_event(item) for item in page.get("items", []))
                if not page.get("nextPageToken"):
                    break
                query = events.list_next(query, page)

            return formatted_events

        except HttpError as e:
            logger.error("Calendar event query failed (HTTP %s).", e.resp.status)
            raise RuntimeError("Calendar events could not be loaded.") from None
        except Exception as e:
            logger.error("Calendar event query failed (%s).", type(e).__name__)
            raise RuntimeError("Calendar events could not be loaded.") from None

    def _format_event(self, item: Dict[str, Any]) -> Dict[str, Any]:
        """Formats single event item."""
        start_obj = item.get("start", {})
        end_obj = item.get("end", {})

        is_all_day = "date" in start_obj and "dateTime" not in start_obj
        start_time = start_obj.get("dateTime") or start_obj.get("date")
        end_time = end_obj.get("dateTime") or end_obj.get("date")

        raw_attendees = item.get("attendees", [])
        attendee_emails = [a.get("email") or a.get("displayName", "Attendee") for a in raw_attendees]

        displayed_attendees = attendee_emails[:3]
        remaining_count = max(0, len(attendee_emails) - 3)

        return {
            "id": item.get("id"),
            "summary": item.get("summary", "(No Title)"),
            "description": item.get("description", ""),
            "start_time": start_time,
            "end_time": end_time,
            "is_all_day": is_all_day,
            "location": item.get("location", "Virtual"),
            "htmlLink": item.get("htmlLink", ""),
            "attendees": attendee_emails,
            "displayed_attendees": displayed_attendees,
            "remaining_count": remaining_count,
            "total_attendees": len(attendee_emails),
            "recurring": "recurringEventId" in item
        }

def get_calendar_service() -> GoogleCalendarAPI:
    return current_account().calendar

