import httpx
import pytest
from alembic.config import Config

from alembic import command
from app import config, verify


@pytest.fixture(autouse=True)
def clear(monkeypatch):
    for name in ("ESP_TOKEN", "BREVO_API_KEY", "SMTP_HOST"):
        monkeypatch.setattr(config, name, None)
    monkeypatch.setattr(config, "MAIL_FROM", "me@example.com")


def client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_secret_key_rules(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    assert verify.check_secret_key().status == verify.FAIL
    monkeypatch.setenv("SECRET_KEY", "short")
    assert verify.check_secret_key().status == verify.FAIL
    monkeypatch.setenv("SECRET_KEY", "x" * 40)
    assert verify.check_secret_key().status == verify.OK


def test_base_url_rules(monkeypatch):
    for url, status in [
        ("localhost:8000", verify.FAIL),
        ("http://localhost:8000", verify.WARN),
        ("http://1.2.3.4", verify.WARN),
        ("https://tracker.example.com", verify.OK),
    ]:
        monkeypatch.setattr(config, "BASE_URL", url)
        assert verify.check_base_url().status == status, url


def test_database_ok_after_migrations(clean_db, monkeypatch):
    monkeypatch.setattr("app.db.engine", clean_db)
    command.upgrade(Config("alembic.ini"), "head")
    url = clean_db.url.render_as_string(hide_password=False)
    result = verify.check_database(url)
    assert result.status == verify.OK and "PostGIS" in result.message


def test_database_without_tables_says_how_to_fix(clean_db):
    url = clean_db.url.render_as_string(hide_password=False)
    result = verify.check_database(url)
    assert result.status == verify.FAIL and "alembic upgrade head" in result.message


def test_database_old_migration_is_a_failure(clean_db, monkeypatch):
    monkeypatch.setattr("app.db.engine", clean_db)
    command.upgrade(Config("alembic.ini"), "0001")
    result = verify.check_database(clean_db.url.render_as_string(hide_password=False))
    assert result.status == verify.FAIL and "0001" in result.message


def test_database_wrong_password_does_not_print_it():
    result = verify.check_database("postgresql+psycopg://u:hunter2@127.0.0.1:1/db")
    assert result.status == verify.FAIL and "hunter2" not in result.message


def test_esp_skip_ok_and_failures(monkeypatch):
    assert verify.check_esp().status == verify.SKIP
    monkeypatch.setattr(config, "ESP_TOKEN", "tok")
    good = client(
        lambda r: httpx.Response(
            200, json={"status": {"eskom": {"stage": "2"}}}, headers={"x-ratelimit-remaining": "49"}
        )
    )
    result = verify.check_esp(good)
    assert result.status == verify.OK and "49" in result.message and "tok" not in result.message
    assert verify.check_esp(client(lambda r: httpx.Response(401))).status == verify.FAIL
    assert "404" in verify.check_esp(client(lambda r: httpx.Response(404))).message


def brevo_handler(senders, account=200):
    def handler(request):
        assert request.headers["api-key"] == "key"
        if request.url.path.endswith("/account"):
            return httpx.Response(account, json={})
        return httpx.Response(200, json={"senders": senders})

    return handler


def test_brevo_ok_when_sender_is_verified(monkeypatch):
    monkeypatch.setattr(config, "BREVO_API_KEY", "key")
    http = client(brevo_handler([{"email": "ME@example.com", "active": True}]))
    assert verify.check_email(http).status == verify.OK


def test_brevo_unverified_or_missing_sender_and_bad_key(monkeypatch):
    monkeypatch.setattr(config, "BREVO_API_KEY", "key")
    assert (
        verify.check_email(
            client(brevo_handler([{"email": "me@example.com", "active": False}]))
        ).status
        == verify.FAIL
    )
    assert verify.check_email(client(brevo_handler([]))).status == verify.FAIL
    assert verify.check_email(client(brevo_handler([], account=401))).status == verify.FAIL


def test_no_email_provider_is_a_warning():
    assert verify.check_email().status == verify.WARN


def test_main_exit_code(monkeypatch, capsys):
    monkeypatch.setattr(verify, "run_all", lambda: [verify.Result("a", verify.OK, "fine")])
    assert verify.main() == 0
    monkeypatch.setattr(verify, "run_all", lambda: [verify.Result("a", verify.FAIL, "broken")])
    assert verify.main() == 1
    assert "FAIL" in capsys.readouterr().out


def test_env_example_lists_every_variable_the_code_reads():
    """If you add a setting to the code, add it (with a comment) to .env.example too."""
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    read = set()
    for path in [*root.glob("app/**/*.py"), *root.glob("scripts/*.py"), root / "tests/conftest.py"]:
        read |= set(re.findall(r'(?:getenv|environ\.get)\(\s*"([A-Z_]+)"', path.read_text()))
    read -= {"GITHUB_ACTIONS", "GITHUB_STEP_SUMMARY"}  # set by GitHub, not by you
    listed = set(re.findall(r"^([A-Z_]+)=", (root / ".env.example").read_text(), re.M))
    assert read | {"PORT"} <= listed, sorted((read | {"PORT"}) - listed)


def test_env_example_holds_no_real_looking_secret():
    from pathlib import Path

    text = (Path(__file__).resolve().parent.parent / ".env.example").read_text()
    for line in text.splitlines():
        key, _, value = line.partition("=")
        if key in {"SECRET_KEY", "BREVO_API_KEY", "ESP_TOKEN", "SMTP_PASSWORD", "VAPID_PRIVATE_KEY", "VAPID_PUBLIC_KEY"}:
            assert value == "", key


def test_vapid_check_skip_pair_and_mismatch(monkeypatch):
    from app import push
    from app.verify import check_push

    monkeypatch.setattr(config, "VAPID_PUBLIC_KEY", None)
    monkeypatch.setattr(config, "VAPID_PRIVATE_KEY", None)
    assert check_push().status == "SKIP"

    public, private = push.generate_keys()
    monkeypatch.setattr(config, "VAPID_PRIVATE_KEY", private)
    assert check_push().status == "FAIL"  # only one half set

    monkeypatch.setattr(config, "VAPID_PUBLIC_KEY", public)
    monkeypatch.setattr(config, "VAPID_SUBJECT", "mailto:me@gmail.com")
    result = check_push()
    assert result.status == "OK" and private not in result.message

    monkeypatch.setattr(config, "VAPID_SUBJECT", "mailto:you@example.com")
    assert check_push().status == "WARN"

    monkeypatch.setattr(config, "VAPID_PUBLIC_KEY", push.generate_keys()[0])
    assert check_push().status == "FAIL"  # not a pair

    monkeypatch.setattr(config, "VAPID_PRIVATE_KEY", "garbage")
    assert check_push().status == "FAIL"
