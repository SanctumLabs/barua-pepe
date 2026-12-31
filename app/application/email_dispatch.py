"""Application operation for accepting email requests for asynchronous delivery."""

from datetime import datetime, timedelta, timezone
from typing import Protocol

from app.config import get_config
from app.domain.entities import EmailRequest

OTP_CATEGORY = "otp"


# pylint: disable=too-few-public-methods
class EmailDispatcher(Protocol):
    """Interface for adapters that enqueue email requests for delivery."""

    def dispatch(self, request: EmailRequest, request_id: str | None = None) -> None:
        """Accept an email request for asynchronous processing."""


def with_default_expiry(
    request: EmailRequest, accepted_at: datetime | None = None
) -> EmailRequest:
    """
    Returns the request with an expires_at. A deadline set by the caller is kept; otherwise
    the configured validity is applied from the time of acceptance: short for a declared
    OTP (category "otp"), long for everything else.
    """
    if request.expires_at is not None:
        return request
    config = get_config()
    seconds = (
        config.otp_expiry_seconds
        if request.category == OTP_CATEGORY
        else config.default_expiry_seconds
    )
    accepted_at = accepted_at or datetime.now(timezone.utc)
    return request.copy(update={"expires_at": accepted_at + timedelta(seconds=seconds)})


def dispatch_email(
    request: EmailRequest,
    dispatcher: EmailDispatcher,
    request_id: str | None = None,
) -> None:
    """Submit an email request, with its validity deadline, through the dispatch adapter."""
    dispatcher.dispatch(with_default_expiry(request), request_id)
