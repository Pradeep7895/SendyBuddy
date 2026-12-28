"""Schema imports are inert; runtime connections are created only on explicit use."""
from .base import Base

__all__ = ["Base", "get_db", "engine", "SessionLocal", "db_manager"]


def __getattr__(name):
    if name in {'get_db', 'engine', 'SessionLocal', 'db_manager'}:
        from . import session
        return getattr(session, name)
    raise AttributeError(name)

