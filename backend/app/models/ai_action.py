from sqlalchemy import Column, Integer, JSON, String, Text
from backend.app.database.session import Base


class OperationClaim(Base):
    """Durable, account-scoped reservation made before invoking a provider."""
    __tablename__ = "operation_claims"
    key = Column(String(64), primary_key=True)
    fingerprint = Column(String(64), nullable=False)
    result = Column(JSON, nullable=True)


class AIAction(Base):
    __tablename__ = "ai_actions"

    id = Column(String(32), primary_key=True)
    account_id = Column(String(255), nullable=False, index=True)
    session_id = Column(String(64), nullable=False, index=True)
    email_id = Column(String(100), nullable=False)
    kind = Column(String(20), nullable=False)
    payload = Column(JSON, nullable=False)
    status = Column(String(20), nullable=False, index=True)
    created_at = Column(Integer, nullable=False)
    expires_at = Column(Integer, nullable=False)
    result = Column(JSON, nullable=True)
    error = Column(Text, nullable=True)
