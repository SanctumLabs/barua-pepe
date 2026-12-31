"""
Email Request
"""
from datetime import datetime, timezone
from typing import Any, List, Mapping

# pylint: disable=no-name-in-module
from pydantic import BaseModel, validator
from .email_sender import EmailSender
from .email_attachment import EmailAttachment
from .email_recipient import EmailRecipient


# pylint: disable=too-few-public-methods
class EmailRequest(BaseModel):
    """
    Provider-neutral email request. ``recipients``, ``ccs``, and ``bccs``
    represent the To, CC, and BCC recipient roles respectively.
    """

    sender: EmailSender
    recipients: List[EmailRecipient]
    ccs: List[EmailRecipient] | None = None
    bccs: List[EmailRecipient] | None = None
    subject: str
    message: str
    attachments: List[EmailAttachment] | None = None
    # Optional deadline: no delivery attempt starts after it, and the request is reported
    # as expired instead. When omitted, a default is applied at acceptance (see
    # app.application.email_dispatch).
    expires_at: datetime | None = None
    # Optional caller-declared category. "otp" selects the short default validity.
    category: str | None = None

    @validator("subject")
    # pylint: disable=no-self-argument
    def subject_must_be_valid(cls, sub):
        """Validates subject"""
        if len(sub) == 0:
            raise ValueError("subject must not be empty")
        return sub

    @validator("message")
    # pylint: disable=no-self-argument
    def message_must_be_valid(cls, mes):
        """Validates message"""
        if len(mes) == 0:
            raise ValueError("message must not be empty")
        return mes

    @validator("recipients")
    # pylint: disable=no-self-argument
    def to_recipients_must_not_be_empty(cls, recipients):
        """Requires at least one To recipient."""
        if not recipients:
            raise ValueError("recipients must not be empty")
        return recipients

    @validator("ccs", "bccs", "attachments")
    # pylint: disable=no-self-argument
    def optional_lists_must_not_be_empty(cls, items):
        """Rejects explicitly supplied empty optional lists."""
        if items is not None and not items:
            raise ValueError("must not be empty")
        return items

    @validator("expires_at")
    # pylint: disable=no-self-argument
    def expires_at_must_have_timezone(cls, value):
        """Treats a deadline without a timezone as UTC."""
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value

    def is_expired(self, now: datetime | None = None) -> bool:
        """True when the request has a deadline that has passed."""
        if self.expires_at is None:
            return False
        return (now or datetime.now(timezone.utc)) >= self.expires_at

    @classmethod
    def from_task_payload(cls, payload: Mapping[str, Any]) -> "EmailRequest":
        """Validates a serialized Celery payload and normalizes legacy keys."""
        values = dict(payload)
        if "ccs" not in values and "cc" in values:
            values["ccs"] = values.pop("cc")
        if "bccs" not in values and "bcc" in values:
            values["bccs"] = values.pop("bcc")
        return cls.parse_obj(values)

    def to_task_payload(self) -> dict[str, Any]:
        """
        Serializes using the field names used by existing Celery messages. The optional
        expiry fields are only included when set, and the deadline as an ISO 8601 string.
        """
        payload = self.dict(exclude={"expires_at", "category"})
        if self.expires_at is not None:
            payload["expires_at"] = self.expires_at.isoformat()
        if self.category is not None:
            payload["category"] = self.category
        return payload
