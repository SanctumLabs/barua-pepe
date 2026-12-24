import base64
import smtplib
from email import message_from_string, policy
from unittest.mock import Mock, patch

import pytest

from app.domain.entities import EmailRequest
from app.services.mail.exceptions import DeliveryRejectedException
from app.services.mail.smtp_proxy import SmtpServer


def send(request, sendmail_result=None):
    """Sends through the SMTP adapter with a fake server and returns (result, parsed message)."""
    provider = SmtpServer()
    original_server = provider.server
    provider.server = Mock()
    provider.server.noop.return_value = (250, b"OK")
    provider.server.sendmail.return_value = sendmail_result or {}
    try:
        result = provider.send_email(request)
        msg = provider.server.sendmail.call_args.kwargs["msg"]
    finally:
        provider.server = original_server
    return result, message_from_string(msg, policy=policy.default)


def make_request(**overrides):
    values = {
        "sender": {"email": "sender@example.com", "name": "Sender Name"},
        "recipients": [{"email": "to@example.com", "name": "To Name"}],
        "subject": "A subject",
        "message": "A message",
    }
    values.update(overrides)
    return EmailRequest(**values)


def test_plain_message_has_display_names_date_and_message_id():
    _, message = send(make_request())

    assert message["From"] == "Sender Name <sender@example.com>"
    assert message["To"] == "To Name <to@example.com>"
    assert message["Date"]
    assert message["Message-ID"].endswith("@example.com>")
    assert message.get_content_type() == "text/plain"
    assert message.get_content().strip() == "A message"


def test_html_message_is_sent_as_html():
    _, message = send(make_request(message="<HTML><body>hello</body></HTML>"))

    assert message.get_content_type() == "text/html"


def test_every_attachment_arrives_decoded_with_its_type_and_filename():
    pdf = b"%PDF-1.4 fake pdf bytes"
    png = b"\x89PNG\r\n\x1a\nfake png"
    request = make_request(
        attachments=[
            {
                "content": base64.b64encode(pdf).decode(),
                "filename": "report final.pdf",
                "type": "application/pdf",
            },
            {
                "content": base64.b64encode(png).decode(),
                "filename": "image.png",
                "type": "image/png",
            },
        ]
    )

    _, message = send(request)

    attachments = list(message.iter_attachments())
    assert [a.get_filename() for a in attachments] == ["report final.pdf", "image.png"]
    assert [a.get_content_type() for a in attachments] == [
        "application/pdf",
        "image/png",
    ]
    assert [a.get_content() for a in attachments] == [pdf, png]


def test_partially_refused_recipients_are_not_reported_as_success():
    result, _ = send(
        make_request(recipients=["to@example.com", "bad@example.com"]),
        sendmail_result={"bad@example.com": (550, b"No such user")},
    )

    assert result["success"] is False
    assert "bad@example.com" in result["message"]


@patch("app.services.mail.smtp_proxy.config")
@patch("app.services.mail.smtp_proxy.smtplib.SMTP")
def test_new_connection_uses_starttls_and_logs_in(smtp_factory, config_patch):
    config_patch.mail_use_ssl = False
    config_patch.mail_use_tls = True
    config_patch.mail_username = "user"
    config_patch.mail_password = "secret"
    config_patch.mail_timeout = 5
    server = smtp_factory.return_value
    server.sendmail.return_value = {}
    provider = SmtpServer()
    provider.server = None

    try:
        provider.send_email(make_request())
        server.starttls.assert_called_once()
        server.login.assert_called_once_with(user="user", password="secret")
        assert smtp_factory.call_args.kwargs["timeout"] == 5
        server.sendmail.assert_called_once()
    finally:
        provider.server = None


@patch("app.services.mail.smtp_proxy.config")
@patch("app.services.mail.smtp_proxy.smtplib.SMTP")
def test_failed_login_is_a_rejection_before_submission(smtp_factory, config_patch):
    config_patch.mail_use_ssl = False
    config_patch.mail_use_tls = True
    server = smtp_factory.return_value
    server.login.side_effect = smtplib.SMTPAuthenticationError(535, b"bad credentials")
    provider = SmtpServer()
    provider.server = None

    try:
        with pytest.raises(DeliveryRejectedException):
            provider.send_email(make_request())
        server.sendmail.assert_not_called()
        assert provider.server is None
    finally:
        provider.server = None
