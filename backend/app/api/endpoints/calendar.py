from fastapi import APIRouter, HTTPException, Query
from backend.app.core.logger import logger
from backend.app.services.calendar_service import get_calendar_service

router = APIRouter(prefix="/api", tags=["Calendar & Meetings"])

@router.get("/scheduled-meetings")
async def get_scheduled_meetings(days: int = Query(30, ge=1, le=90)):
    """Fetch upcoming calendar events for next 30 days."""
    try:
        meetings = get_calendar_service().query_upcoming_meetings(days=days)
        return {"meetings": meetings, "count": len(meetings)}
    except Exception as e:
        logger.error("Calendar query failed (%s).", type(e).__name__)
        raise HTTPException(status_code=503, detail="Calendar events could not be loaded.") from None

