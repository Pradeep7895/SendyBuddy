import re
from typing import Dict, Any, List
from pydantic import BaseModel, Field
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import JsonOutputParser

from backend.app.core.logger import logger
from backend.app.graph.state import EmailAgentState
from backend.app.graph.llm import get_llm

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")

class ClarificationOutput(BaseModel):
    questions: List[str] = Field(default_factory=list, description="Refined, polite clarification questions")

def supervisor_node(state: EmailAgentState) -> Dict[str, Any]:
    """
    Supervisor / Safety Gatekeeper.
    Validates data integrity for meetings and tasks.
    Determines can_propose_meeting and is_valid, and refines clarification prompts.
    """
    intent = state.get("intent", "other")
    entities = state.get("entities", {})
    tasks = state.get("tasks", [])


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
        valid_attendees = [a for a in attendees if EMAIL_REGEX.match(a.strip())]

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

        if not owner or str(owner).strip() == "":
            warnings.append(f"Task '{title}' has no designated owner.")
            clarifications.append(f"Who should be assigned as the owner for the task: '{title}'?")

        if not due_date or str(due_date).strip() == "":
            warnings.append(f"Task '{title}' is missing a specific deadline.")
            clarifications.append(f"When is the target completion date for '{title}'?")

    # 3. Optional AI Polishing of Clarification Questions
    if clarifications:
        llm = get_llm(temperature=0.2)
        if llm:
            try:
                prompt = ChatPromptTemplate.from_messages([
                    ("system", (
                        "You are an executive assistant. Consolidate and refine the following list of clarification questions "
                        "into concise, courteous questions. Return a strictly valid JSON object with key 'questions' containing a list of strings."
                    )),
                    ("user", "Draft Questions: {questions}")
                ])
                parser = JsonOutputParser(pydantic_object=ClarificationOutput)
                chain = prompt | llm | parser
                refined = chain.invoke({"questions": clarifications})
                if refined and refined.get("questions"):
                    clarifications = refined["questions"]
            except Exception as ex:
                logger.debug('supervisor_node: Clarification polishing skipped')

    confidence = state.get("confidence", 0)
    if type(confidence) not in (int, float) or not 0.7 <= confidence <= 1:
        warnings.append("Insufficient classification confidence.")
    is_valid = len(warnings) == 0

    return {
        "is_valid": is_valid,
        "can_propose_meeting": can_propose_meeting and is_valid,
        "warnings": warnings,
        "clarifications": clarifications
    }

