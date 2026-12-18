from __future__ import annotations

from typing import Annotated

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from sqlalchemy import select

from chart.shared.db.models import AdminUnit, AppGeography
from chart.shared.db.session import get_session_factory
from chart.shared.outcomes import DEFAULT_OUTCOME

from chart.access.guards import can, require_capability, require_somewhere
from chart.access.resources import country_path, owning_departments
from chart.auth.schemas import CurrentUserContext
from chart.auth.service import require_current_user, require_reader
from chart.risk.routes import _require_read_access as require_read_access

from .acquisition import build_plan
from .downscaled import DownscalingUnavailable, fetch_downscaled, load_era5_days
from . import lab
from .requests import (
    get_prediction_request,
    list_prediction_requests,
    submit_prediction,
)
from .schemas import (
    AcquisitionPlanResponse,
    CountryPlanOut,
    DailyTemperatureResponse,
    DownscaledDailySeries,
    DownscaledDayOut,
    Era5DailySeries,
    Era5Day,
    PlannedRequestOut,
    ErrorResponse,
    PlaceListResponse,
    PlanningOptionsResponse,
    PredictRequest,
    PredictResponse,
    PredictionAcceptedResponse,
    PredictionRequestListResponse,
    PredictionRequestStatusResponse,
    PreviewRequest,
    PreviewResponse,
    WhatIfRequest,
    WhatIfResponse,
)
from .service import (
    ClimateServiceError,
    get_place_path,
    get_planning_options,
    list_locations,
    preview,
)
from .ingestion_jobs import (
    CountryCoverage,
    IngestionJobView,
    create_job,
    recent_complete_months,
    list_jobs,
    load_coverage,
)
from .what_if import score_what_if

router = APIRouter(prefix="/climate", tags=["climate"])

#: The data source climate pulls write, for department ownership.
CLIMATE_SOURCE = "era5"


@router.get(
    "/locations",
    response_model=PlaceListResponse,
    summary="List model-ready places",
)
def get_locations() -> PlaceListResponse:
    return list_locations(include_unsupported=False)


@router.get(
    "/planning-options/{geography_id}",
    response_model=PlanningOptionsResponse,
    summary="Resolve available planning dates for one place",
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
)
def get_place_planning_options(
    geography_id: str,
    user: Annotated[CurrentUserContext, Depends(require_current_user)],
    outcome: Annotated[str, Query(min_length=1, max_length=64)] = DEFAULT_OUTCOME,
) -> PlanningOptionsResponse:
    try:
        _require_place_access(user, geography_id)
        return get_planning_options(geography_id, outcome=outcome)
    except ClimateServiceError as error:
        raise _http_error(error) from error


@router.post(
    "/preview",
    response_model=PreviewResponse,
    summary="Show the three climate records for a planning month",
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
)
def post_preview(
    request: PreviewRequest,
    user: Annotated[CurrentUserContext, Depends(require_current_user)],
) -> PreviewResponse:
    try:
        _require_place_access(user, request.geography_id)
        return preview(request)
    except ClimateServiceError as error:
        raise _http_error(error) from error


