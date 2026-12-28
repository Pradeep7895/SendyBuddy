"""Read-only probes. Never contact Google or an inference provider."""
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text
from backend.app.database.session import db_manager
from backend.app.database.migrations import verify_schema
from backend.app.database.base import schema_metadata

router = APIRouter()


@router.get('/health/live', include_in_schema=False)
def liveness():
    return JSONResponse({'status': 'alive'}, headers={'Cache-Control': 'no-store'})


@router.get('/health/ready', include_in_schema=False)
def readiness():
    try:
        with db_manager.engine.connect() as connection:
            connection.execute(text('SELECT 1'))
            verify_schema(connection, schema_metadata())
        return JSONResponse({'status': 'ready'}, headers={'Cache-Control': 'no-store'})
    except Exception:
        return JSONResponse({'status': 'unavailable'}, status_code=503, headers={'Cache-Control': 'no-store'})
