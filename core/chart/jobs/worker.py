"""``chart-worker``: the one background process beside the API.

Every few seconds it

- scores queued prediction requests (several at a time, each on a thread),
- runs the oldest queued climate pull (one at a time: each holds a whole
  country's Copernicus download),
- every six hours queues a pull for any newly published ERA5 month a
  configured place lacks,
- once a day rebuilds the seasonal forecast when C3S has a newer issue,
- once a day reports this installation, unless its operator turned that off
  (docs/telemetry.md).

It is the only runner, so on start-up any pull still marked ``running`` was
interrupted by the previous process and is recorded as failed; the dashboard
then offers a retry. Prediction requests recover through their lease: an
expired lease is requeued by the reservation step. A heartbeat file is
touched on every tick for the container health check.

Run it with ``chart-worker`` (loops) or ``chart-worker --once`` (one tick,
waiting for the work it started; what the tests and the E2E suites use).
"""

from __future__ import annotations

import argparse
import logging
import os
import socket
import threading
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from chart.climate.ingestion_jobs import (
    fail_job,
    queue_recent_month_top_ups,
    reserve_queued_jobs,
    running_jobs,
)
from chart.climate.requests import (
    activate_waiting_prediction_requests,
    reserve_queued_prediction_requests,
)
from chart.shared.db.session import get_session_factory
from chart.telemetry.service import report_url, send_report

from .climate_pull import run_climate_ingestion
from .prediction import run_prediction_request

logger = logging.getLogger(__name__)

#: Countries whose six-month forecast is kept current.
FORECAST_COUNTRIES = ("IN", "KE")
TELEMETRY_EVERY = timedelta(days=1)
#: After a report that could not be sent. On a deploy the worker starts before
#: the API that collects reports is up.
TELEMETRY_RETRY = timedelta(hours=1)
INTERRUPTED = "CLIMATE_PULL_INTERRUPTED"


def _env_seconds(name: str, default: int) -> int:
    return max(1, int(os.getenv(name, str(default))))


