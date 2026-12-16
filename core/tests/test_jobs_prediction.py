"""The worker's prediction path: inputs are persisted before the model runs,
missing observations are pulled and revalidated, failures are recorded on
the request, and a request another worker owns is never scored twice."""

from __future__ import annotations

from datetime import date, datetime, timezone
from unittest.mock import call, patch

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from chart.climate.requests import QueuedPredictionRequest
from chart.climate.service import ClimateServiceError
from chart.jobs.climate_inputs import (
    _load_fixture,
    _load_projection,
    _prepare_required_climate,
)
from chart.jobs.prediction import run_prediction_request
from chart.shared.db.base import Base
from chart.shared.db.models import AdminUnit, ClimateRun, Geography

P = "chart.jobs.prediction"
C = "chart.jobs.climate_inputs"


def _request(use_fixture_source_as_of: datetime | None = None, **overrides):
    values = dict(
        id=42,
        geography_id="geo-in-madhya-pradesh",
        admin_unit_id=7,
        planning_date=date(2026, 10, 1),
        source_as_of=use_fixture_source_as_of
        or datetime(2026, 7, 22, tzinfo=timezone.utc),
        attempt_count=1,
        lease_token="test-lease-token",
    )
    values.update(overrides)
    return QueuedPredictionRequest(**values)


class Prediction:
    class prediction:
        odds_ratio = 1.12


@pytest.fixture(autouse=True)
def prediction_heartbeat_succeeds():
    with patch(f"{P}.heartbeat_prediction_request", return_value=True):
        yield


def _log(*_args):
    return None


def test_projection_source_failure_is_explicit_and_never_falls_back() -> None:
    with (
        patch(
            f"{C}.prepare_projection_records",
            side_effect=ConnectionError("repository offline"),
        ),
        pytest.raises(ClimateServiceError) as captured,
    ):
        _load_projection(
            _log,
            {
                "id": 1,
                "code": "madhya-pradesh",
                "name": "Madhya Pradesh",
                "level": "state",
                "bbox": (26.87, 74.02, 21.08, 82.82),
                "geometry": {},
                "boundary_version": "test-v1",
            },
            [date(2040, 3, 1), date(2040, 4, 1), date(2040, 5, 1)],
            "ssp370",
            "2031-2040",
            None,
        )
    assert captured.value.code == "CLIMATE_PROJECTION_SOURCE_UNAVAILABLE"


def test_worker_never_calls_model_before_input_is_persisted() -> None:
    events = []

    def prepared(*_args, **_kwargs):
        events.append("input")
        return 9

    def completed(*_args, **_kwargs):
        events.append("model")
        return Prediction()

    with (
        patch(f"{P}.claim_prediction_request", return_value=True),
        patch(f"{P}.prepare_prediction_input", side_effect=prepared),
        patch(f"{P}.complete_prediction_request", side_effect=completed),
        patch(f"{P}.set_prediction_request_stage"),
        patch(f"{P}._prepare_required_climate") as climate_pull,
        patch(f"{P}.fail_prediction_request"),
    ):
        assert run_prediction_request(_request(), worker_id="w", use_fixture=True)
    assert events == ["input", "model"]
    climate_pull.assert_not_called()


def test_worker_pulls_data_then_revalidates_before_model() -> None:
    with (
        patch(f"{P}.claim_prediction_request", return_value=True),
        patch(
            f"{P}.prepare_prediction_input",
            side_effect=[ClimateServiceError("CLIMATE_DATA_NOT_READY", 409), 9],
        ) as prepare,
        patch(f"{P}._prepare_required_climate", return_value={"new_runs": 1}) as pull,
        patch(f"{P}.complete_prediction_request", return_value=Prediction()),
        patch(f"{P}.set_prediction_request_stage"),
        patch(f"{P}.fail_prediction_request"),
    ):
        assert run_prediction_request(_request(), worker_id="w", use_fixture=True)
    assert prepare.call_count == 2
    pull.assert_called_once()
    assert pull.call_args.kwargs["source_as_of"].date() == date(2026, 7, 22)
    assert pull.call_args.kwargs["planning_date"] == date(2026, 10, 1)


