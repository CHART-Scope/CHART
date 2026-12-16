"""End to end: a queued climate pull that cannot finish must not stay queued.

Each test drives the real worker against a real database and reads the
outcome from the job row the dashboard polls. Nothing below the process
boundary is mocked; the database is in-memory SQLite so the run is repeatable.
"""

from __future__ import annotations

import json
from datetime import date
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from chart.climate.ingestion_jobs import claim_job, create_job
from chart.jobs.climate_pull import run_climate_ingestion
from chart.jobs.worker import Worker
from chart.shared.db.base import Base
from chart.shared.db.models import (
    AdminUnit,
    AppGeography,
    ClimateIngestionJob,
    Geography,
)

SQUARE = {
    "type": "MultiPolygon",
    "coordinates": [[[[36.0, -1.0], [37.0, -1.0], [37.0, -2.0], [36.0, -1.0]]]],
}


@pytest.fixture
def session_factory(tmp_path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with (
        patch("chart.jobs.worker.get_session_factory", return_value=factory),
        patch("chart.jobs.climate_pull.get_session_factory", return_value=factory),
    ):
        yield factory


def _queue_pull(factory, *, with_bbox: bool) -> int:
    """A Kenya pull over one county, the way the API queues it."""
    with factory() as session:
        geography = Geography(slug="kenya", country="Kenya", name="Kenya")
        county = AppGeography(
            id="geo-ke-nairobi",
            country_code="KE",
            level="county",
            level_label="County",
            name="Nairobi",
            path="kenya/nairobi",
        )
        session.add_all([geography, county])
        session.flush()
        bbox = (
            {
                "bbox_north": -1.0,
                "bbox_west": 36.0,
                "bbox_south": -2.0,
                "bbox_east": 37.0,
            }
            if with_bbox
            else {}
        )
        session.add(
            AdminUnit(
                geography_id=geography.id,
                app_geography_id=county.id,
                level="county",
                code="nairobi",
                name="Nairobi",
                boundary=json.dumps(SQUARE),
                **bbox,
            )
        )
        job, _ = create_job(session, country_code="KE", months=[date(2026, 8, 1)])
        session.commit()
        return job.id


def _job(factory, job_id: int) -> ClimateIngestionJob:
    with factory() as session:
        job = session.get(ClimateIngestionJob, job_id)
        assert job is not None
        session.expunge(job)
        return job


def test_pull_that_fails_while_preparing_is_recorded_failed(session_factory, tmp_path):
    # A county with a boundary but no bounding box makes the country envelope
    # raise before any download: the preparation step that used to escape the
    # failure handler and leave the job "running" forever.
    job_id = _queue_pull(session_factory, with_bbox=False)
    worker = Worker(worker_id="test-worker", heartbeat_path=tmp_path / "heartbeat")
    worker.top_up_every = worker.forecast_every  # not under test here
    worker._last_top_up = worker._last_forecast_check = worker.clock()

    started = worker.tick()
    assert started["pulls"] == 1
    worker.wait()

    job = _job(session_factory, job_id)
    assert (job.status, job.stage, job.error_code) == ("failed", "failed", "ValueError")
    assert job.dagster_run_id == "test-worker"
    # Nothing is left for the next tick to dispatch.
    assert worker.tick()["pulls"] == 0


def test_a_pull_left_running_by_a_dead_worker_is_recorded_interrupted(session_factory):
    # The previous worker process claimed the job and died before finishing
    # (a crash, a redeploy). The worker is the only runner, so on start-up a
    # job still "running" cannot be: it is failed so the dashboard can retry.
    job_id = _queue_pull(session_factory, with_bbox=True)
    with session_factory() as session:
        assert claim_job(session, job_id, dagster_run_id="worker-that-died") is not None
        session.commit()

    recovered = Worker(worker_id="worker-reborn").recover_interrupted_pulls()

    assert recovered == [job_id]
    job = _job(session_factory, job_id)
    assert (job.status, job.error_code) == ("failed", "CLIMATE_PULL_INTERRUPTED")


def test_a_job_claimed_by_another_worker_is_not_run_twice(session_factory):
    job_id = _queue_pull(session_factory, with_bbox=True)
    with session_factory() as session:
        assert claim_job(session, job_id, dagster_run_id="other-worker") is not None
        session.commit()

    assert run_climate_ingestion(job_id, "KE", ["2026-08"], worker_id="me") is False
    job = _job(session_factory, job_id)
    assert (job.status, job.dagster_run_id) == ("running", "other-worker")
