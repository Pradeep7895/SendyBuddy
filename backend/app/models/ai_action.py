from sqlalchemy import Column, Integer, JSON, String, Text, Boolean
from backend.app.database.base import Base


class RecoveryState(Base):
    __tablename__ = 'recovery_state'
    id = Column(Integer, primary_key=True)
    pending_review = Column(Boolean, nullable=False)


class OperationClaim(Base):
    """Durable, account-scoped reservation made before invoking a provider."""
    __tablename__ = "operation_claims"
    key = Column(String(64), primary_key=True)
    fingerprint = Column(String(64), nullable=False)
    result = Column(JSON, nullable=True)


class SendOperation(Base):
    __tablename__ = 'send_operations'
    id = Column(String(64), primary_key=True)
    account_id = Column(String(255), nullable=False, index=True)
    fingerprint = Column(String(64), nullable=False)
    status = Column(String(20), nullable=False)
    created_at = Column(Integer, nullable=False)
    updated_at = Column(Integer, nullable=False)
    result = Column(JSON, nullable=True)


class SendContentGuard(Base):
    __tablename__ = 'send_content_guards'
    key = Column(String(64), primary_key=True)
    operation_id = Column(String(64), nullable=False)


class ActionEffect(Base):
    __tablename__ = 'action_effects'
    key = Column(String(64), primary_key=True)
    account_id = Column(String(255), nullable=False, index=True)
    action_id = Column(String(32), nullable=False, index=True)
    kind = Column(String(20), nullable=False)
    status = Column(String(20), nullable=False)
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
