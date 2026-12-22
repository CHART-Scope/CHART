"""End-to-end tests for the public action repository and "Suggest an action".

Through the FastAPI app, a real action feed read from a file URL, and a
stand-in Airtable on a local port: the repository lists only the generic
actions in generic wording and opens one by id, refuses country-only ones,
and a suggestion lands in its scope's table with the base's own columns,
every answer as plain text in the one "Suggested actions" table, and refusals for
tags outside the base's options, missing required text, no token and a
failing Airtable. The web's chip lists are checked against the API's.
"""

from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import get_args

import pytest
from fastapi.testclient import TestClient

from chart.actions import feed as action_feed
from chart.actions import vocabulary
from chart.api.app import app

BASE = {"summary": "", "description": "", "hazards": ["Extreme heat"]}
FEED = {
    "schema_version": 1,
    "published_at": "2026-12-01T10:00:00+00:00",
    "source": "test",
    "actions": [
        {
            **BASE,
            "id": "recGeneric",
            "title": "Provide heat counselling to pregnant women",
            "description": "Counsel during home visits.",
            "countries": [],
            "by_country": {"IN": {"description": "In India, ASHAs counsel."}},
        },
        {**BASE, "id": "recIndia", "title": "Train ASHAs", "countries": ["IN"]},
        {**BASE, "id": "recKenya", "title": "Brief CHPs", "countries": ["KE"]},
    ],
}


@pytest.fixture
def client(tmp_path, monkeypatch) -> TestClient:
    feed_file = tmp_path / "actions.json"
    feed_file.write_text(json.dumps(FEED))
    monkeypatch.setenv("CHART_ACTIONS_URL", feed_file.as_uri())
    monkeypatch.setattr(action_feed, "_cache", None)
    return TestClient(app)


def test_the_repository_lists_generic_actions_in_generic_wording(client) -> None:
    response = client.get("/actions", params={"scope": "generic"})

    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["id"] for item in items] == ["recGeneric"]
    # No country's wording is appended to the generic text.
    assert items[0]["description"] == "Counsel during home visits."
    # Without a scope every published action is still listed, as before.
    every = client.get("/actions").json()["items"]
    assert sorted(item["id"] for item in every) == [
        "recGeneric",
        "recIndia",
        "recKenya",
    ]


def test_a_generic_scope_takes_no_geography(client) -> None:
    response = client.get("/actions", params={"scope": "generic", "geography": "x"})

    assert response.status_code == 422
    assert response.json()["error"] == "SCOPE_TAKES_NO_GEOGRAPHY"


def test_an_action_opens_by_id_and_country_only_ones_do_not(client) -> None:
    opened = client.get("/actions/recGeneric")

    assert opened.status_code == 200
    assert opened.json()["title"] == "Provide heat counselling to pregnant women"
    assert "countries" not in opened.json()
    for missing in ("recIndia", "recKenya", "recNothing"):
        response = client.get(f"/actions/{missing}")
        assert response.status_code == 404
        assert response.json()["error"] == "ACTION_NOT_FOUND"
    assert client.get("/actions/not%20an%20id").status_code == 422


