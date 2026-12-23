from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from backend.app.core.config import settings
from backend.app.core.logger import logger

Base = declarative_base()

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
            self.engine = create_engine(self.db_url, pool_pre_ping=True, hide_parameters=True)
            from backend.app.models.task import TaskModel  # noqa: F401
            from backend.app.models.email import EmailModel  # noqa: F401
            from backend.app.models.session import AuthSession, OAuthAttempt  # noqa: F401
            from backend.app.models.ai_action import AIAction  # noqa: F401
            from backend.app.database.account_migration import migrate_account_ownership
            Base.metadata.create_all(bind=self.engine)
            migrate_account_ownership(self.engine)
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

