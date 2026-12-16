"""Score one queued prediction request: claim it, make sure its climate
inputs are stored, run the model, record the result or the failure.

Two phases because they fail for unrelated reasons on unrelated timescales:
preparing inputs may wait minutes on a provider, scoring is a local call.
A failure in either marks the request failed with the error code, so a
request is never left ``running`` behind a crashed step. Ownership is a
lease; a heartbeat keeps it alive while a download blocks.
"""

from __future__ import annotations

import logging
import os
import threading
from contextlib import contextmanager
from datetime import date, datetime, timezone
from typing import Callable

from chart.climate.requests import (
    QueuedPredictionRequest,
    claim_prediction_request,
    complete_prediction_request,
    fail_prediction_request,
    heartbeat_prediction_request,
    prepare_prediction_input,
    set_prediction_request_stage,
)
from chart.climate.service import ClimateServiceError

from .climate_inputs import _prepare_required_climate

logger = logging.getLogger(__name__)
Log = Callable[..., None]

#: Only a genuinely absent observation is worth another pass. Anything else
#: means ingestion itself is broken, and retrying would repeat the failure.
REFRESHABLE_ERRORS = {
    "CLIMATE_DATA_NOT_READY",
    "CLIMATE_DAILY_DATA_NOT_READY",
    "CLIMATE_WINDOW_GRAIN_MISMATCH",
    "CLIMATE_SAMPLE_NOT_LIVE",
    "CLIMATE_DATA_STALE",
}
#: Monthly selection cannot see a gap in the daily series a daily model
#: reads, so these pull the whole window again rather than "nothing missing".
FULL_WINDOW_ERRORS = {"CLIMATE_WINDOW_GRAIN_MISMATCH", "CLIMATE_DAILY_DATA_NOT_READY"}


def _lease_token(request: QueuedPredictionRequest) -> str:
    """A queued request always carries its lease; without one it is not ours."""
    if not request.lease_token:
        raise ClimateServiceError("PREDICTION_LEASE_LOST", 409)
    return request.lease_token


def _source_as_of(request: QueuedPredictionRequest) -> datetime:
    value = request.source_as_of
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


@contextmanager
def _failing_the_request_on_error(request: QueuedPredictionRequest):
    """Mark the request failed if the body raises, then re-raise."""
    try:
        yield
    except Exception as error:
        fail_prediction_request(
            request.id,
            error_code=getattr(error, "code", type(error).__name__),
            lease_token=request.lease_token,
        )
        raise


@contextmanager
def _prediction_lease_heartbeat(log: Log, request_id: int, lease_token: str):
    """Keep ownership alive while a provider download blocks the worker."""

    stop = threading.Event()
    interval_seconds = max(5, int(os.getenv("PREDICTION_HEARTBEAT_SECONDS", "60")))

    def maintain_lease() -> None:
        while not stop.wait(interval_seconds):
            try:
                if not heartbeat_prediction_request(
                    request_id, lease_token=lease_token
                ):
                    logger.error(
                        "Prediction request %s lost its lease during processing",
                        request_id,
                    )
                    return
            except Exception:
                # The foreground ownership checks stay authoritative; a
                # transient database outage here must not kill the download.
                logger.exception(
                    "Could not heartbeat prediction request %s", request_id
                )

    thread = threading.Thread(
        target=maintain_lease, name=f"prediction-lease-{request_id}", daemon=True
    )
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=2)


def ensure_climate_inputs(
    request: QueuedPredictionRequest,
    *,
    worker_id: str,
    use_fixture: bool,
    log: Log = logger.info,
) -> bool:
    """Everything up to, and not including, the model.

    Returns whether the request is ours to score. A request already claimed
    elsewhere is not an error; it simply is not ours.
    """
    source_as_of = _source_as_of(request)
    lease_token = _lease_token(request)
    if not claim_prediction_request(
        request.id, dagster_run_id=worker_id, lease_token=lease_token
    ):
        log("Request %s is already claimed or completed", request.id)
        return False

    with _failing_the_request_on_error(request):
        with _prediction_lease_heartbeat(log, request.id, lease_token):
            refresh_attempts = 0
            while True:
                try:
                    prepare_prediction_input(
                        request.id,
                        live=not use_fixture,
                        now=source_as_of,
                        lease_token=lease_token,
                    )
                    break
                except ClimateServiceError as error:
                    if error.code not in REFRESHABLE_ERRORS or refresh_attempts >= 2:
                        raise
                    refresh_attempts += 1
                    log(
                        "Request %s needs observations (%s); ingesting, attempt %d",
                        request.id,
                        error.code,
                        refresh_attempts,
                    )
                    _prepare_required_climate(
                        log,
                        admin_unit_id=request.admin_unit_id,
                        planning_date=request.planning_date,
                        source_as_of=source_as_of,
                        use_fixture=use_fixture,
                        force_full_window=error.code in FULL_WINDOW_ERRORS,
                        projection_scenario=request.projection_scenario,
                        projection_period=request.projection_period,
                    )
                    if not heartbeat_prediction_request(
                        request.id, lease_token=lease_token
                    ):
                        raise ClimateServiceError("PREDICTION_LEASE_LOST", 409)
    log("Climate inputs ready for request %s", request.id)
    return True


def score_prediction(
    request: QueuedPredictionRequest, *, log: Log = logger.info
) -> None:
    """Run the model on the persisted inputs and store the prediction."""
    with _failing_the_request_on_error(request):
        lease_token = _lease_token(request)
        # A heartbeat proves the lease is still ours and extends it, without
        # resetting the stage the way re-claiming would. Inside the wrapper so
        # a lost lease is recorded as a failure rather than left `running`.
        if not heartbeat_prediction_request(request.id, lease_token=lease_token):
            raise ClimateServiceError("PREDICTION_LEASE_LOST", 409)
        with _prediction_lease_heartbeat(log, request.id, lease_token):
            set_prediction_request_stage(
                request.id, "predicting", lease_token=lease_token
            )
            prediction = complete_prediction_request(
                request.id, lease_token=lease_token
            )
            log(
                "Completed request %s with odds ratio %s",
                request.id,
                prediction.prediction.odds_ratio,
            )


def run_prediction_request(
    request: QueuedPredictionRequest,
    *,
    worker_id: str,
    use_fixture: bool | None = None,
    log: Log = logger.info,
) -> bool:
    """Both phases for one request. Returns whether this worker scored it."""
    if use_fixture is None:
        use_fixture = (
            os.getenv("CLIMATE_USE_FIXTURE", os.getenv("ERA5_USE_FIXTURE", "0")) == "1"
        )
    if not ensure_climate_inputs(
        request, worker_id=worker_id, use_fixture=use_fixture, log=log
    ):
        return False
    score_prediction(request, log=log)
    return True


def planning_date_of(value: str | date) -> date:
    return value if isinstance(value, date) else date.fromisoformat(value)
