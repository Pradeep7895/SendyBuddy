from zoneinfo import ZoneInfo
from datetime import datetime, timedelta, time, timezone
from typing import List, Dict, Any, Optional
from dateutil import parser as date_parser
from backend.app.core.config import settings
from backend.app.core.logger import logger
from backend.app.services.calendar_service import get_calendar_service

class CalendarSlotFinder:
    """
    Finds available meeting slots by cross-referencing Google Calendar free/busy periods.
    Proposes 3 alternative slots within standard business hours (9 AM - 5 PM)
    for read-only availability suggestions.
    """

    def __init__(self, cal_api=None):
        self._cal_api = cal_api
        self.business_start = settings.BUSINESS_START_HOUR  # 9
        self.business_end = settings.BUSINESS_END_HOUR      # 17

    @property
    def cal_api(self):
        return self._cal_api if self._cal_api is not None else get_calendar_service()

    def find_slots(
        self,
        target_date: Optional[datetime] = None,
        preferred_time_str: Optional[str] = None,
        duration_minutes: int = 30
    ) -> List[Dict[str, Any]]:
        """Calculates 3 alternative available slots on target date within business hours."""
        zone = ZoneInfo(settings.TIMEZONE)
        now = datetime.now(zone)
        base_date = target_date or (now + timedelta(days=1))
        if base_date.tzinfo is None:
            base_date = base_date.replace(tzinfo=zone)
        else:
            base_date = base_date.astimezone(zone)
        if type(duration_minutes) is not int or not 1 <= duration_minutes <= 480:
            raise ValueError("Meeting duration must be between 1 and 480 minutes.")

        # Skip weekend
        if base_date.weekday() == 5:
            base_date += timedelta(days=2)
        elif base_date.weekday() == 6:
            base_date += timedelta(days=1)

        day_start = datetime.combine(
            base_date.date(),
            time(hour=self.business_start, minute=0),
            tzinfo=zone
        )
        day_end = datetime.combine(
            base_date.date(),
            time(hour=self.business_end, minute=0),
            tzinfo=zone
        )

        busy_intervals = self.cal_api.find_free_busy_slots(time_min=day_start, time_max=day_end)
        parsed_busy = []
        for b in busy_intervals:
            try:
                b_start = date_parser.parse(b["start"])
                b_end = date_parser.parse(b["end"])
                if b_start.tzinfo is None or b_end.tzinfo is None or b_end <= b_start:
                    raise ValueError("Calendar returned an invalid busy interval.")
                parsed_busy.append((b_start.astimezone(timezone.utc), b_end.astimezone(timezone.utc)))
            except (KeyError, TypeError, ValueError) as exc:
                raise RuntimeError("Calendar availability could not be verified.") from exc

        available_slots: List[Dict[str, Any]] = []

        # If user had preferred time, evaluate it first
        if preferred_time_str:
            try:
                pref_start = date_parser.parse(preferred_time_str, default=day_start.replace(tzinfo=None))
                if pref_start.tzinfo is None:
                    pref_start = pref_start.replace(tzinfo=zone)
                pref_start = pref_start.astimezone(zone)
                pref_end = pref_start + timedelta(minutes=duration_minutes)

                if now < pref_start and day_start <= pref_start and pref_end <= day_end:
                    if not self._is_overlapping(pref_start, pref_end, parsed_busy):
                        available_slots.append({
                            "start": pref_start.isoformat(),
                            "end": pref_end.isoformat(),
                            "label": pref_start.strftime("%A, %b %d at %I:%M %p %Z"),
                            "is_preferred": True
                        })
            except Exception as e:
                logger.debug('Preferred time parse skipped')

        # Scan business hours in 30-min intervals
        current_cursor = day_start
        step = timedelta(minutes=30)
        dur = timedelta(minutes=duration_minutes)

        while current_cursor + dur <= day_end and len(available_slots) < 3:
            slot_start = current_cursor
            slot_end = current_cursor + dur

            already_included = any(s["start"] == slot_start.isoformat() for s in available_slots)
            if not already_included:
                if not self._is_overlapping(slot_start, slot_end, parsed_busy):
                    if slot_start > now:
                        available_slots.append({
                            "start": slot_start.isoformat(),
                            "end": slot_end.isoformat(),
                            "label": slot_start.strftime("%A, %b %d at %I:%M %p %Z"),
                            "is_preferred": False
                        })

            current_cursor += step

        # Probe following day if needed
        if len(available_slots) < 3:
            next_day_start = day_start + timedelta(days=1)
            next_day_end = day_end + timedelta(days=1)
            while next_day_start.weekday() >= 5:
                next_day_start += timedelta(days=1)
                next_day_end += timedelta(days=1)
            next_busy = self.cal_api.find_free_busy_slots(time_min=next_day_start, time_max=next_day_end)
            next_parsed_busy = []
            for interval in next_busy:
                start = date_parser.parse(interval["start"])
                end = date_parser.parse(interval["end"])
                if start.tzinfo is None or end.tzinfo is None or end <= start:
                    raise RuntimeError("Calendar availability could not be verified.")
                next_parsed_busy.append((start.astimezone(timezone.utc), end.astimezone(timezone.utc)))
            current_cursor = next_day_start
            while current_cursor + dur <= next_day_end and len(available_slots) < 3:
                s_start = current_cursor
                s_end = current_cursor + dur
                if s_start > now and not self._is_overlapping(s_start, s_end, next_parsed_busy):
                    available_slots.append({
                        "start": s_start.isoformat(),
                        "end": s_end.isoformat(),
                        "label": s_start.strftime("%A, %b %d at %I:%M %p %Z"),
                        "is_preferred": False
                    })
                current_cursor += step

        return available_slots

    def _is_overlapping(self, start: datetime, end: datetime, busy_list: List[tuple]) -> bool:
        for b_start, b_end in busy_list:
            if max(start, b_start) < min(end, b_end):
                return True
        return False

calendar_slot_finder = CalendarSlotFinder()

