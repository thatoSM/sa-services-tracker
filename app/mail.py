"""Sending the sign-in email.

Three ways, picked from your .env in this order:
1. BREVO_API_KEY set: send through Brevo's web API (free plan, no domain needed).
2. SMTP_HOST set: send through any SMTP server.
3. Neither: print the link in the console, for local testing only.

If sending fails the person still sees the normal "check your email" page, so the page does not
reveal anything. The failure is logged without the link or the key.
"""

import logging
import smtplib
from email.message import EmailMessage
from html import escape

import httpx

from app import config

log = logging.getLogger("tracker.mail")

BREVO_URL = "https://api.brevo.com/v3/smtp/email"
SUBJECT = "Your sign-in link"


def _text(link: str) -> str:
    return (
        f"Open this link to sign in. It works once and expires in 15 minutes.\n\n{link}\n\n"
        "If you did not ask for it, ignore this email."
    )


def _html(link: str) -> str:
    safe = escape(link, quote=True)
    return (
        "<p>Open this link to sign in. It works once and expires in 15 minutes.</p>"
        f'<p><a href="{safe}">Sign in</a></p>'
        "<p>If you did not ask for it, ignore this email.</p>"
    )


def _send_brevo(to_address: str, link: str, http: httpx.Client | None = None) -> None:
    body = {
        "sender": {"email": config.MAIL_FROM, "name": "SA Services Tracker"},
        "to": [{"email": to_address}],
        "subject": SUBJECT,
        "htmlContent": _html(link),
        "textContent": _text(link),
    }
    client = http or httpx.Client(timeout=10)
    response = client.post(BREVO_URL, json=body, headers={"api-key": config.BREVO_API_KEY or ""})
    response.raise_for_status()  # Brevo answers 201 when it accepts the email


def _send_smtp(to_address: str, link: str) -> None:
    message = EmailMessage()
    message["Subject"] = SUBJECT
    message["From"] = config.MAIL_FROM
    message["To"] = to_address
    message.set_content(_text(link))
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=10) as server:
        server.starttls()
        if config.SMTP_USER:
            server.login(config.SMTP_USER, config.SMTP_PASSWORD or "")
        server.send_message(message)


def send_sign_in_link(to_address: str, link: str, http: httpx.Client | None = None) -> bool:
    """Email a sign-in link. Returns True if a provider accepted it, False if it failed or was printed."""
    if config.BREVO_API_KEY:
        try:
            _send_brevo(to_address, link, http)
            return True
        except httpx.HTTPError as error:
            status = getattr(getattr(error, "response", None), "status_code", "no response")
            log.error(
                "Brevo did not send the sign-in email (%s). Check BREVO_API_KEY and MAIL_FROM.",
                status,
            )
            return False
    if config.SMTP_HOST:
        try:
            _send_smtp(to_address, link)
            return True
        except (OSError, smtplib.SMTPException) as error:
            log.error("SMTP did not send the sign-in email (%s).", type(error).__name__)
            return False
    log.warning(
        "No email provider is set up, so no email was sent. Sign-in link for %s: %s",
        to_address,
        link,
    )
    return False
