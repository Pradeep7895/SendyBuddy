from typing import TypedDict, List, Dict, Any, Optional

class EmailAgentState(TypedDict, total=False):
    """
    Centralized State for the LangGraph Autonomous Email & Calendar Copilot.
    Passed and updated across all specialized agent nodes.
    """
    # Raw Ingestion Data
    email_data: Dict[str, Any]
    email_id: str
    subject: str
    body: str
    sender: str
    thread_id: Optional[str]
    message_id_header: Optional[str]

    # Step 1: Intent & Urgency Classification
    intent: str                  # 'meeting' | 'task' | 'question' | 'other'
    urgency: str                 # 'high' | 'medium' | 'low'
    confidence: float
    reasoning: str
    classification_method: str   # 'ai' | 'fallback_keywords'

    # Step 2: Entity & Task Extraction
    entities: Dict[str, Any]     # dates, times, duration, location, attendees, natural_phrases
    tasks: List[Dict[str, Any]]  # title, description, owner, due_date, priority
    extraction_method: str       # 'ai' | 'fallback_regex'

    # Step 3: Supervisor Gatekeeper Validation
    is_valid: bool
    can_propose_meeting: bool
    warnings: List[str]
    clarifications: List[str]

    # Read-only, validated action proposals
    proposals: List[Dict[str, Any]]

    # Step 6: Smart Reply
    reply_body: str
    reply_mode: str              # 'ai' | 'template_fallback'

    # Traceability & Resilience
    errors: List[str]

