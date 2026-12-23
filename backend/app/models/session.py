from sqlalchemy import Column, Integer, String, Boolean
from backend.app.database.session import Base


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id = Column(String(64), primary_key=True)
    google_subject = Column(String(255), nullable=False)
    email = Column(String(255), nullable=False)
    name = Column(String(255), nullable=False)
    csrf_token = Column(String(64), nullable=False)
    created_at = Column(Integer, nullable=False)
    expires_at = Column(Integer, nullable=False)
    revoked = Column(Boolean, nullable=False, default=False)


class OAuthAttempt(Base):
    __tablename__ = "oauth_attempts"

    state_hash = Column(String(64), primary_key=True)
    browser_hash = Column(String(64), nullable=False)
    code_verifier = Column(String(128), nullable=False)
    nonce = Column(String(64), nullable=False)
    expires_at = Column(Integer, nullable=False)
