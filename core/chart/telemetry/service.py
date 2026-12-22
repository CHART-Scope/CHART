"""Counting CHART installations.

An installation with ``CHART_TELEMETRY_URL`` set sends one small report a day
(``send_report``, called by the worker). The deployment's compose file sets it
unless the operator empties it; unset, as in local development, sends nothing.
The CHART server that counts them runs with ``CHART_TELEMETRY_COLLECT=true``
and keeps one row per installation. What is sent and kept: docs/telemetry.md.
"""

from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime, timedelta, timezone
from importlib.metadata import version

import httpx
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from chart.setup.service import SETUP_ID
from chart.shared.db.models import SetupStateRecord, TelemetryInstallation

from .schemas import InstallationReport, TelemetrySummary

logger = logging.getLogger(__name__)

ACTIVE = timedelta(days=30)
#: An installation not heard from for this long is deleted.
RETENTION = timedelta(days=365)


def report_url() -> str:
    return os.getenv("CHART_TELEMETRY_URL", "").strip()


def collecting() -> bool:
    return os.getenv("CHART_TELEMETRY_COLLECT", "").strip().lower() == "true"


def build_report(session: Session) -> InstallationReport | None:
    """This installation's report, or None until its setup is complete.

    The id is random, made on the first report and kept in ``setup_state``.
    """
    state = session.get(SetupStateRecord, SETUP_ID, with_for_update=True)
    if state is None or not state.completed:
        return None
    if state.installation_id is None:
        state.installation_id = str(uuid.uuid4())
    report = InstallationReport(
        installation_id=uuid.UUID(state.installation_id),
        version=version("chart"),
        schema_revision=session.scalar(text("SELECT version_num FROM alembic_version")),
    )
    session.commit()  # keeps the id, and frees the row before the network call
    return report


def send_report(session: Session) -> bool:
    """Send this installation's report. A failure is logged, never raised."""
    url = report_url()
    if not url:
        return False
    try:
        report = build_report(session)
        if report is None:
            return False
        body = report.model_dump(mode="json")
        httpx.post(url, json=body, timeout=10).raise_for_status()
    except Exception as error:  # noqa: BLE001 - telemetry must not stop the worker
        logger.warning("Telemetry report not sent: %s", error)
        return False
    logger.info("Telemetry report sent to %s: %s", url, body)
    return True


def record_report(
    session: Session, report: InstallationReport, *, now: datetime | None = None
) -> None:
    """Keep the installation's latest report and drop those long silent."""
    now = now or datetime.now(timezone.utc)
    session.execute(
        delete(TelemetryInstallation).where(
            TelemetryInstallation.last_seen_at < now - RETENTION
        )
    )
    id_ = str(report.installation_id)
    row = session.get(TelemetryInstallation, id_)
    if row is None:
        row = TelemetryInstallation(id=id_, first_seen_at=now)
        session.add(row)
    row.version = report.version
    row.schema_revision = report.schema_revision
    row.last_seen_at = now
    try:
        session.commit()
    except IntegrityError:
        # The same installation's first report arrived twice at once.
        session.rollback()


def summarize(session: Session, *, now: datetime | None = None) -> TelemetrySummary:
    since = (now or datetime.now(timezone.utc)) - ACTIVE
    by_version = session.execute(
        select(TelemetryInstallation.version, func.count())
        .where(TelemetryInstallation.last_seen_at >= since)
        .group_by(TelemetryInstallation.version)
    ).all()
    counts = {name: count for name, count in by_version}
    return TelemetrySummary(
        known=session.scalar(select(func.count()).select_from(TelemetryInstallation))
        or 0,
        active_last_30_days=sum(counts.values()),
        active_by_version=counts,
    )