@router.post(
    "/predict",
    response_model=PredictResponse | PredictionAcceptedResponse,
    summary="Queue a traceable planning prediction",
    responses={
        202: {"model": PredictionAcceptedResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
)
def post_predict(
    request: PredictRequest,
    user: Annotated[CurrentUserContext, Depends(require_current_user)],
) -> PredictResponse | JSONResponse:
    try:
        _require_place_access(user, request.geography_id)
        result = submit_prediction(request, requested_by_user_id=user.user_id)
        if isinstance(result, PredictionAcceptedResponse):
            return JSONResponse(
                status_code=202,
                content=result.model_dump(mode="json"),
                headers={"Retry-After": "3"},
            )
        return result
    except ClimateServiceError as error:
        raise _http_error(error) from error


@router.post(
    "/what-if",
    response_model=WhatIfResponse,
    summary="Score a slider-driven temperature scenario against an active model",
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        502: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
def post_what_if(
    request: WhatIfRequest,
    user: Annotated[CurrentUserContext, Depends(require_current_user)],
) -> WhatIfResponse:
    try:
        _require_place_access(user, request.geography_id)
        return score_what_if(
            geography_id=request.geography_id,
            temperature_c=request.temperature_c,
            outcome=request.outcome,
        )
    except ClimateServiceError as error:
        raise _http_error(error) from error


@router.get(
    "/prediction-requests",
    response_model=PredictionRequestListResponse,
    summary="List the signed-in user's recent prediction runs",
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
)
def get_prediction_requests(
    geography_id: str,
    user: Annotated[CurrentUserContext, Depends(require_current_user)],
    limit: Annotated[int, Query(ge=1, le=25)] = 10,
) -> PredictionRequestListResponse:
    try:
        _require_geography_only_access(user, geography_id)
        return list_prediction_requests(
            requested_by_user_id=user.user_id,
            geography_id=geography_id,
            limit=limit,
        )
    except ClimateServiceError as error:
        raise _http_error(error) from error


@router.get(
    "/prediction-requests/{request_id}",
    response_model=PredictionRequestStatusResponse,
    summary="Read climate preparation and prediction status",
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
)
def get_prediction_request_status(
    request_id: int,
    user: Annotated[CurrentUserContext, Depends(require_current_user)],
) -> PredictionRequestStatusResponse:
    try:
        status = get_prediction_request(request_id, requested_by_user_id=user.user_id)
        _require_place_access(user, status.geography_id)
        return status
    except ClimateServiceError as error:
        raise _http_error(error) from error


def _require_place_access(user: CurrentUserContext, geography_id: str) -> None:
    require_somewhere(user, "risk", "write")
    require_capability(user, "risk", "write", get_place_path(geography_id))


def _require_geography_only_access(user: CurrentUserContext, geography_id: str) -> None:
    """Guard for endpoints that need scope but not a configured admin_unit.

    ``get_place_path`` walks AppGeography -> admin_unit -> active model
    release and raises 409 CLIMATE_NOT_CONFIGURED_FOR_PLACE if any link
    is missing. Read-only listings do not need any of that; they just
    need the caller to read risk there.
    """

    with get_session_factory()() as session:
        path = session.scalar(
            select(AppGeography.path).where(AppGeography.id == geography_id)
        )
    if path is None:
        raise ClimateServiceError("GEOGRAPHY_NOT_FOUND", 404)
    require_capability(user, "risk", "read", path)


class IngestionJobRequest(BaseModel):
    """Ask for one country's climate data.

    Months are optional: omitted, the last twelve complete months are used,
    which is the range the dashboard's picker opens on.
    """

    country_code: str = Field(min_length=2, max_length=8)
    months: list[str] = Field(default_factory=list)


@router.get(
    "/coverage",
    response_model=list[CountryCoverage],
    summary="Read which places already hold climate data",
)
def read_coverage(
    user: Annotated[CurrentUserContext, Depends(require_current_user)],
) -> list[CountryCoverage]:
    """Per country and per area: how many months of observations are held,
    for the countries where the caller reads data."""
    with get_session_factory()() as session:
        return [
            country
            for country in load_coverage(session)
            if _reads_data(session, user, country.country_code)
        ]


@router.post(
    "/ingestion-jobs",
    response_model=IngestionJobView,
    status_code=202,
    summary="Queue one country-wide climate pull",
)
def create_ingestion_job(
    request: IngestionJobRequest,
    user: Annotated[CurrentUserContext, Depends(require_current_user)],
) -> IngestionJobView:
    """Queue the pull and return immediately; progress is read by polling.

    Accepted rather than performed: a pull takes minutes and the web proxy
    times out after fifteen seconds. A country already pulling hands back the
    job in flight rather than starting a second download of the same grid.
    """
    months = _requested_months(request.months)
    with get_session_factory()() as session:
        path = country_path(session, request.country_code)
        if path is None:
            raise HTTPException(status_code=404, detail="COUNTRY_NOT_FOUND")
        require_capability(
            user,
            "data",
            "write",
            path,
            owning_departments(
                session, "data_source", CLIMATE_SOURCE, request.country_code
            ),
        )
        job, _created = create_job(
            session,
            country_code=request.country_code.upper(),
            months=months,
            requested_by_user_id=user.user_id,
        )
        view = IngestionJobView.model_validate(job, from_attributes=True)
        session.commit()
    return view


@router.get(
    "/ingestion-jobs",
    response_model=list[IngestionJobView],
    summary="Read recent climate pulls and their progress",
)
def read_ingestion_jobs(
    user: Annotated[CurrentUserContext, Depends(require_current_user)],
    country_code: str | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[IngestionJobView]:
    """Newest first, so a caller can poll the one it just created."""
    with get_session_factory()() as session:
        return [
            job
            for job in list_jobs(
                session,
                country_code=country_code.upper() if country_code else None,
                limit=limit,
            )
            if _reads_data(session, user, job.country_code)
        ]


def _reads_data(session, user: CurrentUserContext, country_code: str) -> bool:
    path = country_path(session, country_code)
    return path is not None and can(user, "data", "read", path)


def _requested_months(raw: list[str]) -> list[date]:
    """Parse "YYYY-MM" strings, or default to the last twelve complete months.

    ERA5 lands a few days in arrears, so neither the month in progress nor -
    in the first days of a month - the month just ended is requested.
    """
    if raw:
        months: list[date] = []
        for item in raw:
            try:
                year, month = item.split("-")
                months.append(date(int(year), int(month), 1))
            except (ValueError, AttributeError) as error:
                raise HTTPException(
                    status_code=422, detail="CLIMATE_MONTH_INVALID"
                ) from error
        return sorted(set(months))

    return recent_complete_months(date.today(), count=12)


def _http_error(error: ClimateServiceError) -> HTTPException:
    return HTTPException(status_code=error.status_code, detail=error.code)


@router.get(
    "/daily-temperature/{geography_id}",
    response_model=DailyTemperatureResponse,
    summary="Daily temperature for a place: ERA5 beside the downscaled series",
)
async def read_daily_temperature(
    geography_id: str,
    user: Annotated[CurrentUserContext, Depends(require_reader)],
    days: Annotated[int, Query(ge=7, le=120)] = 42,
    end: date | None = None,
) -> DailyTemperatureResponse:
    require_read_access(user, geography_id)
    last = end or date.today()
    first = last - timedelta(days=days - 1)
    with get_session_factory()() as session:
        place = session.get(AppGeography, geography_id)
        unit = session.scalar(
            select(AdminUnit).where(AdminUnit.app_geography_id == geography_id)
        )
        if place is None or unit is None:
            raise HTTPException(status_code=404, detail="NO_ADMIN_UNIT_FOR_GEOGRAPHY")
        era5 = load_era5_days(session, unit.id, first, last)
        name = place.name
    downscaled = None
    unavailable = None
    try:
        series = await fetch_downscaled(name, first, last)
        downscaled = DownscaledDailySeries(
            variable=series.variable,
            label=(
                "Downscaled daily maximum"
                if series.variable.endswith("_max")
                else "Downscaled daily mean"
            ),
            status=series.status,
            sub_regions=series.sub_regions,
            days=[
                DownscaledDayOut(
                    date=d.date, mean_c=d.mean_c, min_c=d.min_c, max_c=d.max_c
                )
                for d in series.days
            ],
        )
    except DownscalingUnavailable as error:
        unavailable = str(error)
    return DailyTemperatureResponse(
        geography_id=geography_id,
        name=name,
        start=first,
        end=last,
        era5=Era5DailySeries(days=[Era5Day(date=d, tmax_c=v) for d, v in era5]),
        downscaled=downscaled,
        downscaled_unavailable=unavailable,
    )


@router.get(
    "/acquisition-plan",
    response_model=AcquisitionPlanResponse,
    summary="The Copernicus requests the scheduled acquisition job should make",
)
def read_acquisition_plan() -> AcquisitionPlanResponse:
    with get_session_factory()() as session:
        plan = build_plan(session)
    return AcquisitionPlanResponse(
        generated_on=plan.generated_on,
        lag_days=plan.lag_days,
        months=plan.months,
        countries=[
            CountryPlanOut(
                country_code=c.country_code,
                dataset=c.dataset,
                bbox=c.bbox,
                requests=[
                    PlannedRequestOut(
                        year=r.year, months=r.months, cache_key=r.cache_key
                    )
                    for r in c.requests
                ],
            )
            for c in plan.countries
        ],
    )


@router.get(
    "/lab/{place}",
    summary="Climate lab: one day in one place at 10 km and at 100 m (local)",
)
def read_climate_lab(
    place: str,
    day: Annotated[date | None, Query(alias="date")] = None,
    variable: Annotated[
        str, Query(pattern=r"^temperature_2m(_min|_max)?$")
    ] = "temperature_2m",
) -> JSONResponse:
    if not lab.enabled():
        raise HTTPException(status_code=404, detail="CLIMATE_LAB_OFF")
    chosen = day or lab.default_day()
    try:
        result = lab.build(place, chosen, variable)
    except KeyError as error:
        raise HTTPException(
            status_code=404, detail="CLIMATE_LAB_PLACE_UNKNOWN"
        ) from error
    except DownscalingUnavailable as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    window = lab.available_days()
    body = {
        **result.__dict__,
        "date": chosen.isoformat(),
        "places": lab.places(),
        "window": (
            None if window is None else [window[0].isoformat(), window[1].isoformat()]
        ),
    }
    return JSONResponse(body)