class Worker:
    def __init__(
        self,
        *,
        worker_id: str | None = None,
        prediction_slots: int | None = None,
        heartbeat_path: Path | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.worker_id = (
            worker_id or f"worker-{socket.gethostname()}-{uuid.uuid4().hex[:8]}"
        )
        self.prediction_slots = prediction_slots or max(
            1, int(os.getenv("PREDICTION_DISPATCH_LIMIT", "4"))
        )
        self.heartbeat_path = heartbeat_path or Path(
            os.getenv("CHART_WORKER_HEARTBEAT", "/tmp/chart-worker-heartbeat")
        )
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.top_up_every = timedelta(
            seconds=_env_seconds("CLIMATE_TOP_UP_SECONDS", 6 * 3600)
        )
        self.forecast_every = timedelta(
            seconds=_env_seconds("SEASONAL_FORECAST_CHECK_SECONDS", 24 * 3600)
        )
        self._predictions = ThreadPoolExecutor(
            max_workers=self.prediction_slots, thread_name_prefix="prediction"
        )
        self._prediction_futures: set[Future] = set()
        self._ingestion: threading.Thread | None = None
        self._forecast: threading.Thread | None = None
        self._last_top_up: datetime | None = None
        self._last_forecast_check: datetime | None = None
        self._next_telemetry: datetime | None = None

    # -- start-up -----------------------------------------------------------

    def recover_interrupted_pulls(self) -> list[int]:
        """Pulls left ``running`` by a previous process cannot still be running:
        this is the only runner. Record them failed so they can be retried."""
        failed: list[int] = []
        with get_session_factory()() as session:
            for job in running_jobs(session):
                fail_job(session, job.id, error_code=INTERRUPTED)
                failed.append(job.id)
            session.commit()
        if failed:
            logger.warning("Recorded interrupted climate pulls as failed: %s", failed)
        return failed

    # -- one tick -----------------------------------------------------------

    def tick(self) -> dict[str, int]:
        """Dispatch whatever is due. Returns what was started, for logs and tests."""
        started = {"predictions": 0, "pulls": 0, "top_ups": 0, "forecasts": 0}
        started["predictions"] = self._dispatch_predictions()
        started["top_ups"] = self._queue_top_ups()
        started["pulls"] = self._dispatch_pull()
        started["forecasts"] = self._dispatch_forecast()
        self._report_telemetry()
        self._touch_heartbeat()
        return started

    def wait(self, timeout: float | None = None) -> None:
        """Block until the work a tick started has finished (``--once``)."""
        for future in list(self._prediction_futures):
            future.result(timeout=timeout)
        for thread in (self._ingestion, self._forecast):
            if thread is not None:
                thread.join(timeout=timeout)
        self._reap()

    def close(self) -> None:
        self._predictions.shutdown(wait=True)

    # -- predictions --------------------------------------------------------

    def _dispatch_predictions(self) -> int:
        self._reap()
        free = self.prediction_slots - len(self._prediction_futures)
        if free <= 0:
            return 0
        factory = get_session_factory()
        activate_waiting_prediction_requests(session_factory=factory)
        requests = reserve_queued_prediction_requests(
            session_factory=factory, limit=free, owner=self.worker_id
        )
        for request in requests:
            future = self._predictions.submit(self._run_prediction, request)
            self._prediction_futures.add(future)
        return len(requests)

    def _run_prediction(self, request) -> None:
        try:
            run_prediction_request(request, worker_id=self.worker_id)
        except Exception:
            # Already recorded on the request; the log keeps the traceback.
            logger.exception("Prediction request %s failed", request.id)

    def _reap(self) -> None:
        self._prediction_futures = {f for f in self._prediction_futures if not f.done()}
        if self._ingestion is not None and not self._ingestion.is_alive():
            self._ingestion = None
        if self._forecast is not None and not self._forecast.is_alive():
            self._forecast = None

    # -- climate pulls ------------------------------------------------------

    def _queue_top_ups(self) -> int:
        now = self.clock()
        if (
            self._last_top_up is not None
            and now - self._last_top_up < self.top_up_every
        ):
            return 0
        self._last_top_up = now
        with get_session_factory()() as session:
            jobs = queue_recent_month_top_ups(session, today=now.date())
            queued = [(job.country_code, list(job.months or [])) for job in jobs]
            session.commit()
        if queued:
            logger.info("Queued climate top-ups: %s", queued)
        return len(queued)

    def _dispatch_pull(self) -> int:
        self._reap()
        if self._ingestion is not None:
            return 0
        with get_session_factory()() as session:
            jobs = reserve_queued_jobs(session, limit=1)
            pending = [
                (job.id, job.country_code, list(job.months or [])) for job in jobs
            ]
        if not pending:
            return 0
        job_id, country_code, months = pending[0]
        self._ingestion = threading.Thread(
            target=self._run_pull,
            args=(job_id, country_code, months),
            name=f"climate-pull-{job_id}",
            daemon=True,
        )
        self._ingestion.start()
        return 1

    def _run_pull(self, job_id: int, country_code: str, months: list[str]) -> None:
        try:
            run_climate_ingestion(
                job_id, country_code, months, worker_id=self.worker_id
            )
        except Exception:
            logger.exception("Climate pull %s (%s) failed", job_id, country_code)

    # -- seasonal forecast --------------------------------------------------

    def _dispatch_forecast(self) -> int:
        self._reap()
        now = self.clock()
        if self._forecast is not None:
            return 0
        if (
            self._last_forecast_check is not None
            and now - self._last_forecast_check < self.forecast_every
        ):
            return 0
        self._last_forecast_check = now
        from chart.climate.seasonal_forecast import latest_issue, needs_build

        issue = latest_issue()
        missing = [c for c in FORECAST_COUNTRIES if needs_build(c, issue)]
        if not missing:
            logger.info("Seasonal forecasts for %s are current", f"{issue:%Y-%m}")
            return 0
        self._forecast = threading.Thread(
            target=self._build_forecasts,
            args=(issue, missing),
            name=f"seasonal-forecast-{issue:%Y-%m}",
            daemon=True,
        )
        self._forecast.start()
        return len(missing)

    @staticmethod
    def _build_forecasts(issue: date, countries: list[str]) -> None:
        from chart.climate.seasonal_forecast import build

        for country in countries:
            try:
                build(country, issue, log=logger.info)
            except Exception:
                logger.exception("Seasonal forecast build failed for %s", country)

    # -- telemetry ----------------------------------------------------------

    def _report_telemetry(self) -> None:
        now = self.clock()
        if not report_url() or (
            self._next_telemetry is not None and now < self._next_telemetry
        ):
            return
        self._next_telemetry = now + TELEMETRY_RETRY
        with get_session_factory()() as session:
            if send_report(session):
                self._next_telemetry = now + TELEMETRY_EVERY

    # -- health -------------------------------------------------------------

    def _touch_heartbeat(self) -> None:
        try:
            self.heartbeat_path.parent.mkdir(parents=True, exist_ok=True)
            self.heartbeat_path.write_text(self.clock().isoformat())
        except OSError:
            logger.exception("Could not write the worker heartbeat")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CHART background worker")
    parser.add_argument(
        "--once", action="store_true", help="one tick, wait for its work, exit"
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=float(os.getenv("CHART_WORKER_INTERVAL_SECONDS", "5")),
        help="seconds between ticks",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    worker = Worker()
    logger.info("chart-worker %s starting", worker.worker_id)
    worker.recover_interrupted_pulls()
    try:
        if args.once:
            started = worker.tick()
            worker.wait()
            logger.info("tick done: %s", started)
            return 0
        while True:
            try:
                worker.tick()
            except Exception:
                logger.exception("tick failed; retrying after the interval")
            time.sleep(args.interval)
    finally:
        worker.close()


if __name__ == "__main__":
    raise SystemExit(main())
