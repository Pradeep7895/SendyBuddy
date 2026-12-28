import os
from pathlib import Path
from urllib.parse import urlsplit
from dotenv import load_dotenv
from backend.app.core.runtime import runtime_home

# Base directory is 3 levels up from backend/app/core (project root)
BASE_DIR = Path(__file__).resolve().parent.parent.parent.parent
RUNTIME_DIR = runtime_home(BASE_DIR)
load_dotenv(RUNTIME_DIR / ".env")

# Disable email tracing before importing LangChain components.
for flag in ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2"):
    os.environ[flag] = "false"


def frontend_origin(value: str) -> str:
    origin = value.rstrip("/")
    parsed = urlsplit(origin)
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname
            or parsed.username is not None or parsed.password is not None
            or parsed.path or parsed.query or parsed.fragment
            or any(c.isspace() or c in "*\\," for c in value)):
        raise ValueError("APP_ORIGIN must be one explicit HTTP or HTTPS origin.")
    return origin


def validate_production_origin(environment, origin, callback):
    if environment not in {'development', 'production'}:
        raise ValueError('APP_ENV must be development or production.')
    if environment == 'production':
        parsed = urlsplit(frontend_origin(origin))
        if parsed.scheme != 'https' or parsed.hostname in {'localhost', '127.0.0.1', '::1'}:
            raise ValueError('Production requires an explicit public HTTPS origin.')
        if callback != origin.rstrip('/') + '/auth/callback':
            raise ValueError('Production callback must match the application HTTPS origin.')

class Settings:
    APP_ENV: str = os.getenv('APP_ENV', 'development')
    DATABASE_AUTO_MIGRATE: bool = os.getenv('DATABASE_AUTO_MIGRATE', 'false' if APP_ENV == 'production' else 'true').lower() == 'true'
    EXTERNAL_AI_ENABLED: bool = os.getenv("EXTERNAL_AI_ENABLED", "false").lower() == "true"
    EXTERNAL_AI_ALLOWED_ORIGINS: str = os.getenv("EXTERNAL_AI_ALLOWED_ORIGINS", "")
    # Project Info
    PROJECT_NAME: str = "SendyBuddy"
    VERSION: str = "1.0.0"

    # Generative Engine OpenAI settings (Company Gateway)
    GENERATIVE_ENGINE_URL: str = os.getenv("GENERATIVE_ENGINE_URL", "https://api.openai.com/v1")
    GENERATIVE_ENGINE_API_KEY: str = os.getenv("GENERATIVE_ENGINE_API_KEY", "")
    GENERATIVE_ENGINE_MODEL: str = os.getenv("GENERATIVE_ENGINE_MODEL", "gpt-4o-mini")

    # PostgreSQL Database settings
    DATABASE_URL: str = os.getenv("DATABASE_URL", "postgresql://localhost:5432/email_copilot_langgraph_db")

    if DATABASE_URL == "sqlite:///tasks_fallback.db":
        DATABASE_URL = "sqlite:///" + (RUNTIME_DIR / "tasks_fallback.db").as_posix()

    # Google OAuth settings
    CREDENTIALS_FILE: str = str(RUNTIME_DIR / os.getenv("CREDENTIALS_FILE", "credentials.json"))
    BACKEND_PORT: int = int(os.getenv("BACKEND_PORT", 8000))
    APP_ORIGIN: str = frontend_origin(os.getenv("APP_ORIGIN", "http://localhost:5173"))
    REDIRECT_URI: str = os.getenv("REDIRECT_URI", f"{APP_ORIGIN}/auth/callback")
    ALLOWED_GOOGLE_EMAIL: str = os.getenv("ALLOWED_GOOGLE_EMAIL", "").strip().lower()
    ALLOWED_GOOGLE_EMAILS: str = os.getenv("ALLOWED_GOOGLE_EMAILS", "")
    LEGACY_DATA_OWNER_EMAIL: str = os.getenv("LEGACY_DATA_OWNER_EMAIL", "").strip().lower()
    SESSION_TTL_SECONDS: int = int(os.getenv("SESSION_TTL_SECONDS", "28800"))

    # Calendar and Business Hours
    BUSINESS_START_HOUR: int = int(os.getenv("BUSINESS_START_HOUR", 9))
    BUSINESS_END_HOUR: int = int(os.getenv("BUSINESS_END_HOUR", 17))
    DEFAULT_MEETING_DURATION: int = int(os.getenv("DEFAULT_MEETING_DURATION", 30))
    TIMEZONE: str = os.getenv("TIMEZONE", "UTC")

settings = Settings()
validate_production_origin(settings.APP_ENV, settings.APP_ORIGIN, settings.REDIRECT_URI)


def allowed_google_emails() -> set[str]:
    addresses = settings.ALLOWED_GOOGLE_EMAILS.split(",") + [settings.ALLOWED_GOOGLE_EMAIL]
    return {email.strip().lower() for email in addresses if email.strip()}

