import base64
from typing import Annotated, Optional, Dict, Any, List, Literal
from pydantic import BaseModel, Field, field_validator, StrictBool

MessageId = Annotated[str, Field(min_length=1, max_length=120, pattern=r"^[a-zA-Z0-9_-]+$")]
Header = Annotated[str, Field(max_length=255, pattern=r"^[^\x00-\x1f\x7f]*$")]
Folder = Literal["inbox", "sent", "drafts", "spam"]


class ProcessEmailRequest(BaseModel):
    external_ai_consent: StrictBool = False
    email_id: Optional[MessageId] = None
    email_data: Optional[Dict[str, Any]] = None
    auto_send: Literal[False] = False

    @field_validator("email_data")
    @classmethod
    def validate_input(cls, data):
        if data is not None:
            for key, maximum in (("subject", 998), ("body", 100000), ("sender", 998), ("id", 120)):
                if key in data and (not isinstance(data[key], str) or len(data[key]) > maximum):
                    raise ValueError("Invalid message fields.")
        return data

class ComposeDraftRequest(BaseModel):
    external_ai_consent: StrictBool = False
    subject: Header = Field(..., description="Email subject")
    recipient: Optional[Header] = Field(None, max_length=255)
    notes: Optional[str] = Field(None, max_length=10000)
    length: Literal["short", "medium", "detailed"] = Field("medium", description="Desired email length: 'short', 'medium', or 'detailed'")

MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024


class Attachment(BaseModel):
    name: str = Field(min_length=1, max_length=255, pattern=r"^[^/\\\x00-\x1f\x7f]+$")
    content: str = Field(max_length=4 * ((MAX_ATTACHMENT_BYTES + 2) // 3))

    def decoded(self) -> bytes:
        return base64.b64decode(self.content, validate=True)


class SendEmailRequest(BaseModel):
    resend_of: Optional[str] = Field(None, pattern=r'^[a-f0-9]{64}$')
    request_id: Optional[str] = Field(None, min_length=1, max_length=100)
    to: Header = Field(..., description="Recipient email address")
    subject: Header = Field(..., description="Email subject")
    body: str = Field(..., max_length=500000, description="Email body")
    cc: Optional[Header] = Field(None, max_length=255)
    bcc: Optional[Header] = Field(None, max_length=255)
    attachments: Optional[List[Attachment]] = Field(None, max_length=10)
    in_reply_to: Optional[Header] = Field(None, max_length=120)
    thread_id: Optional[Header] = Field(None, max_length=100)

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
    email_ids: Optional[List[MessageId]] = Field(None, max_length=100)
    email_id: Optional[MessageId] = None

class RestoreEmailsRequest(BaseModel):
    email_ids: Optional[List[MessageId]] = Field(None, max_length=100)
    email_id: Optional[MessageId] = None
    target_folder: Literal['original'] = 'original'

class DeleteEmailsRequest(BaseModel):
    email_ids: Optional[List[MessageId]] = Field(None, max_length=100)
    email_id: Optional[MessageId] = None
