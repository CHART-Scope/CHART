"""The action repository end to end: Airtable rows -> publisher -> feed -> API.

The runner published e2e/fixtures/airtable_actions.json through the real
publisher (``chart.actions.publish``) from the local Airtable stand-in into
``CHART_E2E_ACTIONS_FEED``; the stand-in serves that file as the public feed
the API reads. No real Airtable or S3 is contacted.
"""

import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
FEED_DIR = Path(os.environ.get("CHART_E2E_ACTIONS_FEED", "."))
PRIVATE = ["curator@example.org", "Jane Curator", "Curators Ltd", "internal reviewer"]
STUB_AIRTABLE = {
    "AIRTABLE_TOKEN": "e2e-airtable-token",
    "AIRTABLE_BASE_ID": "appE2Etest0000001",
}


def control(**state):
    httpx.post(
        os.environ["CHART_E2E_AI_STUB"] + "/control", json=state
    ).raise_for_status()


def publish(out: Path, **env) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "chart.actions.publish", "--out", str(out)],
        cwd=ROOT,
        env={
            **os.environ,
            "AIRTABLE_API_URL": os.environ["CHART_E2E_AI_STUB"],
            **STUB_AIRTABLE,
            **env,
        },
        capture_output=True,
        text=True,
    )


@pytest.fixture
def stub_state():
    yield
    control(feed="ok", airtable_empty=False, airtable_fail=0)


def by_title(items):
    return {item["title"]: item for item in items}


def test_publisher_keeps_only_published_allowed_content():
    text = (FEED_DIR / "actions.json").read_text()
    feed = json.loads(text)
    assert feed["schema_version"] == 1
    actions = by_title(feed["actions"])
    # Every page of every table was read (two rows per page); Drafts never leave.
    assert set(actions) == {
        "Act on IMD heat alerts",
        "Cool shelters in markets",
        "Counsel pregnant women on heat",
        "County heat early warning",
        "Flood barriers",
        "Year-round heat surveillance",
    }
    assert not any(value in text for value in PRIVATE)
    counsel = actions["Counsel pregnant women on heat"]
    assert counsel["countries"] == [] and counsel["seasons"] == ["before"]
    assert actions["Act on IMD heat alerts"]["countries"] == ["IN"]
    assert actions["County heat early warning"]["countries"] == ["KE"]
    assert actions["Year-round heat surveillance"]["seasons"] == [
        "before",
        "during",
        "after",
    ]
    assert counsel["references"] == [
        {"citation": "WHO heat guide", "url": "https://www.who.int/e2e-heat"},
        {"citation": "A citation without a link", "url": None},
    ]
    assert counsel["by_country"]["KE"]["stakeholders"] == ["CHP", "CHA"]
    assert counsel["by_country"]["IN"] == {"stakeholders": ["ASHA"]}
    assert counsel["trigger_alert_level"] == "Orange"
    assert counsel["trigger_threshold"] == 37.5
    assert counsel["trigger_threshold_unit"] == "°C"
    assert counsel["trigger_lead_days"] == 3
    # The thumbnail and images are copied (Airtable links expire) and the feed
    # points at the copies; a Draft's thumbnail is never copied.
    assert counsel["thumbnail"]["filename"] == "counselling-icon.png"
    assert counsel["thumbnail"]["url"].endswith("/v1/images/attE2EThumb00001.png")
    (image,) = counsel["images"]
    assert image["filename"] == "counselling.png"
    assert image["url"].endswith("/v1/images/attE2EImage00001.png")
    assert sorted(path.name for path in (FEED_DIR / "images").iterdir()) == [
        "attE2EImage00001.png",
        "attE2EThumb00001.png",
    ]
    # A PDF in Image Attachments becomes a document with its first-page
    # preview; a saved web page is not published at all.
    (guide,) = counsel["documents"]
    assert guide["filename"] == "Heat guide – midwives.pdf"
    assert guide["url"].endswith("/v1/documents/attE2EGuide00001.pdf")
    assert guide["preview_url"].endswith("/v1/documents/attE2EGuide00001-preview.png")
    assert sorted(path.name for path in (FEED_DIR / "documents").iterdir()) == [
        "attE2EGuide00001-preview.png",
        "attE2EGuide00001.pdf",
    ]
    assert "keep-your-home-cool" not in text
    assert (FEED_DIR / "images/attE2EThumb00001.png").read_bytes()[:4] == b"\x89PNG"
    assert actions["Cool shelters in markets"]["thumbnail"] is None


