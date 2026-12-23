from datetime import datetime, timezone
from typing import Dict, Any
from sqlalchemy import Column, Integer, String, Text, DateTime
from backend.app.database.session import Base

class TaskModel(Base):
    """
    SQLAlchemy ORM Model for Tasks table.
    Fields: id, title, description, owner, due_date, priority, status, email_id, created_at.
    """
    __tablename__ = "tasks"

    id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    account_id = Column(String(255), nullable=True, index=True)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    owner = Column(String(120), nullable=True)
    due_date = Column(DateTime(timezone=True), nullable=True)
    priority = Column(String(20), default="medium")  # high, medium, low
    status = Column(String(50), default="pending")    # pending, in_progress, completed
    email_id = Column(String(100), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "owner": self.owner,
            "due_date": self.due_date.isoformat() if self.due_date else None,
            "priority": self.priority,
            "status": self.status,
            "email_id": self.email_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

