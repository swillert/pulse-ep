"""The JWT signing key behind a multi-process WSGI server.

Without a configured key every process signs with a random key of its own.
Two gunicorn workers then reject each other's tokens — measured on the Docker
image's command line: 35 of 60 authenticated requests answered 422. The
application therefore refuses to load under such a server, and the
development server keeps its temporary key.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from pulse_ep.core.config import JWT_KEY_PLACEHOLDERS

REPO = Path(__file__).resolve().parents[1]
UNCONFIGURED = [None, "", *sorted(JWT_KEY_PLACEHOLDERS - {""})]


@pytest.fixture
def signing_key(monkeypatch):
    pytest.importorskip("flask_jwt_extended")
    from pulse_ep.server.app import _signing_key

    monkeypatch.delenv("SERVER_SOFTWARE", raising=False)
    for module in ("uwsgi", "mod_wsgi", "waitress"):
        monkeypatch.delitem(sys.modules, module, raising=False)
    return _signing_key


@pytest.mark.parametrize("configured", UNCONFIGURED)
def test_gunicorn_worker_without_a_key_does_not_load(signing_key, monkeypatch, configured):
    monkeypatch.setenv("SERVER_SOFTWARE", "gunicorn/23.0.0")
    with pytest.raises(RuntimeError, match="PULSE_EP_JWT_SECRET_KEY.*gunicorn"):
        signing_key(configured)


@pytest.mark.parametrize("module", ["uwsgi", "mod_wsgi", "waitress"])
def test_other_multiprocess_servers_are_recognised_by_their_module(
    signing_key, monkeypatch, module
):
    # Not run under these servers here: the marker is the module each of them
    # places into the interpreter it embeds.
    monkeypatch.setitem(sys.modules, module, object())
    with pytest.raises(RuntimeError, match=module):
        signing_key(None)


def test_a_configured_key_is_used_under_gunicorn(signing_key, monkeypatch):
    monkeypatch.setenv("SERVER_SOFTWARE", "gunicorn/23.0.0")
    assert signing_key("k" * 64) == "k" * 64


def test_the_development_server_keeps_a_temporary_key(signing_key):
    with pytest.warns(RuntimeWarning, match="process-local"):
        assert len(signing_key(None)) >= 43


def test_keys_shown_in_published_examples_are_not_accepted():
    assert {
        "change-me-in-production",
        "dev-only-not-secret",
        "replace-me-with-a-random-48-byte-token",
        "pulse-ep-dev-insecure-jwt-secret-CHANGE-ME",
    } <= JWT_KEY_PLACEHOLDERS


def test_env_example_ships_no_key_and_registration_off():
    from dotenv import dotenv_values

    values = dotenv_values(REPO / ".env.example")
    assert values["PULSE_EP_JWT_SECRET_KEY"] in JWT_KEY_PLACEHOLDERS
    assert values["PULSE_EP_ALLOW_SELF_REGISTRATION"] == "0"
    assert values["PULSE_EP_MCP_ENABLED"] == "0"


def test_the_production_server_without_a_key_refuses_to_start(tmp_path):
    """The real runners, no key: exit, with the reason.

    gunicorn with the Docker image's worker count where it runs (not on
    Windows), and waitress, the server documented for Windows, everywhere.
    """
    pytest.importorskip("flask_jwt_extended")
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("PULSE_EP_") and key != "SERVER_SOFTWARE"
    }
    env.update(
        PULSE_EP_ENV_FILE=str(tmp_path / "absent.env"),
        PULSE_EP_CONFIG=str(tmp_path / "absent.ini"),
        PULSE_EP_REPORTS_DIR=str(tmp_path / "reports"),
    )
    commands = {"waitress": ["--listen=127.0.0.1:0", "pulse_ep.server.app:app"]}
    if sys.platform != "win32":
        commands["gunicorn"] = [
            "--bind",
            "127.0.0.1:0",
            "--workers",
            "2",
            "pulse_ep.server.app:app",
        ]
    for server, arguments in commands.items():
        result = subprocess.run(
            [sys.executable, "-m", server, *arguments],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            timeout=90,
        )
        assert result.returncode != 0, server
        assert "PULSE_EP_JWT_SECRET_KEY is not set" in result.stderr, server
        assert f"served by {server}" in result.stderr, server
        if server == "gunicorn":
            assert "Worker failed to boot" in result.stderr
