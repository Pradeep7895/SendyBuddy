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

class Settings:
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


def allowed_google_emails() -> set[str]:
    addresses = settings.ALLOWED_GOOGLE_EMAILS.split(",") + [settings.ALLOWED_GOOGLE_EMAIL]
    return {email.strip().lower() for email in addresses if email.strip()}