def test_publisher_refuses_an_empty_feed_and_a_bad_token(tmp_path, stub_state):
    control(airtable_empty=True)
    empty = publish(tmp_path / "empty")
    assert empty.returncode == 1
    assert "refusing to publish an empty feed" in empty.stderr
    assert not (tmp_path / "empty/actions.json").exists()

    control(airtable_empty=False)
    denied = publish(tmp_path / "denied", AIRTABLE_TOKEN="wrong-token")
    assert denied.returncode != 0 and "401" in denied.stderr
    assert not (tmp_path / "denied/actions.json").exists()
    assert "wrong-token" not in denied.stderr

    # A briefly failing Airtable is read again; one that keeps failing stops
    # the publish with the table it was reading, never the token.
    control(airtable_fail=2)
    retried = publish(tmp_path / "retried", AIRTABLE_RETRY_SECONDS="0")
    assert retried.returncode == 0, retried.stderr
    assert (tmp_path / "retried/actions.json").exists()
    control(airtable_fail=3)
    failing = publish(tmp_path / "failing", AIRTABLE_RETRY_SECONDS="0")
    assert failing.returncode == 1
    assert "Airtable answered 500 reading 'Generic actions'" in failing.stderr
    assert "attempt 3 of 3" in failing.stderr and "SERVER_ERROR" in failing.stderr
    assert "Traceback" not in failing.stderr
    assert STUB_AIRTABLE["AIRTABLE_TOKEN"] not in failing.stderr
    assert not (tmp_path / "failing/actions.json").exists()

    missing = publish(tmp_path / "missing", AIRTABLE_TOKEN="")
    assert missing.returncode == 2 and "Set AIRTABLE_TOKEN" in missing.stderr


