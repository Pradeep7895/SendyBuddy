from .auth import router as auth_router
from .emails import router as emails_router
from .tasks import router as tasks_router
from .calendar import router as calendar_router

__all__ = ["auth_router", "emails_router", "tasks_router", "calendar_router"]

