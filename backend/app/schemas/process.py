from typing import Optional, List, Dict, Any
from pydantic import BaseModel

class AnalysisBlock(BaseModel):
    intent: str
    urgency: str
    confidence: float
    reasoning: Optional[str] = None
    method: str
    tasks_count: int
    entities_found: bool

class EntitiesBlock(BaseModel):
    dates: List[str]
    times: List[str]
    duration: int
    location: str
    attendees: List[str]
    natural_phrases: List[str]

class ScheduledMeetingBlock(BaseModel):
    event_id: Optional[str] = None
    htmlLink: Optional[str] = None
    slot: Optional[str] = None
    alternative_slots: List[str] = []
    status: str

class ActionsBlock(BaseModel):
    meeting_scheduled: ScheduledMeetingBlock
    tasks_created: List[Dict[str, Any]]
    proposals: List[Dict[str, Any]] = []
    reply: Dict[str, Any]

class ClarificationsBlock(BaseModel):
    is_valid: bool
    warnings: List[str]
    questions: List[str]

class ProcessResultResponse(BaseModel):
    email_id: str
    analysis: AnalysisBlock
    entities: EntitiesBlock
    actions: ActionsBlock
    clarifications: ClarificationsBlock