def test_api_serves_a_country_its_own_actions_in_its_wording(client):
    response = client.get("/actions", params={"geography": "geo-ke-kajiado"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["source"] == "feed" and body["country"] == "KE"
    actions = by_title(body["items"])
    assert "County heat early warning" in actions
    assert "Act on IMD heat alerts" not in actions
    assert "Unreviewed draft action" not in actions
    counsel = actions["Counsel pregnant women on heat"]
    assert counsel["stakeholders"] == ["CHP", "CHA"]
    assert counsel["departments"] == ["Ministry of Health; county health departments"]
    # Kenya's text follows the generic text; its lists replace the generic ones.
    assert counsel["description"] == (
        "Counsel during routine visits.\n\nCore messages:\n1. Drink water often"
        "\n2. Rest in the shade\n\n"
        "Community health promoters counsel during household visits."
    )
    assert counsel["thumbnail"]["filename"] == "counselling-icon.png"
    assert counsel["trigger_lead_days"] == 3
    assert "countries" not in counsel and "by_country" not in counsel
    assert not any(value in response.text for value in PRIVATE)

    india = by_title(
        client.get("/actions", params={"geography": "geo-in-madhya-pradesh"}).json()[
            "items"
        ]
    )
    assert (
        "Act on IMD heat alerts" in india and "County heat early warning" not in india
    )
    assert india["Counsel pregnant women on heat"]["stakeholders"] == ["ASHA"]

    everywhere = client.get("/actions").json()
    assert everywhere["country"] is None and len(everywhere["items"]) == 6
    generic = by_title(everywhere["items"])["Counsel pregnant women on heat"]
    assert generic["stakeholders"] == ["Community health worker"]
    assert "Community health promoters" not in generic["description"]

    unknown = client.get("/actions", params={"geography": "geo-nowhere"})
    assert unknown.status_code == 404
    assert unknown.json()["error"] == "GEOGRAPHY_NOT_FOUND"


def test_api_keeps_the_last_good_feed_when_it_breaks(client, stub_state):
    good = client.get("/actions", params={"geography": "geo-ke-kajiado"}).json()
    for state in ("down", "invalid"):
        control(feed=state)
        response = client.get("/actions", params={"geography": "geo-ke-kajiado"})
        assert response.status_code == 200, response.text
        assert response.json() == good
        assert "leak@example.org" not in response.text


def test_without_any_good_read_the_bundled_copy_is_served():
    # A fresh API whose feed URL refuses connections, as on a machine offline.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        closed = sock.getsockname()[1]
    with api_process(f"http://127.0.0.1:{closed}/actions.json") as url:
        response = httpx.get(url + "/actions", timeout=30)
        assert response.status_code == 200, response.text
        bundled = json.loads(
            (ROOT / "core/chart/actions/actions.json").read_text(encoding="utf-8")
        )
        assert response.json()["source"] == "bundled"
        assert [item["id"] for item in response.json()["items"]] == [
            action["id"] for action in bundled["actions"]
        ]
        # Nothing is published offline, so there is no PDF to download.
        missing = httpx.get(url + "/actions/documents/attE2EGuide00001.pdf")
        assert missing.status_code == 404


def test_a_published_pdf_downloads_under_its_own_name():
    feed = os.environ["CHART_E2E_AI_STUB"] + "/v1/actions.json"
    with api_process(feed) as url:
        response = httpx.get(url + "/actions/documents/attE2EGuide00001.pdf")
        assert response.status_code == 200, response.text
        assert response.headers["content-type"] == "application/pdf"
        disposition = response.headers["content-disposition"]
        assert disposition.startswith(
            'attachment; filename="Heat guide _ midwives.pdf"'
        )
        assert "filename*=UTF-8''Heat%20guide%20%E2%80%93%20midwives.pdf" in disposition
        assert (
            response.content
            == (FEED_DIR / "documents/attE2EGuide00001.pdf").read_bytes()
        )
        # Only PDFs the feed publishes, and only plain file names.
        unknown = httpx.get(url + "/actions/documents/attE2EUnknown001.pdf")
        assert unknown.status_code == 404
        assert unknown.json() == {"error": "DOCUMENT_NOT_FOUND"}
        assert httpx.get(url + "/actions/documents/..%2Factions.json").status_code in (
            404,
            422,
        )


def test_published_pictures_and_pdfs_are_served_inline_by_the_api():
    """The feed's files sit in a private bucket, so the browser gets them from
    the API: thumbnails and pictures as images, PDFs inline for the viewer."""
    feed = os.environ["CHART_E2E_AI_STUB"] + "/v1/actions.json"
    with api_process(feed) as url:
        picture = httpx.get(url + "/actions/files/images/attE2EThumb00001.png")
        assert picture.status_code == 200, picture.text
        assert picture.headers["content-type"] == "image/png"
        assert picture.headers["content-disposition"] == "inline"
        assert (
            picture.content == (FEED_DIR / "images/attE2EThumb00001.png").read_bytes()
        )

        inline = httpx.get(url + "/actions/files/documents/attE2EGuide00001.pdf")
        assert inline.status_code == 200
        assert inline.headers["content-type"] == "application/pdf"
        assert inline.headers["content-disposition"] == "inline"

        # Only files the current feed names, in the two folders it writes.
        assert (
            httpx.get(url + "/actions/files/images/attE2EUnknown001.png").status_code
            == 404
        )
        assert httpx.get(
            url + "/actions/files/other/attE2EThumb00001.png"
        ).status_code in (404, 422)
        assert httpx.get(
            url + "/actions/files/images/..%2Factions.json"
        ).status_code in (404, 422)


@contextmanager
def api_process(feed_url: str, **settings: str) -> Iterator[str]:
    """A fresh API on its own port reading the action feed at ``feed_url``."""

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {
        **os.environ,
        "CHART_ACTIONS_URL": feed_url,
        "CHART_ACTIONS_TIMEOUT_SECONDS": "2",
        **settings,
    }
    api = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "chart.api.app:app", "--port", str(port)],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        url = f"http://127.0.0.1:{port}"
        for _ in range(60):
            try:
                if httpx.get(url + "/live", timeout=2).is_success:
                    break
            except httpx.HTTPError:
                time.sleep(1)
        yield url
    finally:
        api.terminate()
        api.wait(timeout=15)


def test_public_read_never_opens_vra_or_disabled_intake():
    with api_process(
        "", CHART_PUBLIC_READ="true", CHART_READ_CACHE="1", CHART_SUBMISSION_TOKEN=""
    ) as url:
        for suffix in (
            "indicators",
            "geo-in/map",
            "geo-in/assessment",
            "geo-in/matrix",
            "geo-in/areas/geo-in-mp",
        ):
            response = httpx.get(f"{url}/vra/{suffix}")
            assert response.status_code == 401
            assert "no-store" in response.headers["cache-control"]
        assert httpx.get(url + "/actions").status_code == 200
        proposal = {
            "title": "Shade paths",
            "description": "Shade paths leading to clinics.",
            "evidence": "Example report",
        }
        assert (
            httpx.post(url + "/actions/submissions", json=proposal).status_code == 503
        )


def test_proposal_is_private_until_review(client, tmp_path):
    proposal = {
        "title": "Shade clinic paths",
        "description": "Plant trees along the approach to every clinic.",
        "evidence": "Synthetic review note",
    }
    for invalid in (
        {"status": "Published"},
        {"title": "   "},
        {"description": "Too short"},
    ):
        assert (
            client.post(
                "/actions/submissions", json={**proposal, **invalid}
            ).status_code
            == 422
        )
    response = client.post("/actions/submissions", json=proposal)
    assert response.status_code == 201
    assert response.json() == {"status": "pending_review"}
    base = os.environ["CHART_E2E_AI_STUB"] + "/v0/appE2Etest0000001/Generic%20actions"
    params = {}
    rows = []
    while True:
        page = httpx.get(
            base,
            params=params,
            headers={"Authorization": "Bearer " + STUB_AIRTABLE["AIRTABLE_TOKEN"]},
        ).json()
        rows.extend(
            row["fields"]
            for row in page["records"]
            if row["fields"]["Title"] == proposal["title"]
        )
        if "offset" not in page:
            break
        params = {"offset": page["offset"]}
    assert rows == [
        {
            "Title": proposal["title"],
            "Description and key steps": proposal["description"],
            "Note to reviewers": proposal["evidence"],
            "Status": "Pending review",
        }
    ]
    assert publish(tmp_path).returncode == 0
    output = (tmp_path / "actions.json").read_text()
    assert proposal["title"] not in output and proposal["evidence"] not in output
