"""Keycloak's operator credentials, through the real recovery command.

The command runs as its own process against an HTTP server that stands in for
Keycloak and records each sign-in it receives.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest


@pytest.fixture
def keycloak():
    sign_ins: list[tuple[str, str]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"])).decode()
            form = urllib.parse.parse_qs(body)
            sign_ins.append((form["username"][0], form["password"][0]))
            self._reply(b'{"access_token": "token"}')

        def do_GET(self):
            self._reply(b"[]")

        def _reply(self, body: bytes):
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", sign_ins
    server.shutdown()
    server.server_close()


def _recover(**settings: str) -> subprocess.CompletedProcess[str]:
    env = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith("KEYCLOAK_") and name != "CHART_WEB_ORIGIN"
    }
    command = [sys.executable, "-m", "chart.identity.cli"]
    options = ["--username", "ada", "--email", "ada@example.org", "--confirm", "ada"]
    return subprocess.run(
        command + options,
        env={**env, **settings},
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.mark.parametrize(
    ("supplied", "missing"),
    [
        ({}, "KEYCLOAK_ADMIN_USERNAME and KEYCLOAK_ADMIN_PASSWORD"),
        ({"KEYCLOAK_ADMIN_USERNAME": "operator"}, "KEYCLOAK_ADMIN_PASSWORD"),
        (
            {"KEYCLOAK_ADMIN_USERNAME": "operator", "KEYCLOAK_ADMIN_PASSWORD": " "},
            "KEYCLOAK_ADMIN_PASSWORD",
        ),
        ({"KEYCLOAK_ADMIN_PASSWORD": "a-strong-one"}, "KEYCLOAK_ADMIN_USERNAME"),
    ],
)
def test_a_public_chart_stops_without_operator_credentials(
    keycloak, supplied, missing
) -> None:
    url, sign_ins = keycloak

    result = _recover(
        KEYCLOAK_ADMIN_URL=url, CHART_WEB_ORIGIN="https://chart.example", **supplied
    )

    assert result.returncode == 2
    assert f"Set {missing}:" in result.stderr
    assert "a-strong-one" not in result.stderr
    assert sign_ins == []


def test_a_keycloak_on_another_host_needs_operator_credentials() -> None:
    result = _recover(KEYCLOAK_ADMIN_URL="http://chart-keycloak:8080/identity")

    assert result.returncode == 2
    assert "Set KEYCLOAK_ADMIN_USERNAME and KEYCLOAK_ADMIN_PASSWORD:" in result.stderr


@pytest.mark.parametrize(
    ("settings", "expected"),
    [
        (
            {
                "CHART_WEB_ORIGIN": "https://chart.example",
                "KEYCLOAK_ADMIN_USERNAME": "operator",
                "KEYCLOAK_ADMIN_PASSWORD": "a-strong-one",
            },
            ("operator", "a-strong-one"),
        ),
        ({}, ("admin", "admin")),
        ({"CHART_WEB_ORIGIN": "http://127.0.0.1:3100"}, ("admin", "admin")),
    ],
)
def test_supplied_or_local_credentials_reach_keycloak(
    keycloak, settings, expected
) -> None:
    url, sign_ins = keycloak

    result = _recover(KEYCLOAK_ADMIN_URL=url, **settings)

    assert sign_ins == [expected]
    # Signed in, then found nobody to recover in the empty realm.
    assert "ADMIN_RECOVERY_USER_NOT_FOUND" in result.stderr
