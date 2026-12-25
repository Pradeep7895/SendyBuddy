from datetime import datetime
from typing import Annotated, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

Status = Literal["pending", "in_progress", "completed"]
Priority = Literal["low", "medium", "high"]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]


class TaskFields(BaseModel):
    description: str | None = Field(None, max_length=10000)
    owner: str | None = Field(None, max_length=120)
    due_date: str | None = Field(None, max_length=40, pattern=r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}.*)?$")

    @field_validator("due_date")
    @classmethod
    def valid_deadline(cls, value):
        if value is not None:
            datetime.fromisoformat(value.replace("Z", "+00:00"))
        return value


class TaskCreate(TaskFields):
    title: Title
    priority: Priority = "medium"
    status: Status = "pending"
    email_id: str | None = Field(None, min_length=1, max_length=100)


class TaskUpdate(TaskFields):
    title: Title | None = None
    priority: Priority | None = None
    status: Status | None = None

    @field_validator("title", "priority", "status")
    @classmethod
    def not_null(cls, value):
        if value is None:
            raise ValueError("Omit unchanged fields.")
        return value


class TaskResponse(BaseModel):
    id: int
    title: str
    description: Optional[str] = None
    owner: Optional[str] = None
    due_date: Optional[str] = None
    priority: str
    status: str
    email_id: Optional[str] = None
    created_at: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

