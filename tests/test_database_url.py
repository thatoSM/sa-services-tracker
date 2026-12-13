import os
import subprocess
import sys

from sqlalchemy import create_engine, inspect

from app.config import normalize_database_url
from app.db import engine_options


def test_neon_style_urls_get_the_psycopg_driver():
    url = "postgresql://u:p@ep-cool-123.eu-central-1.aws.neon.tech/neondb?sslmode=require"
    assert normalize_database_url(url) == url.replace("postgresql://", "postgresql+psycopg://")
    assert normalize_database_url("postgres://u:p@h/db").startswith("postgresql+psycopg://u:p@h")


def test_other_urls_are_left_alone():
    for url in ("postgresql+psycopg://u:p@h/db", "sqlite:///x.db", ""):
        assert normalize_database_url(url) == url


def test_hosted_databases_get_pre_ping_and_recycle():
    options = engine_options("postgresql+psycopg://u:p@ep-a.neon.tech/db")
    assert options["pool_pre_ping"] is True and options["pool_recycle"] == 300
    assert "connect_args" not in options


def test_pooled_host_turns_off_prepared_statements():
    pooled = engine_options("postgresql+psycopg://u:p@ep-a-pooler.neon.tech/db?sslmode=require")
    assert pooled["connect_args"] == {"prepare_threshold": None}


def test_password_with_an_at_sign_does_not_confuse_the_host_check():
    options = engine_options("postgresql+psycopg://u:p%40ss@ep-a-pooler.neon.tech/db")
    assert "connect_args" in options


def test_alembic_runs_from_a_plain_postgresql_url(clean_db):
    """Run the real command the way DEPLOY.md tells you to: with DATABASE_URL in the environment."""
    plain = clean_db.url.render_as_string(hide_password=False).replace("+psycopg", "")
    assert plain.startswith("postgresql://")
    env = {**os.environ, "DATABASE_URL": plain, "MIGRATION_DATABASE_URL": plain}
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "areas" in inspect(create_engine(clean_db.url)).get_table_names()
