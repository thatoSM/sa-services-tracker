"""Check that every key and setting in your .env works, in one command.

    python -m app.verify

It prints one line per check: OK, WARN (works but you should look), SKIP (not set up, and that is
allowed) or FAIL (broken). The exit code is 1 if anything FAILED, so it also works in a script.
It never prints a secret. Two checks use real services: ESP costs 1 of your 50 daily credits,
and Brevo is asked who you are (it sends no email).
"""

import os
import smtplib
import sys
from dataclasses import dataclass

import httpx
from sqlalchemy import create_engine, text

from app import config

OK, WARN, SKIP, FAIL = "OK", "WARN", "SKIP", "FAIL"
BREVO_API = "https://api.brevo.com/v3"


@dataclass
class Result:
    name: str
    status: str
    message: str


def check_secret_key() -> Result:
    value = os.getenv("SECRET_KEY") or ""
    if not value:
        return Result(
            "SECRET_KEY",
            FAIL,
            'not set. Make one: python -c "import secrets; print(secrets.token_hex(32))"',
        )
    if len(value) < 32:
        return Result("SECRET_KEY", FAIL, f"only {len(value)} characters. Use at least 32.")
    return Result("SECRET_KEY", OK, "set and long enough")


def check_base_url() -> Result:
    url = config.BASE_URL
    if not url.startswith(("http://", "https://")):
        return Result("BASE_URL", FAIL, "must start with http:// or https://")
    if "localhost" in url or "127.0.0.1" in url:
        return Result(
            "BASE_URL",
            WARN,
            "points at your own computer. Sign-in links in emails will only work here.",
        )
    if url.startswith("http://"):
        return Result(
            "BASE_URL", WARN, "plain http. Fine for a test, but use https before real users."
        )
    return Result("BASE_URL", OK, url)


