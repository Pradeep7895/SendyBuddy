import sys
from fastapi.exceptions import RequestValidationError
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, HTMLResponse

from backend.app.core.config import settings
from backend.app.core.limits import RequestLimits
from backend.app.core.logger import logger
from backend.app.api.api_router import api_router

app = FastAPI(
    title=settings.PROJECT_NAME,
    description="Enterprise FastAPI backend for Gmail, Calendar, AI extraction, and PostgreSQL task tracking.",
    version=settings.VERSION,
)

app.add_middleware(RequestLimits)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.APP_ORIGIN],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": "Invalid request. Check the submitted fields and attachments."})


@app.middleware("http")
async def protect_request_details(request: Request, call_next):
    try:
        return await call_next(request)
    except Exception as exc:
        logger.error("Unhandled request failure (%s).", type(exc).__name__)
        return JSONResponse(status_code=500, content={"detail": "Request could not be completed."})


@app.get("/", response_class=HTMLResponse)
async def root():
    return HTMLResponse("<h2>SendyBuddy</h2><p>Status: Online</p>")


app.include_router(api_router)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.app.main:app", host="127.0.0.1", port=settings.BACKEND_PORT, reload=True, access_log=False)
