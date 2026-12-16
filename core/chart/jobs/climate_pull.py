"""Pull one country's climate for the months a queued ingestion job names.

One Copernicus request per country instead of one per area per month:
Copernicus charges in queue time, not bytes, so a country-sized download
serves every area inside it. New months are scored straight away so nobody
waits for them on a click. Any failure, including before the download
starts, is recorded on the job row the dashboard polls.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Callable

from chart.climate.country_pull import pull_country_months
from chart.climate.history import BackfillReport, score_observed
from chart.climate.ingestion_jobs import claim_job, complete_job, fail_job
from chart.shared.db.session import get_session_factory

logger = logging.getLogger(__name__)
Log = Callable[..., None]


def run_climate_ingestion(
    job_id: int,
    country_code: str,
    months: list[str] | list[date],
    *,
    worker_id: str,
    log: Log = logger.info,
) -> bool:
    """Claim and run one queued job. Returns whether this worker ran it."""
    session_factory = get_session_factory()
    try:
        parsed = [
            item if isinstance(item, date) else date.fromisoformat(f"{item}-01")
            for item in months
        ]
        with session_factory() as session:
            job = claim_job(session, job_id, dagster_run_id=worker_id)
            if job is None:
                log("Job %s is not ours to run", job_id)
                return False
            session.commit()
        outcome = pull_country_months(session_factory, country_code, parsed, log=log)
        with session_factory() as session:
            complete_job(
                session,
                job_id,
                climate_run_id=outcome.climate_run_id,
                areas_done=outcome.areas_done,
            )
            session.commit()
        log(
            "Pulled %s: run=%s, %d/%d areas, %d monthly rows, %d daily rows; "
            "no coverage: %s",
            country_code,
            outcome.climate_run_id,
            outcome.areas_done,
            outcome.areas_total,
            outcome.monthly_rows,
            outcome.daily_rows,
            outcome.skipped or "none",
        )
        scoring = BackfillReport(country_code=country_code)
        score_observed(session_factory, country_code, parsed, scoring, log=log)
        log("Scored %s new months for %s", scoring.scored, country_code)
        return True
    except Exception as error:
        with session_factory() as session:
            fail_job(
                session,
                job_id,
                error_code=getattr(error, "code", type(error).__name__),
            )
            session.commit()
        raise
