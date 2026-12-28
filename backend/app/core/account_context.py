from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from asyncio import Lock
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backend.app.services.gmail_service import GmailAPI
    from backend.app.services.calendar_service import GoogleCalendarAPI


@dataclass(frozen=True)
class AccountContext:
    subject: str
    session_id: str
    gmail: "GmailAPI"
    calendar: "GoogleCalendarAPI"
    write_lock: Lock = field(default_factory=Lock, compare=False, repr=False)


_account: ContextVar[AccountContext | None] = ContextVar("account", default=None)


def current_account() -> AccountContext:
    account = _account.get()
    if account is None:
        raise RuntimeError("An authenticated account context is required.")
    return account


@contextmanager
def account_scope(account: AccountContext):
    token = _account.set(account)
    try:
        yield account
    finally:
        _account.reset(token)
