"""Write-only intake. Airtable reviewers own all tags and publication."""

import logging
import os
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ConfigDict, Field

from .publish import DEFAULT_BASE_ID


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=20, max_length=4000)
    evidence: str = Field(min_length=5, max_length=1000)


class SubmissionError(Exception):
    """No confirmed write. Never expose provider responses or credentials."""


async def submit_proposal(proposal: Proposal) -> str:
    token = os.getenv("CHART_SUBMISSION_TOKEN", "").strip()
    if not token:
        raise SubmissionError
    base = os.getenv("AIRTABLE_BASE_ID", "").strip() or DEFAULT_BASE_ID
    api = os.getenv("AIRTABLE_API_URL", "https://api.airtable.com").rstrip("/")
    fields = {
        "Title": proposal.title,
        "Description and key steps": proposal.description,
        "Note to reviewers": proposal.evidence,
        "Status": "Pending review",
    }
    # A create is not idempotent. Do not replay an ambiguous timeout.
    async with httpx.AsyncClient(timeout=10) as client:
        try:
            result = await client.post(
                f"{api}/v0/{quote(base, safe='')}/Generic%20actions",
                headers={"Authorization": f"Bearer {token}"},
                json={"fields": fields},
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


def notify_reviewer(record_id: str) -> None:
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
            f"Open Generic actions in Airtable and review record {record_id}. "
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
