from datetime import datetime, timezone
from typing import Dict, Any, Optional
from sqlalchemy import Column, Integer, String, Text, DateTime, UniqueConstraint
from backend.app.database.base import Base

class EmailModel(Base):
    """
    SQLAlchemy ORM Model for Emails table.
    Stores sent, received, draft, and AI-dispatched emails.
    """
    __tablename__ = "emails"

    id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    account_id = Column(String(255), nullable=True, index=True)
    message_id = Column(String(120), nullable=True, index=True)
    folder = Column(String(50), default="sent", index=True, nullable=False)
    sender = Column(String(255), default="me", nullable=False)
    recipient = Column(String(255), nullable=False)
    subject = Column(String(255), nullable=False, default="(No Subject)")
    body = Column(Text, nullable=False, default="")
    snippet = Column(Text, nullable=True)
    preview = Column(Text, nullable=True)
    thread_id = Column(String(100), nullable=True)
    in_reply_to = Column(String(120), nullable=True)
    status = Column(String(50), default="sent", nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)

    def to_dict(self) -> Dict[str, Any]:
        dt = self.created_at if self.created_at else datetime.now(timezone.utc)
        date_str = dt.strftime("%a, %d %b %Y %H:%M:%S +0000")

        raw_body = self.body or ""
        snip = self.snippet or (raw_body.replace("\n", " ")[:150] + "..." if len(raw_body) > 150 else raw_body)
        prev = self.preview or (raw_body.replace("\n", " ")[:200] + "..." if len(raw_body) > 200 else raw_body)

        return {
            "id": f"db-{self.id}",
            "db_id": self.id,
            "can_delete_local": True,
            "thread_id": self.thread_id or f"thread-db-{self.id}",
            "folder": self.folder,
            "subject": self.subject,
            "sender": self.sender,
            "to": self.recipient,
            "date": date_str,
            "message_id_header": self.message_id or f"<msg-db-{self.id}@copilot.local>",
            "snippet": snip,
            "body": raw_body,
            "preview": prev,
            "status": self.status,
            "created_at": dt.isoformat()
        }


class DeletedEmailModel(Base):
    """
    Registry of permanently deleted email IDs.
    Persists across server restarts and page refreshes,
    guaranteeing that deleted emails never reappear even if
    the Google OAuth token lacks the unrestricted mail.google.com scope.
    """
    __tablename__ = "deleted_emails"
    __table_args__ = (UniqueConstraint("account_id", "email_id", name="uq_deleted_emails_account_email"),)

    id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    account_id = Column(String(255), nullable=True, index=True)
    email_id = Column(String(120), index=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)


