"""Where opted-in installations report, on the one server that counts them.

Public by design: a reporting installation has no account here, and the
summary holds counts only. Both answer 404 unless this server collects.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from chart.shared.db.session import get_session_factory

from . import service
from .schemas import InstallationReport, TelemetrySummary


def _require_collecting() -> None:
    if not service.collecting():
        raise HTTPException(status_code=404, detail="TELEMETRY_NOT_COLLECTED")


router = APIRouter(
    prefix="/telemetry",
    tags=["telemetry"],
    dependencies=[Depends(_require_collecting)],
)


@router.post("/installations", status_code=204)
def post_installation(report: InstallationReport) -> None:
    with get_session_factory()() as session:
        service.record_report(session, report)


@router.get("/summary", response_model=TelemetrySummary)
def get_summary() -> TelemetrySummary:
    with get_session_factory()() as session:
        return service.summarize(session)
