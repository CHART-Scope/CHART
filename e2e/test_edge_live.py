"""The public edge end to end, against the deployed site (``make e2e-infra``).

What a stranger on the internet gets: security headers on every response,
no Keycloak admin console or master realm, no SSH port, and, once CloudFront
is in front, no way to reach the host directly without CloudFront's header.
Set ``CHART_PUBLIC_ORIGIN`` to test another deployment; ``CHART_ORIGIN_HOST``
turns on the direct-origin checks.
"""

from __future__ import annotations

import os
import socket
import ssl
import urllib.error
import urllib.request

import certifi
import pytest

PUBLIC = os.environ.get(
    "CHART_PUBLIC_ORIGIN", "https://chartforclimateaction.org"
).rstrip("/")
ORIGIN_HOST = os.environ.get("CHART_ORIGIN_HOST", "")
HOST = PUBLIC.split("://", 1)[1]
CONTEXT = ssl.create_default_context(cafile=certifi.where())


def _get(url: str, headers: dict | None = None) -> tuple[int, dict]:
    request = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=30, context=CONTEXT) as response:
            return response.status, {k.lower(): v for k, v in response.headers.items()}
    except urllib.error.HTTPError as error:
        return error.code, {k.lower(): v for k, v in error.headers.items()}


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=4):
            return True
    except OSError:
        return False


def test_every_response_carries_the_security_headers():
    status, headers = _get(f"{PUBLIC}/api/build")
    assert status == 200
    assert "max-age=31536000" in headers.get("strict-transport-security", "")
    assert headers.get("x-content-type-options") == "nosniff"
    assert headers.get("x-frame-options", "").upper() in {"SAMEORIGIN", "DENY"}
    assert "strict-origin" in headers.get("referrer-policy", "")
    assert "server" not in headers or headers["server"].lower() not in {"caddy"}


def test_keycloak_admin_and_master_realm_are_not_reachable():
    for path in (
        "/identity/admin/",
        "/identity/admin/master/console/",
        "/identity/realms/master",
        "/identity/realms/master/.well-known/openid-configuration",
    ):
        status, _ = _get(f"{PUBLIC}{path}")
        assert status == 404, (path, status)
    # Sign-in still works: the application realm stays public.
    status, _ = _get(f"{PUBLIC}/identity/realms/chart/.well-known/openid-configuration")
    assert status == 200


def test_ssh_is_closed_on_the_host():
    target = ORIGIN_HOST or HOST
    assert not _port_open(target, 22), f"port 22 answers on {target}"


@pytest.mark.skipif(
    not ORIGIN_HOST, reason="CHART_ORIGIN_HOST not set: no edge in front yet"
)
def test_the_host_serves_only_cloudfront():
    # Without CloudFront's header the host refuses, even on the right name.
    status, _ = _get(f"https://{ORIGIN_HOST}/api/build", headers={"Host": HOST})
    assert status == 403
    # The public name is served by CloudFront, not by the host directly.
    _, headers = _get(f"{PUBLIC}/api/build")
    assert "cloudfront" in headers.get("via", "").lower() or "x-amz-cf-id" in headers
