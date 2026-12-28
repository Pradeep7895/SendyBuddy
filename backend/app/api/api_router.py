from fastapi import APIRouter, Depends
from backend.app.core.security import require_authenticated_user
from backend.app.api.endpoints.auth import router as auth_router
from backend.app.api.endpoints.emails import router as emails_router
from backend.app.api.endpoints.tasks import router as tasks_router
from backend.app.api.endpoints.calendar import router as calendar_router
from backend.app.api.endpoints.ai_actions import router as ai_actions_router
from backend.app.api.endpoints.privacy import router as privacy_router

api_router = APIRouter()

api_router.include_router(auth_router)
protected = [Depends(require_authenticated_user)]
api_router.include_router(emails_router, dependencies=protected)
api_router.include_router(tasks_router, dependencies=protected)
api_router.include_router(calendar_router, dependencies=protected)
api_router.include_router(ai_actions_router, dependencies=protected)
api_router.include_router(privacy_router, dependencies=protected)

