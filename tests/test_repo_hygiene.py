"""Checks that secrets stay out of git. These read the files git tracks."""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def tracked_files() -> list[Path]:
    try:
        out = subprocess.run(
            ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    return [ROOT / line for line in out.splitlines()]


def test_env_file_is_not_tracked():
    names = {p.name for p in tracked_files()}
    assert ".env" not in names
    assert not any(n.endswith(".tfstate") for n in names)


def test_env_example_has_no_token():
    for line in (ROOT / ".env.example").read_text().splitlines():
        if line.startswith("ESP_TOKEN="):
            assert line == "ESP_TOKEN="


SECRET_PATTERNS = [
    re.compile(r"AKIA[0-9A-Z]{16}"),  # AWS access key id
    re.compile(r"aws_secret_access_key", re.IGNORECASE),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(access_key|secret_key)\s*="),  # keys written into Terraform
]


def test_no_secret_shapes_in_tracked_text_files():
    this_file = Path(__file__).resolve()
    for path in tracked_files():
        if path.resolve() == this_file or "vendor" in path.parts:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue  # images and other binary files
        for pattern in SECRET_PATTERNS:
            assert not pattern.search(text), f"{pattern.pattern} found in {path.relative_to(ROOT)}"
