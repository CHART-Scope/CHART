"""Installation telemetry end to end: a worker reporting to a collecting API.

Two CHART installations on throwaway PostgreSQL databases (``make postgres``,
or ``CHART_E2E_POSTGRES_ADMIN_URL``), migrated by Alembic. The collector is
the real API in its own process; the reporting side is the real worker's
tick over HTTP. Evidence: ``outputs/e2e/core/telemetry.json``.
"""

from __future__ import annotations

from datetime import timedelta
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import uuid

import httpx
import pytest
import sqlalchemy as sa
from sqlalchemy.engine import make_url

from chart.jobs.worker import TELEMETRY_EVERY, Worker

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "outputs/e2e/core/telemetry.json"
ADMIN_URL = os.getenv(
    "CHART_E2E_POSTGRES_ADMIN_URL",
    "postgresql+psycopg://chart:chart@127.0.0.1:5434/postgres",
)


@pytest.fixture
def new_database():
    admin = sa.create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    made = []

    def make() -> tuple[str, sa.Engine]:
        name = f"chart_e2e_telemetry_{uuid.uuid4().hex[:10]}"
        with admin.connect() as connection:
            connection.execute(sa.text(f'CREATE DATABASE "{name}"'))
        url = (
            make_url(ADMIN_URL).set(database=name).render_as_string(hide_password=False)
        )
        engine = sa.create_engine(url)
        made.append((name, engine))
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=ROOT / "core",
            env={**os.environ, "DATABASE_URL": url},
            check=True,
            capture_output=True,
        )
        return url, engine

    yield make
    for name, engine in made:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(sa.text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture
def serve(tmp_path):
    processes = []

    def start(url: str, **env: str) -> str:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        log = (tmp_path / f"api-{port}.log").open("w")
        processes.append(
            subprocess.Popen(
                [sys.executable, "-m", "chart"],
                cwd=ROOT / "core",
                env={**os.environ, "DATABASE_URL": url, "PORT": str(port), **env},
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        )
        base = f"http://127.0.0.1:{port}"
        for _ in range(120):
            try:
                httpx.get(f"{base}/live").raise_for_status()
                return base
            except httpx.HTTPError:
                time.sleep(0.5)
        raise AssertionError(Path(log.name).read_text())

    yield start
    for process in processes:
        process.terminate()
        process.wait(timeout=20)


def _worker(tmp_path) -> Worker:
    worker = Worker(worker_id="telemetry", heartbeat_path=tmp_path / "heartbeat")
    # Climate top-ups and forecasts are not under test and would use the network.
    worker.top_up_every = worker.forecast_every = TELEMETRY_EVERY * 1000
    worker._last_top_up = worker._last_forecast_check = worker.clock()
    return worker


def _rows(engine: sa.Engine) -> list[dict]:
    with engine.connect() as connection:
        found = connection.execute(sa.text("SELECT * FROM telemetry_installation"))
        return [dict(row) for row in found.mappings()]


def _installation_id(engine: sa.Engine) -> str | None:
    with engine.connect() as connection:
        return connection.scalar(sa.text("SELECT installation_id FROM setup_state"))


def test_a_reporting_installation_is_counted_once(
    new_database, serve, tmp_path, monkeypatch
):
    central_url, central = new_database()
    local_url, local = new_database()
    base = serve(central_url, CHART_TELEMETRY_COLLECT="true")
    monkeypatch.setenv("DATABASE_URL", local_url)
    with local.begin() as connection:
        connection.execute(sa.text("DELETE FROM setup_state"))
        connection.execute(
            sa.text(
                "INSERT INTO setup_state (id, completed, phase,"
                " collaborating_sector_ids, selected_hazards)"
                " VALUES ('default', false, 'uninitialized', '[]', '[]')"
            )
        )

    # Unset or emptied by the operator: sends nothing and makes no id.
    monkeypatch.delenv("CHART_TELEMETRY_URL", raising=False)
    with local.begin() as connection:
        connection.execute(sa.text("UPDATE setup_state SET completed = true"))
    _worker(tmp_path).tick()
    monkeypatch.setenv("CHART_TELEMETRY_URL", "")
    _worker(tmp_path).tick()
    assert _rows(central) == [] and _installation_id(local) is None

    # On, but not set up yet: still nothing.
    monkeypatch.setenv("CHART_TELEMETRY_URL", f"{base}/telemetry/installations")
    with local.begin() as connection:
        connection.execute(sa.text("UPDATE setup_state SET completed = false"))
    _worker(tmp_path).tick()
    assert _rows(central) == [] and _installation_id(local) is None

    with local.begin() as connection:
        connection.execute(sa.text("UPDATE setup_state SET completed = true"))
    worker = _worker(tmp_path)
    worker.tick()
    (first,) = _rows(central)
    assert first["id"] == _installation_id(local)
    assert set(first) == {
        "id",
        "version",
        "schema_revision",
        "first_seen_at",
        "last_seen_at",
    }
    with local.connect() as connection:
        head = connection.scalar(sa.text("SELECT version_num FROM alembic_version"))
    assert first["schema_revision"] == head

    # The next tick is within the day; a restarted worker reports again, and
    # both leave one row.
    worker.tick()
    assert _rows(central) == [first]
    _worker(tmp_path).tick()
    (second,) = _rows(central)
    assert second["first_seen_at"] == first["first_seen_at"]
    assert second["last_seen_at"] > first["last_seen_at"]

    # Another installation, silent for two months, is known but not active;
    # one silent for over a year goes at the next report.
    with central.begin() as connection:
        for id_, days in (("two-months", 60), ("over-a-year", 366)):
            connection.execute(
                sa.text(
                    "INSERT INTO telemetry_installation VALUES (:id, '0.1.0', 'x',"
                    " now() - make_interval(days => :d),"
                    " now() - make_interval(days => :d))"
                ),
                {"id": id_, "d": days},
            )
    _worker(tmp_path).tick()
    summary = httpx.get(f"{base}/telemetry/summary").json()
    assert summary == {
        "known": 2,
        "active_last_30_days": 1,
        "active_by_version": {first["version"]: 1},
    }

    # Anything beyond the three fields is refused and not kept.
    report = {
        "installation_id": str(uuid.uuid4()),
        "version": "0.1.0",
        "schema_revision": head,
    }
    for bad in (
        {**report, "email": "someone@example.org"},
        {**report, "installation_id": "ministry-of-health"},
        {**report, "version": "x" * 33},
    ):
        response = httpx.post(f"{base}/telemetry/installations", json=bad)
        assert response.status_code == 422
    assert len(_rows(central)) == 2

    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(
        json.dumps({"stored": first, "summary": summary}, indent=2, default=str) + "\n"
    )


def test_a_server_that_does_not_collect_refuses_and_the_worker_carries_on(
    new_database, serve, tmp_path, monkeypatch, caplog
):
    url, engine = new_database()
    monkeypatch.delenv("CHART_TELEMETRY_COLLECT", raising=False)
    base = serve(url)
    assert httpx.get(f"{base}/telemetry/summary").status_code == 404

    with engine.begin() as connection:
        connection.execute(sa.text("DELETE FROM setup_state"))
        connection.execute(
            sa.text(
                "INSERT INTO setup_state (id, completed, phase,"
                " collaborating_sector_ids, selected_hazards)"
                " VALUES ('default', true, 'ready', '[]', '[]')"
            )
        )
    monkeypatch.setenv("DATABASE_URL", url)
    for target in (
        f"{base}/telemetry/installations",  # answers 404
        "http://127.0.0.1:1/unreachable",
        "not a url",
    ):
        monkeypatch.setenv("CHART_TELEMETRY_URL", target)
        caplog.clear()
        worker = _worker(tmp_path)
        worker.tick()
        assert "Telemetry report not sent" in caplog.text
        assert (tmp_path / "heartbeat").exists()
        (tmp_path / "heartbeat").unlink()
    assert _rows(engine) == []


def test_a_deployment_reports_unless_its_operator_empties_the_address(tmp_path):
    required = (
        "PUBLIC_ORIGIN=http://example.test\nPOSTGRES_PASSWORD=x\n"
        "KEYCLOAK_ADMIN_PASSWORD=x\nCHART_BOOTSTRAP_TOKEN=x\n"
        "MODEL_CONTROL_TOKEN=x\nSMTP_HOST=x\nSMTP_FROM=x@example.test\n"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("CHART_")}

    def worker_address(extra: str) -> str:
        env_file = tmp_path / ".env.prod"
        env_file.write_text(required + extra)
        config = subprocess.run(
            ["docker", "compose", "--env-file", str(env_file)]
            + ["-f", str(ROOT / "infra/aws/docker-compose.yml")]
            + ["config", "--format", "json"],
            env=env,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        services = json.loads(config)["services"]
        assert services["chart-core"]["environment"]["CHART_TELEMETRY_COLLECT"] == (
            "false"
        )
        return services["chart-worker"]["environment"]["CHART_TELEMETRY_URL"]

    assert worker_address("") == (
        "https://chartforclimateaction.org/chart-core/telemetry/installations"
    )
    assert worker_address("CHART_TELEMETRY_URL=\n") == ""


def test_a_failed_report_is_retried_within_the_hour(
    new_database, serve, tmp_path, monkeypatch
):
    """On a deploy the worker starts before the collector answers."""
    central_url, central = new_database()
    local_url, local = new_database()
    base = serve(central_url, CHART_TELEMETRY_COLLECT="true")
    monkeypatch.setenv("DATABASE_URL", local_url)
    with local.begin() as connection:
        connection.execute(sa.text("DELETE FROM setup_state"))
        connection.execute(
            sa.text(
                "INSERT INTO setup_state (id, completed, phase,"
                " collaborating_sector_ids, selected_hazards)"
                " VALUES ('default', true, 'ready', '[]', '[]')"
            )
        )
    worker = _worker(tmp_path)
    start = worker.clock()

    def tick_after(minutes: int) -> int:
        worker.clock = lambda: start + timedelta(minutes=minutes)
        worker.tick()
        return len(_rows(central))

    monkeypatch.setenv("CHART_TELEMETRY_URL", "http://127.0.0.1:1/not-up-yet")
    assert tick_after(0) == 0
    monkeypatch.setenv("CHART_TELEMETRY_URL", f"{base}/telemetry/installations")
    assert tick_after(59) == 0
    assert tick_after(61) == 1
    (first,) = _rows(central)
    # Once it has been received, the next one is a day later.
    tick_after(61 + 23 * 60)
    assert _rows(central) == [first]
    tick_after(61 + 25 * 60)
    assert _rows(central)[0]["last_seen_at"] > first["last_seen_at"]
