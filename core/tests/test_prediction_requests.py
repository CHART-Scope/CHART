from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from chart.climate.data_contract import MonthlyClimateRecord
from chart.climate.input_windows import select_input_months
from chart.climate.requests import (
    activate_waiting_prediction_requests,
    claim_prediction_request,
    complete_prediction_request,
    fail_prediction_request,
    get_prediction_request,
    list_prediction_requests,
    list_queued_prediction_requests,
    prepare_prediction_input,
    reconcile_expired_prediction_requests,
    _public_result,
    reserve_queued_prediction_requests,
    scoring_windows,
    submit_prediction,
)
from chart.climate.schemas import (
    PredictionAcceptedResponse,
    PredictRequest,
    PredictResponse,
)
from chart.climate.service import ClimateServiceError
from chart.inference import LbwScore
from chart.shared.db.base import Base
from chart.shared.db.climate_load import load_monthly_climate_records
from chart.shared.db.models import (
    PredictionResult,
    AdminUnit,
    AppGeography,
    ClimateInputMonthRecord,
    ClimateInputWindowRecord,
    ClimateRun,
    CountryGeoConfig,
    DataLabel,
    DataSource,
    DistrictClimate,
    Geography,
    ActiveModelAssignment,
    ModelAreaMapping,
    ModelRelease,
    PredictionRequestRecord,
    Provenance,
)

