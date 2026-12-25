from threading import RLock
from time import time, monotonic
from contextlib import contextmanager

from backend.app.core.account_context import AccountContext
from backend.app.services.gmail_service import GmailAPI
from backend.app.services.calendar_service import GoogleCalendarAPI


class AccountConnections:
    """In-memory Google clients keyed by verified application session ID."""

    def __init__(self):
        self._connections: dict[str, tuple[AccountContext, int]] = {}
        self._lock = RLock()
        self._last_activity = {}

    @contextmanager
    def session_changes(self):
        with self._lock:
            yield

    def _remove(self, session_id: str):
        self._last_activity.pop(session_id, None)
        entry = self._connections.pop(session_id, None)
        if entry is not None:
            account, _ = entry
            account.gmail.logout()
            account.calendar.service = None

    def _expire(self):
        now = int(time())
        for session_id, (_, expiry) in list(self._connections.items()):
            if expiry <= now or monotonic() - self._last_activity[session_id] >= 15 * 60:
                self._remove(session_id)

    def connect(self, subject: str, session_id: str, expires_at: int, credentials, service):
        gmail = GmailAPI()
        gmail.activate_credentials(credentials, service, session_id, subject)
        account = AccountContext(subject, session_id, gmail, GoogleCalendarAPI(gmail))
        with self._lock:
            self._expire()
            for previous_id, (previous, _) in list(self._connections.items()):
                if previous.subject == subject:
                    self._remove(previous_id)
            self._last_activity[session_id] = monotonic()
            self._connections[session_id] = (account, expires_at)
        return account

    def get(self, session_id: str) -> AccountContext | None:
        with self._lock:
            self._expire()
            entry = self._connections.get(session_id)
            return entry[0] if entry else None

    def touch(self, session_id):
        with self._lock:
            self._expire()
            if session_id not in self._connections:
                return False
            self._last_activity[session_id] = monotonic()
            return True

    def disconnect(self, session_id: str):
        with self._lock:
            self._remove(session_id)


account_connections = AccountConnections()
