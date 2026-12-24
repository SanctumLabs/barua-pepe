"""
SMTP Proxy service. This wraps functionality around an SMTP library
"""

from typing import List, Dict
import base64
import binascii
import smtplib
import ssl
from email.message import EmailMessage
from email.headerregistry import Address
from email.utils import formatdate, make_msgid

from app.config import config
from app.logger import log
from app.utils import singleton
from app.domain.entities import EmailRequest
from .email_service import EmailDeliveryResult, EmailService, is_html
from .exceptions import (
    DeliveryOutcomeUnknownException,
    DeliveryRejectedException,
    ServiceIntegrationException,
)


def _address(participant: Dict[str, str]) -> Address:
    """Formats an email participant, keeping its display name when one is given."""
    return Address(
        display_name=participant.get("name") or "", addr_spec=participant.get("email")
    )


def _attachment_bytes(content: str) -> bytes:
    """
    Attachment content is base64 encoded (the same contract the SendGrid and Mailchimp adapters
    use). Content that is not valid base64 is sent as UTF-8 text.
    """
    try:
        return base64.b64decode(content, validate=True)
    except (binascii.Error, ValueError):
        return content.encode("utf-8")


@singleton
class SmtpServer(EmailService):
    """
    SMTP Server. The connection is opened lazily on the first send, in the process that sends
    (the Celery worker), and is re-established with EHLO, STARTTLS and login whenever it drops.
    """

    def __init__(
        self, host: str | None = config.mail_server, port: int | None = config.mail_port
    ):
        self.host = host
        self.port = port
        self.context = ssl.create_default_context()
        self.server: smtplib.SMTP | None = None

    def __connect(self):
        """
        Opens a new SMTP session and authenticates it. Credentials are only sent over an
        encrypted connection (STARTTLS or SSL).
        """
        log.info(f"Connecting to SMTP {self.host}")
        if config.mail_use_ssl:
            server = smtplib.SMTP_SSL(
                host=self.host,
                port=self.port,
                context=self.context,
                timeout=config.mail_timeout,
            )
        else:
            server = smtplib.SMTP(
                host=self.host, port=self.port, timeout=config.mail_timeout
            )
        try:
            server.ehlo()
            if config.mail_use_tls:
                server.starttls(context=self.context)
                server.ehlo()
            if config.mail_use_tls or config.mail_use_ssl:
                server.login(user=config.mail_username, password=config.mail_password)
        except Exception:
            server.close()
            raise
        self.server = server

    def logout(self):
        """
        Logs out of SMTP server
        """
        if self.server is None:
            return
        log.info(f"Logging out of SMTP {self.host}")
        try:
            self.server.quit()
        except Exception as err:  # pylint: disable=broad-exception-caught
            log.error(f"Failed to quit smtp server {err}")
            self.server.close()
        finally:
            self.server = None

    # pylint: disable=too-many-arguments,too-many-positional-arguments,too-many-locals
    def sendmail(
        self,
        sender: Dict[str, str],
        recipients: List[Dict[str, str]],
        subject: str,
        message: str,
        ccs: List[Dict[str, str]] | None = None,
        bcc: List[Dict[str, str]] | None = None,
        attachments: List[Dict[str, str]] | None = None,
    ):
        """
        Sends an email. A message containing an <html> tag is sent as HTML, otherwise as plain
        text. Bcc recipients are only added to the SMTP envelope, never to the headers.
        """
        body = EmailMessage()
        body["From"] = _address(sender)
        body["To"] = [_address(recipient) for recipient in recipients]
        if ccs:
            body["Cc"] = [_address(recipient) for recipient in ccs]
        body["Subject"] = subject
        body["Date"] = formatdate(localtime=False)
        body["Message-ID"] = make_msgid(domain=sender.get("email").rsplit("@", 1)[-1])

        body.set_content(message, subtype="html" if is_html(message) else "plain")

        for attachment in attachments or []:
            maintype, _, subtype = (
                attachment.get("type") or "application/octet-stream"
            ).partition("/")
            body.add_attachment(
                _attachment_bytes(attachment.get("content")),
                maintype=maintype,
                subtype=subtype or "octet-stream",
                filename=attachment.get("filename"),
            )

        envelope_recipients = [
            email.get("email") for email in recipients + (ccs or []) + (bcc or [])
        ]

        if not self.__check_connection():
            try:
                self.__connect()
            except Exception as err:  # pylint: disable=broad-exception-caught
                log.error(f"Failed to connect to SMTP server {err}")
                raise DeliveryRejectedException(
                    "Could not connect to the SMTP server before submission"
                ) from err

        try:
            # pylint: disable=duplicate-code
            refused = self.server.sendmail(
                from_addr=sender.get("email"),
                to_addrs=envelope_recipients,
                msg=body.as_string(),
            )
        except Exception as err:  # pylint: disable=broad-exception-caught
            log.error(f"Failed to send email {err}")
            raise ServiceIntegrationException(
                f"Sending email from {sender} to {recipients} failed"
            ) from err

        if refused:
            log.warning(
                "SMTP server refused some recipients",
                refused_count=len(refused),
                recipient_count=len(envelope_recipients),
            )
            return {
                "success": False,
                "message": (
                    f"Message accepted for {len(envelope_recipients) - len(refused)} of "
                    f"{len(envelope_recipients)} recipients; refused: {sorted(refused)}"
                ),
            }
        return {
            "success": True,
            "message": f"Message from {sender} successfully sent to {recipients}",
        }

    def send_email(self, request: EmailRequest) -> EmailDeliveryResult:
        """Submit the canonical email request using the SMTP server."""
        sender = request.sender.dict()
        recipients = [recipient.dict() for recipient in request.recipients]
        ccs = [recipient.dict() for recipient in request.ccs or []]
        bccs = [recipient.dict() for recipient in request.bccs or []]
        attachments = [attachment.dict() for attachment in request.attachments or []]

        try:
            response = self.sendmail(
                sender=sender,
                recipients=recipients,
                ccs=ccs,
                bcc=bccs,
                subject=request.subject,
                message=request.message,
                attachments=attachments,
            )
            return response
        except DeliveryRejectedException:
            raise
        except Exception as err:
            definitive_rejections = (
                smtplib.SMTPRecipientsRefused,
                smtplib.SMTPHeloError,
                smtplib.SMTPAuthenticationError,
                smtplib.SMTPConnectError,
                smtplib.SMTPSenderRefused,
                smtplib.SMTPDataError,
            )
            if isinstance(err.__cause__, definitive_rejections):
                raise DeliveryRejectedException(
                    "SMTP explicitly rejected the email request"
                ) from err
            raise DeliveryOutcomeUnknownException(
                "SMTP failed without confirming whether the email request was accepted"
            ) from err

    def __check_connection(self) -> bool:
        """
        Checks connection of SMTP server
        """
        if self.server is None:
            return False
        try:
            status = self.server.noop()[0]
        except Exception as err:  # pylint: disable=broad-exception-caught
            log.error(f"SMTP Server is disconnected {err}")
            status = -1
        return status == 250
