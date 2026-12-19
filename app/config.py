import os
import secrets

from dotenv import load_dotenv

load_dotenv()  # reads the .env file into environment variables



def normalize_database_url(url: str) -> str:
    """Make a database URL work with the psycopg 3 driver we install.

    Neon (and most hosts) give you a URL that starts with postgresql:// or postgres://. SQLAlchemy
    would then look for the old psycopg2 driver, which we do not install. So we add "+psycopg".
    URLs that already name a driver, or that are not Postgres, are left alone.
    """
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


ESP_TOKEN = os.getenv("ESP_TOKEN")
DATABASE_URL = normalize_database_url(
    os.getenv("DATABASE_URL", "postgresql+psycopg://tracker:tracker_local_only@localhost:5432/tracker")
)
# Optional. Alembic uses this one if it is set. On Neon, put the DIRECT connection string here
# (no "-pooler" in the host name), because migrations need one continuous session.
MIGRATION_DATABASE_URL = normalize_database_url(os.getenv("MIGRATION_DATABASE_URL") or "") or None

# Used to sign sign-in cookies and to hash IP addresses. Set it in .env. If it is missing we make a
# random one for this run only, so everyone is signed out when the app restarts.
SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_hex(32)
BASE_URL = os.getenv("BASE_URL", "http://localhost:8000")

# Sign-in emails. BREVO_API_KEY (Brevo web API) wins, then SMTP_HOST. With neither the link is printed in the app's console instead.
BREVO_API_KEY = os.getenv("BREVO_API_KEY")
SMTP_HOST = os.getenv("SMTP_HOST")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD")
MAIL_FROM = os.getenv("MAIL_FROM", "no-reply@localhost")

# The status-page poller. It stays off unless you turn it on, so tests and demos never call out.
POLLER_ENABLED = os.getenv("POLLER_ENABLED", "false").lower() == "true"
POLL_MINUTES = int(os.getenv("POLL_MINUTES", "5"))

# Web push alerts (free, no third party account). Make the pair with: python -m app.push_keys
# Leave both empty to switch alerts off. VAPID_SUBJECT is how push services can reach the site's owner.
VAPID_PUBLIC_KEY = os.getenv("VAPID_PUBLIC_KEY") or None
VAPID_PRIVATE_KEY = os.getenv("VAPID_PRIVATE_KEY") or None
VAPID_SUBJECT = os.getenv("VAPID_SUBJECT", "mailto:admin@example.com")