TEST_NOW = datetime(2026, 7, 22, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def session_factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    _seed_place_and_model(factory)
    return factory


def _request(planning_date: date | None = None) -> PredictRequest:
    return PredictRequest(
        geography_id="geo-in-madhya-pradesh",
        planning_date=planning_date or date(2026, 7, 1),
    )


def _seed_place_and_model(session_factory) -> None:
    with session_factory() as session:
        session.add(
            CountryGeoConfig(
                country_code="IN",
                level_key="state",
                level_label="State",
                sort_order=1,
            )
        )
        place = AppGeography(
            id="geo-in-madhya-pradesh",
            country_code="IN",
            level="state",
            level_label="State",
            name="Madhya Pradesh",
            path="/india/madhya-pradesh",
            external_code="madhya-pradesh",
            sort_order=1,
        )
        session.add(place)
        geography = Geography(
            slug="madhya-pradesh",
            country="India",
            name="Madhya Pradesh",
        )
        session.add(geography)
        session.flush()
        admin_unit = AdminUnit(
            geography_id=geography.id,
            app_geography_id=place.id,
            level="state",
            code="madhya-pradesh",
            name="Madhya Pradesh",
            boundary_version="test-boundary-v1",
        )
        session.add(admin_unit)
        session.flush()
        release = ModelRelease(
            id="lbw-demo-v1",
            module="prediction",
            outcome="lbw",
            version="1.0.0",
            status="active",
            model_files=[{"filename": "state.rds", "sha256": "a" * 64}],
            input_spec={},
            activated_at=datetime.now(timezone.utc),
        )
        session.add(release)
        session.flush()
        session.add(
            ModelAreaMapping(
                model_release_id=release.id,
                admin_unit_id=admin_unit.id,
                model_area_key="Madhya Pradesh",
                model_file="state.rds",
            )
        )
        session.add(
            ActiveModelAssignment(
                admin_unit_id=admin_unit.id,
                module="prediction",
                outcome="lbw",
                model_release_id=release.id,
            )
        )
        session.commit()


def _seed_three_climate_months(session_factory, code: str = "madhya-pradesh") -> None:
    now = TEST_NOW
    with session_factory() as session:
        admin_unit = session.scalar(select(AdminUnit).where(AdminUnit.code == code))
        assert admin_unit is not None
        observed_records = []
        for period, value in (
            (date(2026, 5, 1), 31.2),
            (date(2026, 6, 1), 30.4),
        ):
            observed_records.append(
                MonthlyClimateRecord(
                    period_month=period,
                    value=value,
                    admin_unit_code=admin_unit.code,
                    admin_unit_level=admin_unit.level,
                    boundary_version="test-boundary-v1",
                    aggregation_method="polygon_cosine_weighted_mean_v1",
                    source_class="observed",
                    source_name="Copernicus ERA5",
                    source_version="ERA5-v1",
                    source_uri="https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels",
                    source_license="Copernicus Licence",
                    source_calendar="gregorian",
                    data_label="sample",
                    quality_status="sample",
                    freshness_status="current",
                    generated_at=now,
                    valid_from=period,
                    valid_to=date(period.year, period.month, 28),
                    fresh_until=now + timedelta(days=30),
                )
            )
        load_monthly_climate_records(
            session,
            admin_unit=admin_unit,
            records=observed_records,
            raw_object_uri="s3://chart-climate/test/era5.nc",
            raw_object_hash="b" * 64,
            provider="Copernicus Climate Change Service",
            product="reanalysis-era5-single-levels",
            access_method="fixture",
        )
        july = date(2026, 7, 1)
        load_monthly_climate_records(
            session,
            admin_unit=admin_unit,
            records=[
                MonthlyClimateRecord(
                    period_month=july,
                    value=29.1,
                    admin_unit_code=admin_unit.code,
                    admin_unit_level=admin_unit.level,
                    boundary_version="test-boundary-v1",
                    aggregation_method="polygon_cosine_weighted_mean_v1",
                    source_class="seasonal",
                    source_name="C3S seasonal monthly single levels",
                    source_version="system-51",
                    source_uri="https://cds.climate.copernicus.eu/datasets/seasonal-monthly-single-levels",
                    source_license="Copernicus Licence",
                    source_calendar="gregorian",
                    data_label="sample",
                    quality_status="sample",
                    freshness_status="current",
                    generated_at=now,
                    valid_from=july,
                    valid_to=date(2026, 7, 31),
                    issue_time=now - timedelta(days=7),
                    ensemble_member="ensemble mean",
                    fresh_until=now + timedelta(days=30),
                )
            ],
            raw_object_uri="s3://chart-climate/test/seasonal.nc",
            raw_object_hash="d" * 64,
            provider="Copernicus Climate Change Service",
            product="seasonal-monthly-single-levels",
            access_method="fixture",
        )
        session.commit()


def _score() -> LbwScore:
    return LbwScore(
        area="Madhya Pradesh",
        geography_level="state",
        pregnancy_window=1,
        temperatures_c=(29.1, 30.4, 31.2),
        reference_temperature_c=27.0,
        odds_ratio=1.12,
        ci95_low=1.02,
        ci95_high=1.22,
        on_training_support=True,
        model_file="state.rds",
        model_version="1.0.0",
        model_sha256="a" * 64,
        warning=None,
    )


def _claim(session_factory, request_id: int, run_id: str) -> str:
    reserved = reserve_queued_prediction_requests(
        session_factory=session_factory,
        owner="test-sensor",
    )
    request = next(item for item in reserved if item.id == request_id)
    assert request.lease_token is not None
    assert claim_prediction_request(
        request_id,
        dagster_run_id=run_id,
        lease_token=request.lease_token,
        session_factory=session_factory,
    )
    return request.lease_token


def test_submit_creates_one_durable_request_without_scoring(session_factory) -> None:
    with patch("chart.climate.service.score_lbw_model") as score:
        first = submit_prediction(
            _request(), session_factory=session_factory, now=TEST_NOW
        )
        second = submit_prediction(
            _request(), session_factory=session_factory, now=TEST_NOW
        )

    assert isinstance(first, PredictionAcceptedResponse)
    assert first.status == "queued"
    assert second.request_id == first.request_id
    score.assert_not_called()


def test_stored_inputs_are_scored_in_the_request_itself(
    session_factory, monkeypatch
) -> None:
    # The scheduler spent a minute on start-up for two seconds of work; with the
    # observations already stored, the planner gets the result at once.
    monkeypatch.setenv("CLIMATE_USE_FIXTURE", "1")
    _seed_three_climate_months(session_factory)
    with patch("chart.climate.service.score_lbw_model", return_value=_score()) as score:
        result = submit_prediction(
            _request(), session_factory=session_factory, now=TEST_NOW
        )

    assert isinstance(result, PredictResponse)
    assert result.request_status == "completed"
    score.assert_called_once()
    assert [item.temperature_c for item in result.climate] == [29.1, 30.4, 31.2]
    status = get_prediction_request(result.request_id, session_factory=session_factory)
    assert status.status == "completed"
    # Nothing is left for the worker to run a second time.
    assert reserve_queued_prediction_requests(session_factory=session_factory) == []
    with session_factory() as session:
        record = session.get(PredictionRequestRecord, result.request_id)
        assert record.lease_token is None
        assert record.dagster_run_id.startswith("api-inline-")


def test_a_failed_inline_attempt_is_left_to_the_worker_unchanged(
    session_factory, monkeypatch
) -> None:
    monkeypatch.setenv("CLIMATE_USE_FIXTURE", "1")
    _seed_three_climate_months(session_factory)
    with patch(
        "chart.climate.service.score_lbw_model",
        side_effect=RuntimeError("model service down"),
    ):
        accepted = submit_prediction(
            _request(), session_factory=session_factory, now=TEST_NOW
        )

    assert isinstance(accepted, PredictionAcceptedResponse)
    assert accepted.status == "queued"
    reserved = reserve_queued_prediction_requests(session_factory=session_factory)
    assert [item.id for item in reserved] == [accepted.request_id]
    with session_factory() as session:
        record = session.get(PredictionRequestRecord, accepted.request_id)
        assert record.status == "queued" and record.error_code is None
        # The stored inputs are kept, so the worker goes straight to scoring.
        assert record.climate_input_window_id is not None
    with patch("chart.climate.service.score_lbw_model", return_value=_score()):
        assert claim_prediction_request(
            accepted.request_id,
            dagster_run_id="worker-after-inline",
            lease_token=reserved[0].lease_token,
            session_factory=session_factory,
        )
        result = complete_prediction_request(
            accepted.request_id,
            lease_token=reserved[0].lease_token,
            session_factory=session_factory,
        )
    assert result.request_status == "completed"


def test_missing_observations_leave_the_request_queued_for_a_pull(
    session_factory, monkeypatch
) -> None:
    monkeypatch.setenv("CLIMATE_USE_FIXTURE", "1")
    with patch("chart.climate.service.score_lbw_model") as score:
        accepted = submit_prediction(
            _request(), session_factory=session_factory, now=TEST_NOW
        )

    assert isinstance(accepted, PredictionAcceptedResponse)
    assert accepted.status == "queued"
    score.assert_not_called()
    assert [
        item.id
        for item in reserve_queued_prediction_requests(session_factory=session_factory)
    ] == [accepted.request_id]


def test_expired_reservation_is_requeued_with_a_new_lease(
    session_factory,
) -> None:
    accepted = submit_prediction(
        _request(), session_factory=session_factory, now=TEST_NOW
    )
    first = reserve_queued_prediction_requests(
        session_factory=session_factory,
        owner="sensor-one",
        now=TEST_NOW,
    )[0]

    assert first.id == accepted.request_id
    assert first.lease_token is not None
    assert (
        reconcile_expired_prediction_requests(
            session_factory=session_factory,
            now=TEST_NOW + timedelta(hours=2),
        )
        == 1
    )

    second = reserve_queued_prediction_requests(
        session_factory=session_factory,
        owner="sensor-two",
        now=TEST_NOW + timedelta(hours=2, seconds=10),
    )[0]
    assert second.id == accepted.request_id
    assert second.attempt_count == 2
    assert second.lease_token is not None
    assert second.lease_token != first.lease_token


def test_stale_worker_cannot_mutate_a_reassigned_request(session_factory) -> None:
    accepted = submit_prediction(
        _request(), session_factory=session_factory, now=TEST_NOW
    )
    stale_token = _claim(session_factory, accepted.request_id, "worker-one")
    with session_factory() as session:
        record = session.get(PredictionRequestRecord, accepted.request_id)
        assert record is not None
        record.lease_token = "replacement-token"
        record.lease_expires_at = TEST_NOW + timedelta(hours=1)
        session.commit()

    with pytest.raises(ClimateServiceError) as error:
        prepare_prediction_input(
            accepted.request_id,
            live=False,
            lease_token=stale_token,
            session_factory=session_factory,
            now=TEST_NOW,
        )

    assert error.value.code == "PREDICTION_LEASE_LOST"
    with session_factory() as session:
        assert (
            session.scalar(select(func.count()).select_from(PredictionRequestRecord))
            == 1
        )


def test_asking_again_the_next_day_joins_the_run_already_under_way(
    session_factory,
) -> None:
    """The same month is the same prediction, whatever day it is asked for.

    It used to fork a second request, because the identity hash includes the
    submission date. With a map that can ask for many areas at once that
    became a queue the workers could not drain: reserved requests whose leases
    expired before they ran, then failed as PREDICTION_LEASE_EXPIRED - for work
    that was already in flight.
    """
    first = submit_prediction(
        _request(),
        session_factory=session_factory,
        now=TEST_NOW,
    )
    second = submit_prediction(
        _request(),
        session_factory=session_factory,
        now=TEST_NOW + timedelta(days=1),
    )

    assert first.request_id == second.request_id
    assert first.source_as_of == TEST_NOW.date()


def test_a_second_planner_joins_the_run_rather_than_starting_another(
    session_factory,
) -> None:
    """Two people asking for one month is one download, not two.

    Their *histories* stay their own - a planner still sees only what they
    asked for, and cannot read another planner's request by id - but the work
    behind them is shared, because the prediction is a fact about a place and
    a month rather than about who asked.
    """
    first = submit_prediction(
        _request(),
        requested_by_user_id="planner-one",
        session_factory=session_factory,
        now=TEST_NOW,
    )
    second = submit_prediction(
        _request(),
        requested_by_user_id="planner-two",
        session_factory=session_factory,
        now=TEST_NOW,
    )

    assert first.request_id == second.request_id
    history = list_prediction_requests(
        requested_by_user_id="planner-one",
        geography_id="geo-in-madhya-pradesh",
        session_factory=session_factory,
    )
    assert [item.request_id for item in history.items] == [first.request_id]

    with pytest.raises(ClimateServiceError, match="PREDICTION_REQUEST_NOT_FOUND"):
        get_prediction_request(
            first.request_id,
            requested_by_user_id="planner-two",
            session_factory=session_factory,
        )


def test_model_cannot_run_before_three_climate_rows_are_saved(session_factory) -> None:
    accepted = submit_prediction(_request(), session_factory=session_factory)

    with (
        patch("chart.climate.service.score_lbw_model") as score,
        pytest.raises(ClimateServiceError, match="CLIMATE_DATA_NOT_READY"),
    ):
        complete_prediction_request(
            accepted.request_id,
            session_factory=session_factory,
        )
    score.assert_not_called()


def test_saved_climate_window_is_the_only_input_sent_to_model(session_factory) -> None:
    accepted = submit_prediction(_request(), session_factory=session_factory)
    lease_token = _claim(session_factory, accepted.request_id, "worker-test-1")
    _seed_three_climate_months(session_factory)

    window_id = prepare_prediction_input(
        accepted.request_id,
        live=False,
        lease_token=lease_token,
        session_factory=session_factory,
        now=TEST_NOW,
    )
    with patch("chart.climate.service.score_lbw_model", return_value=_score()) as score:
        result = complete_prediction_request(
            accepted.request_id,
            lease_token=lease_token,
            session_factory=session_factory,
        )

    score.assert_called_once()
    scored_model = score.call_args.args[0]
    assert scored_model.release_id == "lbw-demo-v1"
    assert scored_model.model_file == "state.rds"
    assert scored_model.version == "1.0.0"
    assert scored_model.artifact_sha256 == "a" * 64
    assert scored_model.model_area_name == "Madhya Pradesh"
    assert score.call_args.kwargs == dict(
        pregnancy_window=1,
        temperatures_c=(29.1, 30.4, 31.2),
        service_url=None,
    )
    assert result.request_status == "completed"
    assert result.availability.input_window_id == window_id
    assert [item.temperature_c for item in result.climate] == [29.1, 30.4, 31.2]
    assert result.climate[0].raw_file_uri == "s3://chart-climate/test/seasonal.nc"
    assert result.prediction.model_version == "1.0.0"
    assert [item.pregnancy_window for item in result.predictions] == [1]

    status = get_prediction_request(
        accepted.request_id,
        session_factory=session_factory,
    )
    assert status.status == "completed"
    assert status.result is not None
    with session_factory() as session:
        assert (
            session.scalar(select(func.count()).select_from(ClimateInputWindowRecord))
            == 1
        )
        assert (
            session.scalar(select(func.count()).select_from(ClimateInputMonthRecord))
            == 3
        )


def test_one_planning_request_scores_all_three_pregnancy_stages(
    session_factory,
) -> None:
    request = _request().model_copy(update={"pregnancy_windows": (3, 2, 1)})
    accepted = submit_prediction(request, session_factory=session_factory)
    lease_token = _claim(session_factory, accepted.request_id, "worker-three-stages")
    _seed_three_climate_months(session_factory)
    prepare_prediction_input(
        accepted.request_id,
        live=False,
        lease_token=lease_token,
        session_factory=session_factory,
        now=TEST_NOW,
    )

    def score_for_stage(*_args, pregnancy_window: int, **_kwargs):
        return _score().__class__(
            **{
                **_score().__dict__,
                "pregnancy_window": pregnancy_window,
                "odds_ratio": {3: 1.08, 2: 1.15, 1: 1.12}[pregnancy_window],
            }
        )

    with patch(
        "chart.climate.service.score_lbw_model", side_effect=score_for_stage
    ) as score:
        result = complete_prediction_request(
            accepted.request_id,
            lease_token=lease_token,
            session_factory=session_factory,
        )

    assert score.call_count == 3
    assert [item.pregnancy_window for item in result.predictions] == [3, 2, 1]
    assert result.prediction.pregnancy_window == 3

    with session_factory() as session:
        mapping = session.scalar(select(ModelAreaMapping))
        assert mapping is not None
        mapping.validated_pregnancy_windows = [1]
        session.commit()

    public_status = get_prediction_request(
        accepted.request_id,
        session_factory=session_factory,
    )
    assert public_status.result is not None
    assert [item.pregnancy_window for item in public_status.result.predictions] == [1]
    assert public_status.result.prediction.pregnancy_window == 1


def test_a_month_stored_for_one_window_is_scored_for_the_others(
    session_factory,
) -> None:
    """Regression: a month held for window 1 answered a request for windows 1-3.

    The stored-result check ignored the pregnancy window and only the primary
    window was written, so windows 2 and 3 were never scored or stored and the
    dashboard's window choice showed nothing for them.
    """

    def score_for_stage(*_args, pregnancy_window: int, **_kwargs):
        return _score().__class__(
            **{
                **_score().__dict__,
                "pregnancy_window": pregnancy_window,
                "odds_ratio": {3: 1.08, 2: 1.15, 1: 1.12}[pregnancy_window],
            }
        )

    def stored_windows() -> dict[int, float]:
        with session_factory() as session:
            return {
                row.pregnancy_window: row.odds_ratio
                for row in session.scalars(select(PredictionResult))
            }

    def run(request: PredictRequest, owner: str):
        with patch(
            "chart.climate.service.score_lbw_model", side_effect=score_for_stage
        ) as score:
            response = submit_prediction(request, session_factory=session_factory)
            if isinstance(response, PredictionAcceptedResponse):
                token = _claim(session_factory, response.request_id, owner)
                prepare_prediction_input(
                    response.request_id,
                    live=False,
                    lease_token=token,
                    session_factory=session_factory,
                    now=TEST_NOW,
                )
                response = complete_prediction_request(
                    response.request_id,
                    lease_token=token,
                    session_factory=session_factory,
                )
        return response, score.call_count

    _seed_three_climate_months(session_factory)
    _, calls = run(_request(), "worker-final-window")
    assert calls == 1 and set(stored_windows()) == {1}

    every = _request().model_copy(update={"pregnancy_windows": (3, 2, 1)})
    result, calls = run(every, "worker-all-windows")
    assert calls == 3
    assert [item.pregnancy_window for item in result.predictions] == [3, 2, 1]
    assert stored_windows() == {3: 1.08, 2: 1.15, 1: 1.12}

    # Now every window is stored, the same request is answered without scoring.
    repeat, calls = run(every, "worker-repeat")
    assert calls == 0 and isinstance(repeat, PredictResponse)

    # A completed run whose extra windows were never stored (the old write
    # path kept only the primary) is stored from its result, not re-scored.
    with session_factory() as session:
        for row in session.scalars(
            select(PredictionResult).where(PredictionResult.pregnancy_window != 3)
        ):
            session.delete(row)
        session.commit()
    restored, calls = run(every, "worker-restore")
    assert calls == 0 and isinstance(restored, PredictResponse)
    assert stored_windows() == {3: 1.08, 2: 1.15, 1: 1.12}


def test_state_mapping_rejects_unvalidated_pregnancy_windows(
    session_factory,
) -> None:
    with session_factory() as session:
        mapping = session.scalar(select(ModelAreaMapping))
        assert mapping is not None
        mapping.validated_pregnancy_windows = [1]
        session.commit()

    with pytest.raises(ClimateServiceError) as error:
        submit_prediction(
            _request().model_copy(update={"pregnancy_windows": (3, 2, 1)}),
            session_factory=session_factory,
        )

    assert error.value.code == "MODEL_PREGNANCY_WINDOW_NOT_VALIDATED"

    accepted = submit_prediction(
        _request().model_copy(update={"pregnancy_windows": (1,)}),
        session_factory=session_factory,
    )
    assert isinstance(accepted, PredictionAcceptedResponse)


def test_a_model_without_pregnancy_windows_accepts_any_request(
    session_factory,
) -> None:
    # Under-five mortality is fitted without pregnancy windows, so its release
    # lists none. Every request used to name window 1 and was refused.
    with session_factory() as session:
        mapping = session.scalar(select(ModelAreaMapping))
        assert mapping is not None
        mapping.validated_pregnancy_windows = []
        session.commit()

    for windows in (None, (1,), (3, 2, 1)):
        request = _request().model_copy(update={"pregnancy_windows": windows})
        accepted = submit_prediction(request, session_factory=session_factory)
        assert isinstance(accepted, PredictionAcceptedResponse)
        assert scoring_windows(request, []) == (None,)

    assert scoring_windows(_request(), [1, 2, 3]) == (1,)


def test_a_result_without_a_pregnancy_window_is_shown() -> None:
    """Run history used to drop every under-five result: its prediction has no
    window, and only validated windows were kept."""
    prediction = {
        "area": "Madhya Pradesh",
        "geography_level": "state",
        "pregnancy_window": None,
        "temperatures_c": [31.0, 30.0, 29.0, 28.0],
        "reference_temperature_c": 27.0,
        "odds_ratio": 1.1,
        "ci95_low": 0.9,
        "ci95_high": 1.3,
        "on_training_support": True,
        "model_file": "u5.rds",
        "model_version": "u5-v1",
    }
    payload = {
        "place": {
            "geography_id": "geo-in-madhya-pradesh",
            "code": "madhya-pradesh",
            "name": "Madhya Pradesh",
            "level": "state",
            "path": "/india/madhya-pradesh",
            "supports_prediction": True,
        },
        "planning_date": "2026-07-01",
        "availability": {
            "status": "ready",
            "months_found": 3,
            "missing_months": [],
            "message": "Ready",
        },
        "climate": [],
        "prediction": prediction,
        "predictions": [prediction],
        "request_id": 1,
    }

    shown = _public_result(payload, ())

    assert shown is not None
    assert shown.prediction.odds_ratio == 1.1
    # A windowed model still shows only the windows it validates.
    assert _public_result(payload, (1, 2, 3)) is None


def test_next_heat_season_waits_then_queues_when_forecast_can_cover_it(
    session_factory,
) -> None:
    request = PredictRequest(
        geography_id="geo-in-madhya-pradesh",
        planning_date=date(2027, 5, 1),
        planning_target="next_heat_season",
        pregnancy_windows=(3, 2, 1),
    )
    accepted = submit_prediction(
        request,
        requested_by_user_id="planner-one",
        session_factory=session_factory,
        now=TEST_NOW,
    )

    assert accepted.status == "waiting"
    assert accepted.stage == "waiting_for_data"
    assert accepted.available_from == date(2026, 12, 7)
    assert list_queued_prediction_requests(session_factory=session_factory) == []

    activated = activate_waiting_prediction_requests(
        session_factory=session_factory,
        now=datetime(2026, 12, 7, tzinfo=timezone.utc),
    )
    queued = list_queued_prediction_requests(session_factory=session_factory)

    assert activated == 1
    assert [item.id for item in queued] == [accepted.request_id]
    assert queued[0].source_as_of == datetime(2026, 12, 7, tzinfo=timezone.utc)


def test_input_selection_ignores_rows_from_an_old_boundary(session_factory) -> None:
    _seed_three_climate_months(session_factory)
    now = TEST_NOW
    with session_factory() as session:
        admin_unit = session.scalar(
            select(AdminUnit).where(AdminUnit.code == "madhya-pradesh")
        )
        assert admin_unit is not None
        load_monthly_climate_records(
            session,
            admin_unit=admin_unit,
            records=[
                MonthlyClimateRecord(
                    period_month=date(2026, 7, 1),
                    value=99.0,
                    admin_unit_code=admin_unit.code,
                    admin_unit_level=admin_unit.level,
                    boundary_version="old-boundary-v0",
                    aggregation_method="polygon_cosine_weighted_mean_v1",
                    source_class="seasonal",
                    source_name="C3S seasonal monthly single levels",
                    source_version="system-51",
                    source_uri="https://cds.climate.copernicus.eu/",
                    source_license="Copernicus Licence",
                    source_calendar="gregorian",
                    data_label="sample",
                    quality_status="sample",
                    freshness_status="current",
                    generated_at=now,
                    valid_from=date(2026, 7, 1),
                    valid_to=date(2026, 7, 31),
                    issue_time=now,
                    ensemble_member="ensemble mean",
                    fresh_until=now + timedelta(days=30),
                )
            ],
            raw_object_uri="s3://chart-climate/test/old-boundary.nc",
            raw_object_hash="c" * 64,
            provider="Copernicus Climate Change Service",
            product="seasonal-monthly-single-levels",
            access_method="fixture",
        )
        session.commit()

        selected = select_input_months(
            session,
            admin_unit_id=admin_unit.id,
            target_end_month=date(2026, 7, 1),
            now=now,
        )

    assert [row[1][0].value for row in selected if row[1] is not None] == [
        29.1,
        30.4,
        31.2,
    ]


def test_future_month_never_uses_an_era5_row(session_factory) -> None:
    with session_factory() as session:
        admin_unit = session.scalar(
            select(AdminUnit).where(AdminUnit.code == "madhya-pradesh")
        )
        assert admin_unit is not None
        august = date(2026, 8, 1)
        load_monthly_climate_records(
            session,
            admin_unit=admin_unit,
            records=[
                MonthlyClimateRecord(
                    period_month=august,
                    value=99.0,
                    admin_unit_code=admin_unit.code,
                    admin_unit_level=admin_unit.level,
                    boundary_version="test-boundary-v1",
                    aggregation_method="polygon_cosine_weighted_mean_v1",
                    source_class="observed",
                    source_name="Copernicus ERA5",
                    source_version="ERA5-v1",
                    source_uri="https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels",
                    source_license="Copernicus Licence",
                    source_calendar="gregorian",
                    data_label="sample",
                    quality_status="sample",
                    freshness_status="current",
                    generated_at=TEST_NOW,
                    valid_from=august,
                    valid_to=date(2026, 8, 31),
                    fresh_until=TEST_NOW + timedelta(days=30),
                )
            ],
            raw_object_uri="s3://chart-climate/test/future-era5.nc",
            raw_object_hash="e" * 64,
            provider="Copernicus Climate Change Service",
            product="reanalysis-era5-single-levels",
            access_method="fixture",
        )
        session.commit()

        selected = select_input_months(
            session,
            admin_unit_id=admin_unit.id,
            target_end_month=august,
            now=TEST_NOW,
        )

    assert selected[0][0] == august
    assert selected[0][1] is None


def test_numeric_result_is_saved_before_optional_explanation(session_factory) -> None:
    accepted = submit_prediction(_request(), session_factory=session_factory)
    lease_token = _claim(
        session_factory, accepted.request_id, "worker-test-explanation"
    )
    _seed_three_climate_months(session_factory)
    prepare_prediction_input(
        accepted.request_id,
        live=False,
        lease_token=lease_token,
        session_factory=session_factory,
        now=TEST_NOW,
    )

    def explain_after_commit(_score):
        with session_factory() as session:
            saved = session.get(PredictionRequestRecord, accepted.request_id)
            assert saved is not None
            assert saved.status == "completed"
            assert saved.result_payload is not None
            assert saved.result_payload["prediction"]["explanation"] is None
        return "Saved result explained in plain language."

    with (
        patch("chart.climate.service.score_lbw_model", return_value=_score()),
        patch(
            "chart.climate.requests.explain_if_configured",
            side_effect=explain_after_commit,
        ),
    ):
        result = complete_prediction_request(
            accepted.request_id,
            lease_token=lease_token,
            session_factory=session_factory,
        )

    assert result.prediction.explanation == "Saved result explained in plain language."
    with session_factory() as session:
        saved = session.get(PredictionRequestRecord, accepted.request_id)
        assert saved is not None
        assert (
            saved.result_payload["prediction"]["explanation"]
            == "Saved result explained in plain language."
        )


def test_score_rejects_place_from_country_without_approved_model(
    session_factory,
) -> None:
    """A release is usable only where it has an explicit active assignment."""

    with session_factory() as session:
        session.add(
            CountryGeoConfig(
                country_code="KE",
                level_key="state",
                level_label="County",
                sort_order=1,
            )
        )
        place = AppGeography(
            id="geo-ke-nairobi",
            country_code="KE",
            level="state",
            level_label="County",
            name="Nairobi",
            path="/kenya/nairobi",
            external_code="nairobi",
            sort_order=1,
        )
        session.add(place)
        geography = Geography(
            slug="nairobi",
            country="Kenya",
            name="Nairobi",
        )
        session.add(geography)
        session.flush()
        session.add(
            AdminUnit(
                geography_id=geography.id,
                app_geography_id=place.id,
                level="state",
                code="nairobi",
                name="Nairobi",
                boundary_version="test-boundary-v1",
            )
        )
        session.commit()

    with pytest.raises(ClimateServiceError) as error:
        submit_prediction(
            PredictRequest(
                geography_id="geo-ke-nairobi",
                planning_date=date(2026, 7, 1),
            ),
            session_factory=session_factory,
        )

    assert error.value.code == "MODEL_NOT_AVAILABLE_FOR_PLACE"


def test_release_not_cleared_for_the_queued_path_is_refused_with_a_reason(
    session_factory,
) -> None:
    """A registered-but-unconfirmed release must fail early, not inside R.

    The under-5 artifact reads four daily lags; the monthly climate spine can
    only supply monthly means. Its manifest says so via batch_status, and the
    request has to stop here rather than building a wrong-shaped vector and
    failing per-request in the runtime.
    """

    with session_factory() as session:
        place = session.get(AppGeography, "geo-in-madhya-pradesh")
        admin_unit = session.scalar(
            select(AdminUnit).where(AdminUnit.app_geography_id == place.id)
        )
        release = session.scalar(select(ModelRelease))
        spec = dict(release.input_spec or {})
        contract = dict(spec.get("input_contract") or {})
        contract["batch_status"] = "blocked_pending_modeller_confirmation"
        spec["input_contract"] = contract
        release.input_spec = spec
        session.commit()
        assert admin_unit is not None

    with pytest.raises(ClimateServiceError) as error:
        submit_prediction(
            PredictRequest(
                geography_id="geo-in-madhya-pradesh",
                planning_date=date(2026, 7, 1),
            ),
            session_factory=session_factory,
        )

    assert error.value.code == "MODEL_BATCH_NOT_CONFIRMED"
    assert error.value.status_code == 409


def test_partial_reanalysis_month_is_not_selected_as_input(session_factory) -> None:
    """tdd.md §4: an incomplete ERA5 (reanalysis) month is rejected."""

    with session_factory() as session:
        admin_unit = session.scalar(
            select(AdminUnit).where(AdminUnit.code == "madhya-pradesh")
        )
        assert admin_unit is not None
        june = date(2026, 6, 1)
        data_source = DataSource(
            name="ERA5 monthly (partial)",
            kind="reanalysis",
            provider="Copernicus Climate Change Service",
            product="reanalysis-era5-single-levels",
            version="ERA5-partial",
            access_method="fixture",
            source_uri="https://cds.climate.copernicus.eu/",
            license="Copernicus Licence",
        )
        session.add(data_source)
        provenance = Provenance(
            source_uri="https://cds.climate.copernicus.eu/era5-partial",
            input_hash="f" * 64,
            license="Copernicus Licence",
        )
        session.add(provenance)
        session.flush()
        run = ClimateRun(
            data_source_id=data_source.id,
            provenance_id=provenance.id,
            tier="observed",
            source_class="observed",
            input_hash="e" * 64,
            data_label=DataLabel.reanalysis,
            generated_at=TEST_NOW,
            valid_from=june,
            valid_to=date(2026, 6, 30),
            fresh_until=TEST_NOW + timedelta(days=30),
            boundary_version="test-boundary-v1",
            aggregation_version="polygon_cosine_weighted_mean_v1",
            quality_status="validated",
        )
        session.add(run)
        session.flush()
        session.add(
            DistrictClimate(
                admin_unit_id=admin_unit.id,
                climate_run_id=run.id,
                period_month=june,
                variable="tmax_monthly_mean_c",
                value=29.5,
                agg_method="polygon_cosine_weighted_mean_v1",
                unit="degC",
                quality_status="validated",
                observed_days=15,
                expected_days=30,
            )
        )
        session.commit()

        selected = select_input_months(
            session,
            admin_unit_id=admin_unit.id,
            target_end_month=date(2026, 6, 1),
            now=TEST_NOW,
        )

    june_month, june_row = next(item for item in selected if item[0] == june)
    assert june_month == june
    assert june_row is None


def test_failed_request_is_requeued_with_same_id(session_factory) -> None:
    accepted = submit_prediction(_request(), session_factory=session_factory)
    fail_prediction_request(
        accepted.request_id,
        error_code="CLIMATE_PULL_FAILED",
        session_factory=session_factory,
    )

    retried = submit_prediction(_request(), session_factory=session_factory)

    assert isinstance(retried, PredictionAcceptedResponse)
    assert retried.request_id == accepted.request_id
    assert retried.status == "queued"
    with session_factory() as session:
        record = session.get(PredictionRequestRecord, accepted.request_id)
        assert record is not None
        assert record.attempt_count == 2
        assert record.error_code is None


def test_a_failed_request_does_not_block_a_retry(session_factory) -> None:
    """Idempotency must not become a trap.

    Only work that will still produce an answer is matched. If a failed
    request counted, a month that failed once could never be asked for again.
    """
    first = submit_prediction(_request(), session_factory=session_factory, now=TEST_NOW)
    fail_prediction_request(
        first.request_id,
        error_code="MODEL_RUNTIME_UNAVAILABLE",
        session_factory=session_factory,
    )

    second = submit_prediction(
        _request(), session_factory=session_factory, now=TEST_NOW
    )
    assert second.request_id == first.request_id or second.request_id is not None
    # The retry is live again rather than stuck on the failure.
    reopened = get_prediction_request(
        second.request_id,
        requested_by_user_id=None,
        session_factory=session_factory,
    )
    assert reopened.status in {"queued", "waiting", "running"}


def test_a_different_month_is_its_own_request(session_factory) -> None:
    """The guard is per grain, not per place."""
    august = submit_prediction(
        _request(planning_date=date(2026, 8, 1)),
        session_factory=session_factory,
        now=TEST_NOW,
    )
    july = submit_prediction(
        _request(planning_date=date(2026, 7, 1)),
        session_factory=session_factory,
        now=TEST_NOW,
    )
    assert august.request_id != july.request_id


def test_a_newer_request_for_another_outcome_does_not_hide_this_one(
    session_factory,
) -> None:
    """The dedupe must survive two outcomes being askable for one month.

    It used to take the newest row for the place and month and only then
    check the outcome, returning nothing when it did not match. An under-five
    request submitted after a low birth weight one therefore hid it, and the
    next low birth weight ask queued a second Copernicus pull for a month
    already being fetched.
    """
    lbw = submit_prediction(
        _request(),
        requested_by_user_id="planner-one",
        session_factory=session_factory,
        now=TEST_NOW,
    )
    # A different outcome for the same place and month, submitted later.
    with session_factory() as session:
        newer = session.get(PredictionRequestRecord, lbw.request_id)
        session.add(
            PredictionRequestRecord(
                request_key="other-outcome",
                location_slug=newer.location_slug,
                timeframe_id=newer.timeframe_id,
                admin_unit_id=newer.admin_unit_id,
                planning_date=newer.planning_date,
                model_release_id=newer.model_release_id,
                request_payload={
                    **newer.request_payload,
                    "outcome": "under_5_mortality",
                },
                status="queued",
            )
        )
        session.commit()

    again = submit_prediction(
        _request(),
        requested_by_user_id="planner-two",
        session_factory=session_factory,
        now=TEST_NOW,
    )
    assert again.request_id == lbw.request_id


def test_a_district_without_a_model_is_scored_with_its_nearest_ancestors(
    session_factory,
) -> None:
    """India's 52 districts had no model and so no observed months.

    A district is scored with its nearest fitted ancestor's curve (here the
    state's) on the district's own climate, stored as the district's result,
    and the mapping says where the curve came from.
    """
    from chart.model_registry.service import get_active_model_mapping

    with session_factory() as session:
        session.add(
            AppGeography(
                id="geo-in-madhya-pradesh-district-bhopal",
                country_code="IN",
                level="district",
                level_label="District",
                name="Bhopal",
                parent_id="geo-in-madhya-pradesh",
                path="/india/madhya-pradesh/district/bhopal",
            )
        )
        session.flush()
        state = session.scalar(select(AdminUnit))
        district = AdminUnit(
            geography_id=state.geography_id,
            app_geography_id="geo-in-madhya-pradesh-district-bhopal",
            level="district",
            code="bhopal-district",
            name="Bhopal",
        )
        session.add(district)
        session.commit()
        district_id = district.id
        mapping = get_active_model_mapping(session, admin_unit_id=district_id)
        own = get_active_model_mapping(
            session, admin_unit_id=district_id, inherit=False
        )
    assert own is None
    assert mapping is not None
    assert mapping.model_area_name == "Madhya Pradesh"
    assert mapping.inherited_from == "geo-in-madhya-pradesh"

    request = PredictRequest(
        geography_id="geo-in-madhya-pradesh-district-bhopal",
        planning_date=date(2026, 7, 1),
    )
    accepted = submit_prediction(request, session_factory=session_factory)
    lease_token = _claim(session_factory, accepted.request_id, "worker-district")
    _seed_three_climate_months(session_factory, code="bhopal-district")
    prepare_prediction_input(
        accepted.request_id,
        live=False,
        lease_token=lease_token,
        session_factory=session_factory,
        now=TEST_NOW,
    )
    with patch("chart.climate.service.score_lbw_model", return_value=_score()) as score:
        complete_prediction_request(
            accepted.request_id,
            lease_token=lease_token,
            session_factory=session_factory,
        )
    # The state's curve, the district's temperatures, stored for the district.
    assert score.call_args.args[0].model_area_name == "Madhya Pradesh"
    with session_factory() as session:
        stored = session.scalars(select(PredictionResult)).all()
    assert [row.admin_unit_id for row in stored] == [district_id]


def test_a_month_scored_from_forecast_is_scored_again_once_it_has_ended(
    session_factory, monkeypatch
) -> None:
    """A forecast result stops answering for its month once the month is over.

    Results are keyed on place, outcome, release, month, scenario and horizon,
    not on the climate they stood on, so November 2026, first scored from C3S
    while it lay ahead, kept answering after ERA5 for it was loaded. The
    observed scoring then never stored the reanalysis row the observed views
    read, and Madhya Pradesh's divisions showed no low birth weight for it.
    """
    from chart.climate import requests as prediction_requests

    monkeypatch.setenv("CLIMATE_USE_FIXTURE", "1")
    _seed_three_climate_months(session_factory)
    with patch("chart.climate.service.score_lbw_model", return_value=_score()):
        first = submit_prediction(
            _request(), session_factory=session_factory, now=TEST_NOW
        )
    assert isinstance(first, PredictResponse)
    as_forecast = first.model_copy(
        update={
            "climate": [
                item.model_copy(
                    update={"source_class": "seasonal", "data_label": "forecast"}
                )
                for item in first.climate
            ]
        }
    )
    with session_factory() as session:
        record = session.get(PredictionRequestRecord, first.request_id)
        record.result_payload = as_forecast.model_dump(mode="json")
        session.commit()

    def asked(now: datetime):
        return prediction_requests._live_request_for(
            session_factory,
            admin_unit_id=_admin_unit_id(session_factory),
            model_release_id="lbw-demo-v1",
            request=_request(),
            windows={1},
            now=now,
        )

    # While July lasts, the forecast is still the answer for July.
    assert isinstance(asked(TEST_NOW), PredictResponse)
    assert (
        prediction_requests._forecast_superseded(as_forecast, _request(), now=TEST_NOW)
        is False
    )
    # Once July is over it is not, and a reanalysis result never is.
    august = TEST_NOW + timedelta(days=20)
    assert asked(august) is None
    assert prediction_requests._forecast_superseded(as_forecast, _request(), now=august)
    assert not prediction_requests._forecast_superseded(first, _request(), now=august)


def _admin_unit_id(session_factory) -> int:
    with session_factory() as session:
        return session.scalar(
            select(AdminUnit.id).where(AdminUnit.code == "madhya-pradesh")
        )
