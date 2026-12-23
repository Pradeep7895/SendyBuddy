import base64
from typing import Optional, Dict, Any, List, Literal
from pydantic import BaseModel, Field, field_validator

class ProcessEmailRequest(BaseModel):
    email_id: Optional[str] = None
    email_data: Optional[Dict[str, Any]] = None
    auto_send: Literal[False] = False

class ComposeDraftRequest(BaseModel):
    subject: str = Field(..., description="Email subject")
    recipient: Optional[str] = None
    notes: Optional[str] = None
    length: Optional[str] = Field("medium", description="Desired email length: 'short', 'medium', or 'detailed'")

MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024


class Attachment(BaseModel):
    name: str = Field(min_length=1, max_length=255, pattern=r"^[^/\\\x00-\x1f\x7f]+$")
    content: str = Field(max_length=4 * ((MAX_ATTACHMENT_BYTES + 2) // 3))

    def decoded(self) -> bytes:
        return base64.b64decode(self.content, validate=True)


class SendEmailRequest(BaseModel):
    request_id: Optional[str] = Field(None, min_length=1, max_length=100)
    to: str = Field(..., description="Recipient email address")
    subject: str = Field(..., description="Email subject")
    body: str = Field(..., description="Email body")
    cc: Optional[str] = None
    bcc: Optional[str] = None
    attachments: Optional[List[Attachment]] = Field(None, max_length=10)
    in_reply_to: Optional[str] = None
    thread_id: Optional[str] = None

    @field_validator("attachments")
    @classmethod
    def validate_files(cls, files):
        encoded_size = sum(len(file.content) for file in files or [])
        if encoded_size > 4 * (MAX_ATTACHMENT_BYTES // 3 + 10):
            raise ValueError("Attachments exceed 10 MiB.")
        if sum(len(file.decoded()) for file in files or []) > MAX_ATTACHMENT_BYTES:
            raise ValueError("Attachments exceed 10 MiB.")
        return files


class TrashEmailsRequest(BaseModel):
    email_ids: Optional[List[str]] = None
    email_id: Optional[str] = None

class RestoreEmailsRequest(BaseModel):
    email_ids: Optional[List[str]] = None
    email_id: Optional[str] = None
    target_folder: Optional[str] = "inbox"

class DeleteEmailsRequest(BaseModel):
    email_ids: Optional[List[str]] = None
    email_id: Optional[str] = None