def test_worker_can_refresh_a_sample_found_after_missing_months() -> None:
    with (
        patch(f"{P}.claim_prediction_request", return_value=True),
        patch(
            f"{P}.prepare_prediction_input",
            side_effect=[
                ClimateServiceError("CLIMATE_DATA_NOT_READY", 409),
                ClimateServiceError("CLIMATE_SAMPLE_NOT_LIVE", 409),
                9,
            ],
        ) as prepare,
        patch(f"{P}._prepare_required_climate", return_value={"new_runs": 1}) as pull,
        patch(f"{P}.complete_prediction_request", return_value=Prediction()),
        patch(f"{P}.set_prediction_request_stage"),
        patch(f"{P}.fail_prediction_request"),
    ):
        assert run_prediction_request(_request(), worker_id="w", use_fixture=True)
    assert prepare.call_count == 3
    assert pull.call_count == 2


@pytest.mark.parametrize(
    "code",
    # A daily gap is invisible to monthly selection, which would otherwise
    # report nothing to pull and fail the under-five request after retries.
    ["CLIMATE_WINDOW_GRAIN_MISMATCH", "CLIMATE_DAILY_DATA_NOT_READY"],
)
def test_worker_refreshes_all_three_months_when_the_window_is_incomplete(code) -> None:
    with (
        patch(f"{P}.claim_prediction_request", return_value=True),
        patch(
            f"{P}.prepare_prediction_input",
            side_effect=[ClimateServiceError(code, 409), 9],
        ),
        patch(f"{P}._prepare_required_climate", return_value={"new_runs": 1}) as pull,
        patch(f"{P}.complete_prediction_request", return_value=Prediction()),
        patch(f"{P}.set_prediction_request_stage"),
        patch(f"{P}.fail_prediction_request"),
    ):
        assert run_prediction_request(_request(), worker_id="w", use_fixture=True)
    assert pull.call_args.kwargs["force_full_window"] is True


def test_worker_carries_the_explicit_long_term_choice() -> None:
    request = _request(
        id=43,
        planning_date=date(2040, 5, 1),
        planning_target="long_term_hot_season",
        projection_scenario="ssp126",
        projection_period="2031-2040",
    )
    with (
        patch(f"{P}.claim_prediction_request", return_value=True),
        patch(
            f"{P}.prepare_prediction_input",
            side_effect=[ClimateServiceError("CLIMATE_DATA_NOT_READY", 409), 9],
        ),
        patch(f"{P}._prepare_required_climate", return_value={"new_runs": 1}) as pull,
        patch(f"{P}.complete_prediction_request", return_value=Prediction()),
        patch(f"{P}.set_prediction_request_stage"),
        patch(f"{P}.fail_prediction_request"),
    ):
        assert run_prediction_request(request, worker_id="w", use_fixture=False)
    assert pull.call_args.kwargs["projection_scenario"] == "ssp126"
    assert pull.call_args.kwargs["projection_period"] == "2031-2040"
    assert pull.call_args.kwargs["use_fixture"] is False


def test_worker_records_source_failure() -> None:
    with (
        patch(f"{P}.claim_prediction_request", return_value=True),
        patch(
            f"{P}.prepare_prediction_input",
            side_effect=ClimateServiceError("CLIMATE_DATA_NOT_READY", 409),
        ),
        patch(
            f"{P}._prepare_required_climate",
            side_effect=ClimateServiceError("CLIMATE_INGEST_NOT_CONFIGURED", 503),
        ),
        patch(f"{P}.fail_prediction_request") as failed,
        pytest.raises(ClimateServiceError),
    ):
        run_prediction_request(_request(), worker_id="w", use_fixture=False)
    assert failed.call_args == call(
        42,
        error_code="CLIMATE_INGEST_NOT_CONFIGURED",
        lease_token="test-lease-token",
    )


def test_scoring_is_skipped_when_the_request_belongs_to_another_worker() -> None:
    """A request claimed elsewhere must not be scored twice, and not being
    ours is not a failure: the worker that owns it is still working on it."""
    with (
        patch(f"{P}.claim_prediction_request", return_value=False),
        patch(f"{P}.prepare_prediction_input") as prepare,
        patch(f"{P}.complete_prediction_request") as model,
        patch(f"{P}.set_prediction_request_stage"),
        patch(f"{P}.fail_prediction_request") as failed,
    ):
        assert (
            run_prediction_request(_request(), worker_id="w", use_fixture=True) is False
        )
    prepare.assert_not_called()
    model.assert_not_called()
    failed.assert_not_called()