def check_database(url: str | None = None) -> Result:
    """Connect, check PostGIS, and check the tables are at the newest migration."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    url = url or config.MIGRATION_DATABASE_URL or config.DATABASE_URL
    try:
        engine = create_engine(url, pool_pre_ping=True)
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            try:
                version = connection.execute(text("SELECT PostGIS_Version()")).scalar()
            except Exception:
                return Result(
                    "DATABASE_URL",
                    FAIL,
                    "connects, but PostGIS is not enabled. Run: CREATE EXTENSION postgis;",
                )
            try:
                current = connection.execute(
                    text("SELECT version_num FROM alembic_version")
                ).scalar()
            except Exception:
                return Result(
                    "DATABASE_URL",
                    FAIL,
                    "connects, PostGIS works, but there are no tables. Run: alembic upgrade head",
                )
    except Exception as error:
        return Result(
            "DATABASE_URL",
            FAIL,
            f"cannot connect ({type(error).__name__}). Check the address and password.",
        )
    head = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
    if current != head:
        return Result(
            "DATABASE_URL",
            FAIL,
            f"tables are at {current}, newest is {head}. Run: alembic upgrade head",
        )
    return Result("DATABASE_URL", OK, f"connected, PostGIS {version}, tables up to date ({head})")


def check_esp(http: httpx.Client | None = None) -> Result:
    if not config.ESP_TOKEN:
        return Result("ESP_TOKEN", SKIP, "not set (the site works without it)")
    from app.sources.esp import EspClient

    try:
        status, quota = EspClient(token=config.ESP_TOKEN, http=http).get_status()
    except httpx.HTTPStatusError as error:
        code = error.response.status_code
        hint = (
            "the token is wrong"
            if code in (401, 403)
            else "tell me this number, a path may be wrong"
            if code == 404
            else "try again later"
        )
        return Result("ESP_TOKEN", FAIL, f"ESP answered {code}: {hint}")
    except httpx.HTTPError as error:
        return Result("ESP_TOKEN", FAIL, f"cannot reach ESP ({type(error).__name__})")
    stage = status.get("eskom", {}).get("stage", "?")
    return Result("ESP_TOKEN", OK, f"works. Eskom stage {stage}, {quota['remaining']} credits left")


def check_email(http: httpx.Client | None = None) -> Result:
    if config.BREVO_API_KEY:
        client = http or httpx.Client(timeout=10)
        headers = {"api-key": config.BREVO_API_KEY}
        try:
            account = client.get(f"{BREVO_API}/account", headers=headers)
            if account.status_code != 200:
                return Result(
                    "BREVO_API_KEY",
                    FAIL,
                    f"Brevo answered {account.status_code}. The key is wrong or switched off.",
                )
            senders = client.get(f"{BREVO_API}/senders", headers=headers)
            senders.raise_for_status()
        except httpx.HTTPError as error:
            return Result("BREVO_API_KEY", FAIL, f"cannot reach Brevo ({type(error).__name__})")
        wanted = config.MAIL_FROM.lower()
        match = [
            s for s in senders.json().get("senders", []) if s.get("email", "").lower() == wanted
        ]
        if not match:
            return Result(
                "BREVO_API_KEY",
                FAIL,
                f"key works, but MAIL_FROM ({config.MAIL_FROM}) is not a sender in your Brevo account",
            )
        if not match[0].get("active"):
            return Result(
                "BREVO_API_KEY",
                FAIL,
                "key works, but that sender is not verified yet. Click the link Brevo emailed you.",
            )
        return Result("BREVO_API_KEY", OK, f"key works and {config.MAIL_FROM} is a verified sender")
    if config.SMTP_HOST:
        try:
            with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=10) as server:
                server.starttls()
                if config.SMTP_USER:
                    server.login(config.SMTP_USER, config.SMTP_PASSWORD or "")
        except (OSError, smtplib.SMTPException) as error:
            return Result("SMTP_HOST", FAIL, f"cannot log in ({type(error).__name__})")
        return Result("SMTP_HOST", OK, "connected and logged in")
    return Result(
        "BREVO_API_KEY",
        WARN,
        "no email provider set. Sign-in links print in the console, so nobody else can sign in.",
    )


def check_push() -> Result:
    """The two VAPID keys must both be set and the private one must make the public one."""
    public, private = config.VAPID_PUBLIC_KEY, config.VAPID_PRIVATE_KEY
    if not public and not private:
        return Result("VAPID_*", SKIP, "not set (push alerts stay off). Make keys: python -m app.push_keys")
    if not (public and private):
        return Result("VAPID_*", FAIL, "set both VAPID_PUBLIC_KEY and VAPID_PRIVATE_KEY, or neither")
    try:
        from py_vapid import Vapid

        from app.push import _RAW_POINT, _b64

        derived = _b64(Vapid.from_string(private_key=private).public_key.public_bytes(*_RAW_POINT))
    except Exception:
        return Result("VAPID_*", FAIL, "VAPID_PRIVATE_KEY is not a valid key. Make a new pair: python -m app.push_keys")
    if derived != public:
        return Result("VAPID_*", FAIL, "the two keys are not a pair. Copy both lines from one run of python -m app.push_keys")
    if not config.VAPID_SUBJECT.startswith(("mailto:", "https://")) or "example.com" in config.VAPID_SUBJECT:
        return Result("VAPID_SUBJECT", WARN, "set it to mailto:your-real-email so push services can contact you")
    return Result("VAPID_*", OK, "keys match, push alerts are on")


def run_all() -> list[Result]:
    return [
        check_secret_key(),
        check_base_url(),
        check_database(),
        check_esp(),
        check_email(),
        check_push(),
    ]


def main() -> int:
    results = run_all()
    for r in results:
        print(f"{r.status:<5} {r.name:<15} {r.message}")
    failed = [r for r in results if r.status == FAIL]
    print()
    print(f"{len(failed)} failed." if failed else "Nothing failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
