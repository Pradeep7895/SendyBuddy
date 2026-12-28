"""External inference requires installation approval and consent for this request."""
from contextlib import contextmanager
from contextvars import ContextVar
from urllib.parse import urlsplit

from backend.app.core.config import settings

_consent = ContextVar("external_ai_consent", default=False)


def approved_destination():
    if not settings.EXTERNAL_AI_ENABLED or not settings.GENERATIVE_ENGINE_API_KEY.strip():
        return None
    try:
        url = urlsplit(settings.GENERATIVE_ENGINE_URL)
        origin = f"https://{url.netloc.lower()}"
        allowed = {v.strip().rstrip("/").lower() for v in settings.EXTERNAL_AI_ALLOWED_ORIGINS.split(",") if v.strip()}
        if (url.scheme != "https" or not url.hostname or url.username or url.password
                or url.query or url.fragment or url.port not in (None, 443)
                or origin not in allowed):
            return None
        return origin
    except ValueError:
        return None


def external_ai_allowed():
    return _consent.get() is True and approved_destination() is not None


@contextmanager
def inference_consent(approved=False):
    token = _consent.set(approved is True)
    try:
        yield
    finally:
        _consent.reset(token)
