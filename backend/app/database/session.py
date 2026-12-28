from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from backend.app.database.base import Base, schema_metadata
from backend.app.database.connection import driver_url
from backend.app.core.config import settings
from backend.app.core.logger import logger

class DatabaseManager:
    def __init__(self, db_url: str = settings.DATABASE_URL):
        self.db_url = db_url
        self.engine = None
        self.SessionLocal = None
        self.is_connected = False
        self.using_fallback = False
        self.init_db()

    def init_db(self):
        try:
            self.engine = create_engine(driver_url(self.db_url), pool_pre_ping=True, hide_parameters=True)
            from backend.app.database.migrations import migrate, verify_schema
            metadata = schema_metadata()
            if settings.DATABASE_AUTO_MIGRATE:
                if settings.APP_ENV == 'production':
                    raise RuntimeError('Production schema changes require the migration command.')
                migrate(self.engine, metadata)
            with self.engine.connect() as connection:
                verify_schema(connection, metadata)
        except Exception as exc:
            if self.engine is not None:
                self.engine.dispose()
            logger.error("Database startup failed (%s).", type(exc).__name__)
            raise ConnectionError("Check the configured database connection and schema.") from None
        self.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        self.is_connected = True

    def get_session(self) -> Session:
        if not self.SessionLocal:
            raise ConnectionError("Database session could not be established.")
        return self.SessionLocal()

db_manager = DatabaseManager()
engine = db_manager.engine
SessionLocal = db_manager.SessionLocal

def get_db():
    """FastAPI dependency for database sessions."""
    db = db_manager.get_session()
    try:
        yield db
    finally:
        db.close()

