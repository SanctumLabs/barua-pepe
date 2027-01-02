from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.domain.entities import EmailRequest


def test_task_payload_maps_to_cc_and_bcc_roles_and_attachments():
    request = EmailRequest.from_task_payload(
        {
            "sender": {"email": "sender@example.com"},
            "recipients": ["to@example.com"],
            "cc": [{"email": "cc@example.com", "name": "Carbon Copy"}],
            "bcc": [{"email": "bcc@example.com"}],
            "subject": "A subject",
            "message": "A message",
            "attachments": [
                {
                    "filename": "report.pdf",
                    "content": "encoded contents",
                    "type": "application/pdf",
                }
            ],
        }
    )

    assert str(request.recipients[0].email) == "to@example.com"
    assert str(request.ccs[0].email) == "cc@example.com"
    assert str(request.bccs[0].email) == "bcc@example.com"
    assert request.ccs[0].name == "Carbon Copy"
    assert request.attachments[0].filename == "report.pdf"


@pytest.mark.parametrize(
    "invalid_payload",
    [
        {"recipients": []},
        {"ccs": []},
        {"bcc": []},
        {"attachments": []},
        {"subject": ""},
        {"message": ""},
        {"recipients": ["not-an-email"]},
        {"attachments": [{"filename": "report.pdf", "content": ""}]},
    ],
)
def test_task_payload_rejects_invalid_email_fields(invalid_payload):
    payload = {
        "sender": {"email": "sender@example.com"},
        "recipients": ["to@example.com"],
        "subject": "A subject",
        "message": "A message",
    }
    payload.update(invalid_payload)

    with pytest.raises(ValidationError):
        EmailRequest.from_task_payload(payload)


def test_task_payload_serialization_uses_legacy_message_field_names():
    request = EmailRequest.from_task_payload(
        {
            "sender": {"email": "sender@example.com"},
            "recipients": ["to@example.com"],
            "subject": "A subject",
            "message": "A message",
        }
    )

    assert request.to_task_payload() == {
        "sender": {"email": "sender@example.com", "name": None},
        "recipients": [{"email": "to@example.com", "name": None}],
        "ccs": None,
        "bccs": None,
        "subject": "A subject",
        "message": "A message",
        "attachments": None,
    }


def test_expiry_fields_round_trip_through_the_task_payload():
    request = EmailRequest.from_task_payload(
        {
            "sender": {"email": "sender@example.com"},
            "recipients": ["to@example.com"],
            "subject": "A subject",
            "message": "A message",
            "expires_at": "2026-12-31T08:05:00",
            "category": "otp",
        }
    )

    payload = request.to_task_payload()

    assert payload["expires_at"] == "2026-12-31T08:05:00+00:00"
    assert payload["category"] == "otp"
    assert EmailRequest.from_task_payload(payload) == request


def test_is_expired_compares_against_the_deadline():
    request = EmailRequest(
        sender={"email": "sender@example.com"},
        recipients=["to@example.com"],
        subject="A subject",
        message="A message",
        expires_at=datetime(2026, 12, 31, 8, 5, tzinfo=timezone.utc),
    )

    assert not request.is_expired(now=datetime(2026, 12, 31, 8, 4, tzinfo=timezone.utc))
    assert request.is_expired(now=datetime(2026, 12, 31, 8, 5, tzinfo=timezone.utc))
