"""Recover interrupted climate pulls through real HTTP, PostGIS and the worker.

The runner supplies disposable services. A worker process that claimed a job
and died is modelled by claiming under one worker id and starting another
worker: the real recovery step records the interrupted pull without starting
a Copernicus download or replacing any application dependency.
"""

from datetime import datetime, timedelta, timezone

from chart.climate.ingestion_jobs import claim_job
from chart.jobs.worker import Worker
from chart.shared.db.models import ClimateIngestionJob

ENDPOINT = "/climate/ingestion-jobs"
REQUEST = {"country_code": "IN", "months": ["2026-08"]}


def read_job(client, admin_headers, job_id):
    response = client.get(
        ENDPOINT, params={"country_code": "IN"}, headers=admin_headers
    )
    assert response.status_code == 200, response.text
    return next(job for job in response.json() if job["id"] == job_id)


def test_a_pull_interrupted_by_a_worker_restart_releases_the_country_for_retry(
    client, admin_headers, jobs, tmp_path
):
    factory, queue = jobs
    queued = queue()
    dead = Worker(worker_id="worker-that-died", heartbeat_path=tmp_path / "hb1")
    with factory() as session:
        claimed = claim_job(session, queued["id"], dagster_run_id=dead.worker_id)
        assert claimed is not None
        session.commit()
    before = read_job(client, admin_headers, queued["id"])
    assert before["status"] == "running"
    assert queue()["id"] == queued["id"], "Live pulls must still deduplicate"

    # The next worker process starts: whatever was still running cannot be.
    reborn = Worker(worker_id="worker-reborn", heartbeat_path=tmp_path / "hb2")
    assert reborn.recover_interrupted_pulls() == [queued["id"]]

    failed = read_job(client, admin_headers, queued["id"])
    assert (failed["status"], failed["stage"], failed["error_code"]) == (
        "failed",
        "failed",
        "CLIMATE_PULL_INTERRUPTED",
    )
    with factory() as session:
        saved = session.get(ClimateIngestionJob, queued["id"])
        assert saved.status == "failed"
        assert saved.dagster_run_id == dead.worker_id
    retry = queue()
    assert retry["id"] != queued["id"]
    assert retry["status"] == "queued"
    assert retry["error_code"] is None
    assert read_job(client, admin_headers, queued["id"])["status"] == "failed"


def test_an_active_pull_is_not_failed_for_age_or_duplicated(
    client, admin_headers, jobs, tmp_path
):
    factory, queue = jobs
    queued = queue()
    worker = Worker(worker_id="worker-alive", heartbeat_path=tmp_path / "hb")
    with factory() as session:
        claimed = claim_job(session, queued["id"], dagster_run_id=worker.worker_id)
        assert claimed is not None
        claimed.updated_at = datetime.now(timezone.utc) - timedelta(days=2)
        session.commit()
    # Ticks of the worker that owns the pull never touch it, however old it
    # looks, and never start a second pull for the same country.
    worker._last_top_up = worker._last_forecast_check = worker.clock()
    for _ in range(2):
        assert worker.tick()["pulls"] == 0
        active = read_job(client, admin_headers, queued["id"])
        assert active["status"] == "running"
        assert active["error_code"] is None
        assert active["completed_at"] is None
        assert queue()["id"] == queued["id"]
    with factory() as session:
        saved = session.get(ClimateIngestionJob, queued["id"])
        assert saved.status == "running"
        assert saved.dagster_run_id == worker.worker_id


def test_queuing_a_pull_needs_data_write(client, tokens):
    assert client.get(ENDPOINT).status_code == 401
    assert client.post(ENDPOINT, json=REQUEST).status_code == 401
    # A planning lead reads data (the job list) but cannot queue a pull.
    assert client.get(ENDPOINT, headers=tokens["india-planner"]).status_code == 200
    refused = client.post(ENDPOINT, json=REQUEST, headers=tokens["india-planner"])
    assert refused.status_code == 403
    assert refused.json()["error"] == "CAPABILITY_NOT_ALLOWED"
