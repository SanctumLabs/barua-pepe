from datetime import datetime, timedelta, timezone

from app.application.email_dispatch import dispatch_email, with_default_expiry
from app.domain.entities import EmailRequest

ACCEPTED_AT = datetime(2026, 12, 31, 8, 0, tzinfo=timezone.utc)


def make_request(**overrides):
    values = {
        "sender": {"email": "sender@example.com"},
        "recipients": ["recipient@example.com"],
        "subject": "A subject",
        "message": "A message",
    }
    values.update(overrides)
    return EmailRequest(**values)


def test_dispatch_email_uses_adapter_interface_with_an_expiry():
    request = make_request()
    dispatched = []

    class InMemoryEmailDispatcher:
        def dispatch(self, email_request, request_id=None):
            dispatched.append((email_request, request_id))

    dispatch_email(request, InMemoryEmailDispatcher(), request_id="trace-123")

    [(sent, request_id)] = dispatched
    assert request_id == "trace-123"
    assert sent.expires_at is not None
    assert sent.dict(exclude={"expires_at"}) == request.dict(exclude={"expires_at"})


def test_default_expiry_is_24_hours():
    request = with_default_expiry(make_request(), accepted_at=ACCEPTED_AT)

    assert request.expires_at == ACCEPTED_AT + timedelta(hours=24)


def test_default_expiry_for_a_declared_otp_is_5_minutes():
    request = with_default_expiry(make_request(category="otp"), accepted_at=ACCEPTED_AT)

    assert request.expires_at == ACCEPTED_AT + timedelta(minutes=5)


def test_caller_expiry_is_kept():
    expires_at = ACCEPTED_AT + timedelta(minutes=1)

    request = with_default_expiry(
        make_request(category="otp", expires_at=expires_at), accepted_at=ACCEPTED_AT
    )

    assert request.expires_at == expires_at
