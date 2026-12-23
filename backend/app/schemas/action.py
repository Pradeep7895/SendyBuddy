import re
from zoneinfo import ZoneInfo
from datetime import datetime, time, timezone
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.app.core.config import settings


EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+")


class MeetingProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    summary: str = Field(min_length=1, max_length=255)
    start: AwareDatetime
    end: AwareDatetime
    attendees: list[str] = Field(min_length=1, max_length=50)
    location: str = Field(min_length=1, max_length=255)

    @field_validator("attendees")
    @classmethod
    def validate_attendees(cls, addresses):
        if any(len(a) > 254 or not EMAIL_PATTERN.fullmatch(a) for a in addresses):
            raise ValueError("Every attendee must have a valid email address.")
        return list(dict.fromkeys(a.lower() for a in addresses))

    @model_validator(mode="after")
    def validate_slot(self):
        zone = ZoneInfo(settings.TIMEZONE)
        start = self.start.astimezone(zone)
        end = self.end.astimezone(zone)
        if not 60 <= self.end.timestamp() - self.start.timestamp() <= 480 * 60:
            raise ValueError("Invalid meeting duration.")
        if start <= datetime.now(timezone.utc) or end <= start:
            raise ValueError("Meeting must have a future start and a later end.")
        if (start.date() != end.date() or start.weekday() >= 5
                or start.time() < time(settings.BUSINESS_START_HOUR)
                or end.time() > time(settings.BUSINESS_END_HOUR)):
            raise ValueError("Meeting must be within the configured local business hours.")
        return self


class TaskProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=5000)
    owner: str | None = Field(default=None, max_length=120)
    due_date: datetime | None = None
    priority: Literal["low", "medium", "high"] = "medium"


class ActionApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmed: Literal[True]