class FakeAirtable:
    """Answers record creates like Airtable, and remembers them."""

    def __init__(self, status: int = 200) -> None:
        self.status = status
        self.requests: list[tuple[str, dict, str]] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append(
                    (self.path, body, self.headers.get("Authorization", ""))
                )
                reply = {"id": "recNew", "fields": body["fields"]}
                data = json.dumps(reply if fake.status == 200 else {}).encode()
                self.send_response(fake.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"


@pytest.fixture
def airtable(monkeypatch) -> FakeAirtable:
    fake = FakeAirtable()
    monkeypatch.setenv("AIRTABLE_API_URL", fake.url)
    monkeypatch.setenv("AIRTABLE_BASE_ID", "appTest")
    monkeypatch.setenv("CHART_SUBMISSION_TOKEN", "submit-token")
    monkeypatch.delenv("CHART_ACTION_REVIEW_EMAIL", raising=False)
    yield fake
    fake.server.shutdown()


SUGGESTION = {
    "scope": "IN",
    "submitter": {"name": "Asha Rao", "organisation": "PHFI", "email": "a@x.org"},
    "title": "Provide shaded waiting areas at antenatal clinics",
    "summary": "Shade and water for pregnant women waiting at clinics.",
    "description": "Set up shade, seating and drinking water at every clinic.",
    "description_in": "In India, use the facility's untied funds.",
    "hazards": ["Extreme heat"],
    "target_populations": ["Pregnant women"],
    "timing": ["Before season"],
    "levels": ["Health facility"],
    "departments": ["Health"],
    "stakeholders": ["Facility in-charge"],
    "cost_level": "Low",
    "references": "WHO (2024) Heat and health: https://who.int/heat",
    "note": "Piloted in two districts.",
}


def test_a_suggestion_lands_in_the_suggested_actions_table(client, airtable) -> None:
    response = client.post("/actions/submissions", json=SUGGESTION)

    assert response.status_code == 201
    assert response.json() == {"status": "pending_review"}
    [(path, body, auth)] = airtable.requests
    # One review table for every scope: nothing lands in a published table.
    assert path == "/v0/appTest/Suggested%20actions"
    assert auth == "Bearer submit-token"
    fields = body["fields"]
    assert fields["Status"] == "Pending review"
    assert fields["Where it applies"] == "India only"
    assert fields["Title"] == SUGGESTION["title"]
    assert fields["Summary"] == SUGGESTION["summary"]
    assert fields["India - Description and key steps"] == SUGGESTION["description_in"]
    assert fields["Climate hazard"] == "Extreme heat"
    assert fields["Timing"] == "Before season"
    assert fields["Cost level"] == "Low"
    assert fields["Responsible department"] == "Health"
    assert fields["Submitted by"] == "Asha Rao"
    assert fields["Organisation"] == "PHFI"
    assert fields["Email"] == "a@x.org"
    assert fields["Note to reviewers"] == "Piloted in two districts."
    # Every value is plain text, so the table needs no option lists.
    assert all(isinstance(value, str) for value in fields.values())
    # Its columns are exactly the template's, so an import makes the table.
    template = (
        Path(__file__).resolve().parents[2] / "docs/airtable/suggested-actions.csv"
    ).read_text()
    assert set(fields) <= set(template.strip().split(","))
    # Empty answers are left out rather than sent blank.
    assert "Kenya - Description and key steps" not in fields
    assert "Rationale" not in fields


def test_a_generic_suggestion_with_only_the_required_text(client, airtable) -> None:
    minimal = {k: SUGGESTION[k] for k in ("title", "summary", "description")}

    assert client.post("/actions/submissions", json=minimal).status_code == 201
    [(path, body, _auth)] = airtable.requests
    assert path == "/v0/appTest/Suggested%20actions"
    assert body["fields"] == {
        "Title": SUGGESTION["title"],
        "Where it applies": "All countries",
        "Status": "Pending review",
        "Summary": SUGGESTION["summary"],
        "Description and key steps": SUGGESTION["description"],
    }


def test_the_review_table_can_be_renamed(client, airtable, monkeypatch) -> None:
    monkeypatch.setenv("CHART_SUGGESTIONS_TABLE", "Inbox")
    assert client.post("/actions/submissions", json=SUGGESTION).status_code == 201
    [(path, _body, _auth)] = airtable.requests
    assert path == "/v0/appTest/Inbox"


@pytest.mark.parametrize(
    "change",
    [
        {"hazards": ["Locusts"]},
        {"scope": "US"},
        {"summary": ""},
        {"title": "x" * 111},
        {"unknown": "field"},
    ],
)
def test_suggestions_outside_the_bases_options_are_refused(
    client, airtable, change
) -> None:
    response = client.post("/actions/submissions", json={**SUGGESTION, **change})

    assert response.status_code == 422
    assert airtable.requests == []


def test_no_token_or_a_failing_airtable_is_unavailable(
    client, airtable, monkeypatch
) -> None:
    airtable.status = 500
    response = client.post("/actions/submissions", json=SUGGESTION)
    assert response.status_code == 503
    assert response.json()["error"] == "ACTION_SUBMISSION_UNAVAILABLE"

    monkeypatch.setenv("CHART_SUBMISSION_TOKEN", "")
    count = len(airtable.requests)
    assert client.post("/actions/submissions", json=SUGGESTION).status_code == 503
    assert len(airtable.requests) == count


WEB_VOCABULARY = (
    Path(__file__).resolve().parents[2]
    / "web/src/features/actionRepository/suggest/vocabulary.ts"
)


@pytest.mark.parametrize(
    "name, literal",
    [
        ("HAZARDS", vocabulary.Hazard),
        ("HEALTH_OUTCOMES", vocabulary.HealthOutcome),
        ("TARGET_POPULATIONS", vocabulary.TargetPopulation),
        ("TIMING", vocabulary.Timing),
        ("ACTION_TYPES", vocabulary.ActionType),
        ("LEVELS", vocabulary.Level),
    ],
)
def test_the_web_offers_the_apis_options(name, literal) -> None:
    source = WEB_VOCABULARY.read_text()
    block = re.search(rf"export const {name} = \[(.*?)\] as const", source, re.S)
    assert block, f"{name} is missing from {WEB_VOCABULARY.name}"
    assert tuple(re.findall(r'"([^"]+)"', block.group(1))) == get_args(literal)
