"""Sending the sign-in email."""

import logging
import smtplib
from email.message import EmailMessage

from app import config

log = logging.getLogger("tracker.mail")


def send_sign_in_link(to_address: str, link: str) -> None:
    """Email a sign-in link. Without SMTP settings, print it to the console for local testing."""
    if not config.SMTP_HOST:
        log.warning("SMTP is not set up, so no email was sent. Sign-in link for %s: %s", to_address, link)
        return

    message = EmailMessage()
    message["Subject"] = "Your sign-in link"
    message["From"] = config.MAIL_FROM
    message["To"] = to_address
    message.set_content(
        f"Open this link to sign in. It works once and expires in 15 minutes.\n\n{link}\n\n"
        "If you did not ask for it, ignore this email."
    )
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=10) as server:
        server.starttls()
        if config.SMTP_USER:
            server.login(config.SMTP_USER, config.SMTP_PASSWORD or "")
        server.send_message(message)
