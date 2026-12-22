"""Write-only intake. Airtable reviewers own all tags and publication."""

import logging
import os
import smtplib
import ssl
from email.message import EmailMessage
from typing import Annotated
from urllib.parse import quote

import httpx

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .publish import DEFAULT_BASE_ID
from .schemas import CostLevel
from .vocabulary import (
    SCOPE_TABLES,
    ActionType,
    Hazard,
    HealthOutcome,
    Level,
    Scope,
    TargetPopulation,
    Timing,
)


Short = Annotated[str, StringConstraints(max_length=200)]
Text = Annotated[str, StringConstraints(max_length=4000)]
Names = Annotated[list[Short], Field(max_length=20)]


class Submitter(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: Short = ""
    organisation: Short = ""
    email: Short = ""


class Proposal(BaseModel):
    """A suggested action, as the "Suggest an action" steps collect it.

    Only the title, summary and description are required; tags come from the
    base's own options (``vocabulary``). Reviewers check, edit and publish.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    scope: Scope = "generic"
    submitter: Submitter = Submitter()
    title: str = Field(min_length=3, max_length=110)
    summary: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=20, max_length=4000)
    description_in: Text = ""
    description_ke: Text = ""
    hazards: list[Hazard] = []
    health_outcomes: list[HealthOutcome] = []
    target_populations: list[TargetPopulation] = []
    timing: list[Timing] = []
    action_types: list[ActionType] = []
    levels: list[Level] = []
    departments: Names = []
    stakeholders: Names = []
    stakeholders_in: Names = []
    stakeholders_ke: Names = []
    other_stakeholders: Text = ""
    rationale: Text = ""
    expected_outcomes: Text = ""
    cost_level: CostLevel | None = None
    cost_reasoning: Text = ""
    references: Text = ""
    case_studies: Text = ""
    decision_trigger: Text = ""
    note: Text = ""


class SubmissionError(Exception):
    """No confirmed write. Never expose provider responses or credentials."""


def airtable_fields(proposal: Proposal) -> dict[str, object]:
    """The record a suggestion creates, in the action base's own columns.

    Free-text names (departments, stakeholders) and the submitter go in the
    reviewers' note: they are not options of the base, and the note is never
    published (``publish`` copies only allowed fields).
    """

    fields: dict[str, object] = {
        "Title": proposal.title,
        "Summary": proposal.summary,
        "Description and key steps": proposal.description,
        "India - Description and key steps": proposal.description_in,
        "Kenya - Description and key steps": proposal.description_ke,
        "Climate hazard": proposal.hazards,
        "Health outcome": proposal.health_outcomes,
        "Target population": proposal.target_populations,
        "Timing": proposal.timing,
        "Action type": proposal.action_types,
        "Level": proposal.levels,
        "Rationale": proposal.rationale,
        "Expected outcomes": proposal.expected_outcomes,
        "Cost level": proposal.cost_level,
        "Cost reasoning": proposal.cost_reasoning,
        "References": proposal.references,
        "Case studies": proposal.case_studies,
        "CHART decision trigger": proposal.decision_trigger,
        "Note to reviewers": _reviewer_note(proposal),
        "Status": "Pending review",
    }
    return {name: value for name, value in fields.items() if value}


def _reviewer_note(proposal: Proposal) -> str:
    who = proposal.submitter
    lines = [
        ("Submitted by", ", ".join(v for v in (who.name, who.organisation) if v)),
        ("Email", who.email),
        ("Responsible department", "; ".join(proposal.departments)),
        ("Responsible stakeholders", "; ".join(proposal.stakeholders)),
        ("India stakeholders", "; ".join(proposal.stakeholders_in)),
        ("Kenya stakeholders", "; ".join(proposal.stakeholders_ke)),
        ("Other stakeholders", proposal.other_stakeholders),
        ("Note", proposal.note),
    ]
    return "\n".join(f"{label}: {value}" for label, value in lines if value)


async def submit_proposal(proposal: Proposal) -> str:
    token = os.getenv("CHART_SUBMISSION_TOKEN", "").strip()
    if not token:
        raise SubmissionError
    base = os.getenv("AIRTABLE_BASE_ID", "").strip() or DEFAULT_BASE_ID
    api = os.getenv("AIRTABLE_API_URL", "https://api.airtable.com").rstrip("/")
    table = quote(SCOPE_TABLES[proposal.scope], safe="")
    # A create is not idempotent. Do not replay an ambiguous timeout.
    async with httpx.AsyncClient(timeout=10) as client:
        try:
            result = await client.post(
                f"{api}/v0/{quote(base, safe='')}/{table}",
                headers={"Authorization": f"Bearer {token}"},
                json={"fields": airtable_fields(proposal)},
            )
            result.raise_for_status()
            record = result.json()
        except (httpx.HTTPError, ValueError):
            raise SubmissionError from None
    if (
        not isinstance(record, dict)
        or not isinstance(record.get("id"), str)
        or not record["id"]
        or not isinstance(record.get("fields"), dict)
        or record.get("fields", {}).get("Status") != "Pending review"
    ):
        raise SubmissionError
    return record["id"]


def notify_reviewer(record_id: str, table: str = "Generic actions") -> None:
    """A failed alert must never cause a second Airtable create."""
    recipient = os.getenv("CHART_ACTION_REVIEW_EMAIL", "").strip()
    if not recipient:
        return  # Installations can use Airtable's own notifications.
    try:
        note = EmailMessage()
        note["From"] = os.environ["SMTP_FROM"]
        note["To"] = recipient
        note["Subject"] = "CHART action pending review"
        note.set_content(
            f"Open {table} in Airtable and review record {record_id}. "
            "Check the evidence and tags before publishing."
        )
        host = os.environ["SMTP_HOST"]
        port = int(os.getenv("SMTP_PORT", "587"))
        security = os.getenv("SMTP_SECURITY", "starttls").lower()
        if security not in {"ssl", "starttls", "none"}:
            raise ValueError("Invalid SMTP security")
        context = ssl.create_default_context()
        with (
            smtplib.SMTP_SSL(host, port, timeout=10, context=context)
            if security == "ssl"
            else smtplib.SMTP(host, port, timeout=10)
        ) as smtp:
            if security == "starttls":
                smtp.starttls(context=context)
            if username := os.getenv("SMTP_USERNAME"):
                smtp.login(username, os.environ["SMTP_PASSWORD"])
            smtp.send_message(note)
    except (OSError, ValueError, KeyError, smtplib.SMTPException):
        logging.getLogger(__name__).warning(
            "Reviewer notification failed. Check pending actions in Airtable."
        )