def test_a_scoring_failure_is_recorded_after_the_inputs_were_persisted() -> None:
    """Climate ingestion can take minutes; scoring is a local call. When
    scoring fails, the inputs step has already committed its work, and the
    request is marked failed with the model's error rather than left running."""
    with (
        patch(f"{P}.claim_prediction_request", return_value=True),
        patch(f"{P}.prepare_prediction_input", return_value=9) as prepare,
        patch(
            f"{P}.complete_prediction_request",
            side_effect=ClimateServiceError("MODEL_RUNTIME_UNAVAILABLE", 503),
        ),
        patch(f"{P}.set_prediction_request_stage"),
        patch(f"{P}.fail_prediction_request") as failed,
        pytest.raises(ClimateServiceError),
    ):
        run_prediction_request(_request(), worker_id="w", use_fixture=True)
    prepare.assert_called_once()
    assert failed.call_args.kwargs["error_code"] == "MODEL_RUNTIME_UNAVAILABLE"


def test_fixture_keeps_future_sample_rows_out_of_era5(tmp_path, monkeypatch) -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with session_factory() as session:
        geography = Geography(
            slug="madhya-pradesh", country="India", name="Madhya Pradesh"
        )
        session.add(geography)
        session.flush()
        admin_unit = AdminUnit(
            geography_id=geography.id,
            level="state",
            code="madhya-pradesh",
            name="Madhya Pradesh",
            boundary_version="test-boundary-v1",
        )
        session.add(admin_unit)
        session.commit()
        place_id = admin_unit.id

    monkeypatch.setenv("CLIMATE_OUTPUT_DIR", str(tmp_path))
    run_ids = _load_fixture(
        _log,
        {
            "id": place_id,
            "code": "madhya-pradesh",
            "level": "state",
            "boundary_version": "test-boundary-v1",
        },
        date(2026, 8, 1),
        [date(2026, 8, 1), date(2026, 6, 1)],
        datetime(2026, 7, 22, tzinfo=timezone.utc),
        session_factory,
    )

    with session_factory() as session:
        runs = session.scalars(
            select(ClimateRun).where(ClimateRun.id.in_(run_ids))
        ).all()
        classes = {
            run.source_class: {row.period_month for row in run.district_climate}
            for run in runs
        }

    assert classes == {"observed": {date(2026, 6, 1)}, "seasonal": {date(2026, 8, 1)}}


def test_live_refresh_includes_sample_rows_alongside_missing_rows() -> None:
    class SampleRun:
        class data_label:
            value = "sample"

        quality_status = "sample"
        fresh_until = None

    sample_row = (object(), SampleRun(), object(), object())

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def get(self, _model, _id):
            return object()

    selected = [
        (date(2026, 8, 1), None),
        (date(2026, 7, 1), None),
        (date(2026, 6, 1), sample_row),
    ]
    with (
        patch(f"{C}.get_session_factory", return_value=lambda: FakeSession()),
        patch(f"{C}.select_input_months", return_value=selected),
        patch(
            f"{C}._place_snapshot",
            return_value={"id": 7, "code": "madhya-pradesh", "boundary_version": "v1"},
        ),
        patch(
            f"{C}.run_single_flight_ingestion",
            side_effect=lambda _identity, loader, **_kwargs: loader(),
        ),
        patch(f"{C}._load_observed", return_value=21) as observed,
        patch(f"{C}._load_seasonal", return_value=22) as seasonal,
    ):
        metadata = _prepare_required_climate(
            _log,
            admin_unit_id=7,
            planning_date=date(2026, 8, 1),
            source_as_of=datetime(2026, 7, 22, tzinfo=timezone.utc),
            use_fixture=False,
        )

    observed.assert_called_once()
    assert observed.call_args.args[2] == [date(2026, 6, 1)]
    seasonal.assert_called_once()
    assert seasonal.call_args.args[2] == [date(2026, 8, 1), date(2026, 7, 1)]
    assert metadata["new_runs"] == 2
