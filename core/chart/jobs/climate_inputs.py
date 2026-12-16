"""Fetch and persist the climate a prediction request needs.

``_prepare_required_climate`` decides which months of which source class
(observed, seasonal, projection or the offline fixture) are missing or stale
for one place, pulls them through the single-flight ingestion lock and loads
them into the database. The loaders below each handle one source.
"""

from __future__ import annotations

import hashlib
import json
import os
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from era5_heat import compute_heat_series, fixture_demo
from era5_heat.io import output_paths, write_json, write_table
from geoalchemy2.shape import to_shape
from isimip_projection import (
    APPROVED_SCENARIOS,
    ProjectionRequest,
    prepare_projection_records,
)
from seasonal_c3s import SeasonalRequest, prepare_seasonal_records
from shapely.geometry import mapping

from chart.climate.country_pull import (
    REPO_ROOT,
    cds_credentials_available,
    country_heatwave_rule,
    ensure_climate_storage_capacity,
    write_observed_output,
)
from chart.climate.data_contract import MonthlyClimateRecord
from chart.climate.ingestion_leases import run_single_flight_ingestion
from chart.climate.input_windows import select_input_months, target_months
from chart.climate.projection_adapter import (
    ProjectionManifest,
    ProjectionMonthValue,
    adapt_projection_months,
)
from chart.climate.service import ClimateServiceError
from chart.climate.source_policy import (
    latest_seasonal_issue_month,
    resolve_month_source,
)
from chart.shared.db.climate_load import (
    load_era5_daily_series,
    load_era5_monthly_frame,
    load_monthly_climate_records,
)
from chart.shared.db.models import AdminUnit
from chart.shared.db.session import get_session_factory

Log = Callable[..., None]

DEFAULT_OUTDIR = REPO_ROOT / "data" / "climate"


def _prepare_required_climate(
    log: Log,
    *,
    admin_unit_id: int,
    planning_date: date,
    source_as_of: datetime,
    use_fixture: bool,
    force_full_window: bool = False,
    projection_scenario: str | None = None,
    projection_period: str | None = None,
) -> dict:
    ensure_climate_storage_capacity()
    session_factory = get_session_factory()
    with session_factory() as session:
        admin_unit = session.get(AdminUnit, admin_unit_id)
        if admin_unit is None:
            raise ClimateServiceError("CLIMATE_PLACE_NOT_FOUND", 404)
        selected = select_input_months(
            session,
            admin_unit_id=admin_unit_id,
            target_end_month=planning_date,
            now=source_as_of,
            projection_scenario=projection_scenario,
            projection_period=projection_period,
        )
        months_to_load = (
            list(target_months(planning_date))
            if force_full_window
            else [
                month
                for month, row in selected
                if row is None
                or (
                    not use_fixture
                    and _selected_row_needs_live_refresh(row, source_as_of)
                )
            ]
        )
        place = _place_snapshot(admin_unit)

    if not months_to_load:
        return {"admin_unit_id": admin_unit_id, "new_runs": 0}
    if use_fixture:
        run_single_flight_ingestion(
            _acquisition_identity(
                place,
                source_class="fixture",
                months=months_to_load,
                source_as_of=source_as_of.isoformat(),
                scenario=projection_scenario,
                period=projection_period,
            ),
            lambda: _load_fixture(
                log,
                place,
                planning_date,
                months_to_load,
                source_as_of,
                session_factory,
                projection_scenario=projection_scenario,
                projection_period=projection_period,
            )[0],
            session_factory=session_factory,
        )
        # Fixture loading may create one run per source class. Read their IDs
        # from the selected months rather than rerunning the acquisition.
        with session_factory() as session:
            fixture_run_ids = sorted(
                {
                    row[1].id
                    for _, row in select_input_months(
                        session,
                        admin_unit_id=admin_unit_id,
                        target_end_month=planning_date,
                        now=source_as_of,
                        projection_scenario=projection_scenario,
                        projection_period=projection_period,
                    )
                    if row is not None
                }
            )
        return {
            "admin_unit_id": admin_unit_id,
            "source": "offline_fixture",
            "new_runs": len(fixture_run_ids),
            "climate_run_ids": fixture_run_ids,
        }

    decisions = {
        month: resolve_month_source(
            month,
            now=source_as_of,
            projection_scenario=projection_scenario,
            projection_period=projection_period,
        )
        for month in months_to_load
    }
    unavailable = [
        month for month, decision in decisions.items() if decision.source_class is None
    ]
    if unavailable:
        raise ClimateServiceError(
            "CLIMATE_HORIZON_NOT_AVAILABLE",
            409,
            ", ".join(month.strftime("%Y-%m") for month in unavailable),
        )
    observed = [
        month
        for month, decision in decisions.items()
        if decision.source_class == "observed"
    ]
    forecast = [
        month
        for month, decision in decisions.items()
        if decision.source_class == "seasonal"
    ]
    projection = [
        month
        for month, decision in decisions.items()
        if decision.source_class == "projection"
    ]
    run_ids: list[int] = []
    if observed:
        run_ids.append(
            run_single_flight_ingestion(
                _acquisition_identity(place, source_class="observed", months=observed),
                lambda: _load_observed(log, place, observed, session_factory),
                session_factory=session_factory,
            )
        )
    if forecast:
        run_ids.append(
            run_single_flight_ingestion(
                _acquisition_identity(
                    place,
                    source_class="seasonal",
                    months=forecast,
                    issue=latest_seasonal_issue_month(source_as_of).isoformat(),
                ),
                lambda: _load_seasonal(
                    log, place, forecast, source_as_of, session_factory
                ),
                session_factory=session_factory,
            )
        )
    if projection:
        if projection_scenario is None or projection_period is None:
            raise ClimateServiceError("CLIMATE_PROJECTION_CHOICE_REQUIRED", 409)
        run_ids.append(
            run_single_flight_ingestion(
                _acquisition_identity(
                    place,
                    source_class="projection",
                    months=projection,
                    scenario=projection_scenario,
                    period=projection_period,
                ),
                lambda: _load_projection(
                    log,
                    place,
                    projection,
                    projection_scenario,
                    projection_period,
                    session_factory,
                ),
                session_factory=session_factory,
            )
        )
    return {
        "admin_unit_id": admin_unit_id,
        "new_runs": len(run_ids),
        "climate_run_ids": run_ids,
        "observed_months": [month.strftime("%Y-%m") for month in observed],
        "seasonal_months": [month.strftime("%Y-%m") for month in forecast],
        "projection_months": [month.strftime("%Y-%m") for month in projection],
    }


def _load_fixture(
    log: Log,
    place: dict,
    planning_date: date,
    months: list[date],
    source_as_of: datetime,
    session_factory,
    projection_scenario: str | None = None,
    projection_period: str | None = None,
) -> list[int]:
    years = 2
    df, meta = fixture_demo(
        place["code"],
        years=years,
        end_year=planning_date.year,
        seed=place["id"],
    )
    meta["aggregation_method"] = "polygon_cell_center_coslat_v1"
    meta["downscaling_method"] = "none"
    csv_path, _ = _write_provider_output(
        place["code"], df, meta, planning_date.year - years + 1, planning_date.year
    )
    generated_at = datetime.now(timezone.utc)
    issue_month = latest_seasonal_issue_month(source_as_of)
    rows_by_month = {
        value.replace(day=1): row
        for _, row in df.iterrows()
        for value in [row["month"]]
    }
    records_by_class: dict[str, list[MonthlyClimateRecord]] = {}
    for month in months:
        decision = resolve_month_source(
            month,
            now=source_as_of,
            projection_scenario=projection_scenario,
            projection_period=projection_period,
        )
        if decision.source_class not in {"observed", "seasonal", "projection"}:
            raise ClimateServiceError("CLIMATE_HORIZON_NOT_AVAILABLE", 409)
        row = rows_by_month.get(month)
        if row is None:
            raise ClimateServiceError("CLIMATE_FIXTURE_MONTH_MISSING", 500)
        source_class = decision.source_class
        records_by_class.setdefault(source_class, []).append(
            MonthlyClimateRecord(
                period_month=month,
                value=float(row["tmax_monthly_mean_c"]),
                admin_unit_code=place["code"],
                admin_unit_level=place["level"],
                boundary_version=place["boundary_version"],
                aggregation_method="polygon_cell_center_coslat_v1",
                source_class=source_class,
                source_name=(
                    "Offline ERA5 historical sample"
                    if source_class == "observed"
                    else (
                        "Offline ISIMIP3b projection sample"
                        if source_class == "projection"
                        else "Offline C3S seasonal sample"
                    )
                ),
                source_version="fixture-demo-v1",
                source_uri=f"offline://climate/{source_class}",
                source_license="CHART test fixture; not for live use",
                source_calendar="gregorian",
                data_label="sample",
                quality_status="sample",
                generated_at=generated_at,
                valid_from=(
                    date(int(projection_period[:4]), 1, 1)
                    if source_class == "projection" and projection_period
                    else month
                ),
                valid_to=(
                    date(int(projection_period[-4:]), 12, 31)
                    if source_class == "projection" and projection_period
                    else date(
                        month.year,
                        month.month,
                        monthrange(month.year, month.month)[1],
                    )
                ),
                issue_time=(
                    datetime(
                        issue_month.year,
                        issue_month.month,
                        1,
                        tzinfo=timezone.utc,
                    )
                    if source_class == "seasonal"
                    else None
                ),
                ensemble_member=(
                    "offline sample ensemble mean"
                    if source_class in {"seasonal", "projection"}
                    else None
                ),
                scenario=(
                    projection_scenario if source_class == "projection" else None
                ),
                bias_adjustment=(
                    "W5E5 v2.0 sample" if source_class == "projection" else None
                ),
                downscaling_method="none",
                freshness_status=(
                    "not_applicable" if source_class == "projection" else "current"
                ),
                fresh_until=(
                    None
                    if source_class == "projection"
                    else generated_at + timedelta(days=45)
                ),
            )
        )

    raw_hash = hashlib.sha256(csv_path.read_bytes()).hexdigest()
    run_ids: list[int] = []
    with session_factory() as session:
        admin_unit = session.get(AdminUnit, place["id"])
        assert admin_unit is not None
        for fixture_source_class, records in records_by_class.items():
            run = load_monthly_climate_records(
                session,
                admin_unit=admin_unit,
                records=records,
                raw_object_uri=str(csv_path),
                raw_object_hash=raw_hash,
                provider="CHART offline demo",
                product=f"{fixture_source_class}-fixture",
                access_method="fixture",
            )
            run_ids.append(run.id)
        session.commit()
        log("Loaded sample climate runs %s", run_ids)
    return run_ids


def _load_observed(log: Log, place: dict, months: list[date], session_factory) -> int:
    if not cds_credentials_available():
        raise ClimateServiceError("CLIMATE_INGEST_NOT_CONFIGURED", 503)
    heatwave = country_heatwave_rule(place.get("country_code"))
    df, meta, daily = compute_heat_series(
        district=place["name"],
        bbox=place["bbox"],
        geometry=place["geometry"],
        target_months=tuple(months),
        threshold_c=heatwave.threshold_for(place.get("geography_id")),
        min_run=heatwave.min_run_days,
    )
    csv_path, _ = write_observed_output(place["code"], df, meta, months)
    with session_factory() as session:
        run = load_era5_monthly_frame(
            session,
            preset_slug=place["country_preset"],
            admin_unit_id=place["id"],
            df=df,
            meta=meta,
            csv_path=str(csv_path),
        )
        # The same pull, stored at day grain for the models fitted on daily
        # lags. Both grains hang off this one run, so they cannot drift.
        day_count = load_era5_daily_series(
            session,
            admin_unit_id=place["id"],
            climate_run_id=run.id,
            daily=daily,
            agg_method=str(meta.get("aggregation_method") or "bbox_coslat_mean_v1"),
        )
        session.commit()
        log("Loaded observed climate run %s (%d daily rows)", run.id, day_count)
        return run.id


def _load_seasonal(
    log: Log,
    place: dict,
    months: list[date],
    source_as_of: datetime,
    session_factory,
) -> int:
    if not cds_credentials_available():
        raise ClimateServiceError("CLIMATE_INGEST_NOT_CONFIGURED", 503)
    issue_month = latest_seasonal_issue_month(source_as_of)
    target_path = (
        Path(os.getenv("CLIMATE_OUTPUT_DIR", DEFAULT_OUTDIR))
        / "raw"
        / f"c3s-seasonal-{place['code']}-{issue_month:%Y-%m}.nc"
    )
    request = SeasonalRequest(
        issue_month=issue_month,
        target_months=tuple(months),
        bbox=place["bbox"],
        geometry=place["geometry"],
        admin_unit_code=place["code"],
        admin_unit_level=place["level"],
        boundary_version=place["boundary_version"],
        output_path=target_path,
    )
    download = prepare_seasonal_records(request)
    generated_at = datetime.now(timezone.utc)
    fresh_date = issue_month + timedelta(days=45)
    fresh_until = datetime(
        fresh_date.year, fresh_date.month, fresh_date.day, tzinfo=timezone.utc
    )
    records = [
        MonthlyClimateRecord(
            period_month=month,
            value=download.values_c[month],
            admin_unit_code=place["code"],
            admin_unit_level=place["level"],
            boundary_version=place["boundary_version"],
            aggregation_method="polygon_cell_center_coslat_v1",
            source_class="seasonal",
            source_name="C3S ECMWF seasonal forecast",
            source_version=download.source_version,
            source_uri=(
                "https://cds.climate.copernicus.eu/datasets/"
                "seasonal-monthly-single-levels"
            ),
            source_license="CC-BY-4.0 and C3S seasonal terms",
            source_calendar="gregorian",
            data_label="forecast",
            quality_status="provisional",
            freshness_status="current",
            generated_at=generated_at,
            valid_from=month,
            valid_to=date(
                month.year, month.month, monthrange(month.year, month.month)[1]
            ),
            issue_time=download.issue_time,
            ensemble_member=download.ensemble_summary,
            downscaling_method="none",
            fresh_until=fresh_until,
        )
        for month in months
    ]
    with session_factory() as session:
        admin_unit = session.get(AdminUnit, place["id"])
        assert admin_unit is not None
        run = load_monthly_climate_records(
            session,
            admin_unit=admin_unit,
            records=records,
            raw_object_uri=download.raw_object_uri,
            raw_object_hash=download.raw_object_hash,
            provider="Copernicus Climate Change Service / ECMWF",
            product="seasonal-monthly-single-levels",
            access_method="cds_api",
        )
        session.commit()
        log("Loaded seasonal climate run %s", run.id)
        return run.id


def _load_projection(
    log: Log,
    place: dict,
    months: list[date],
    scenario: str,
    period: str,
    session_factory,
) -> int:
    start_year, end_year = (int(value) for value in period.split("-", 1))
    expected_months = {date(end_year, month, 1) for month in (3, 4, 5)}
    if set(months) != expected_months:
        raise ClimateServiceError("CLIMATE_PROJECTION_MONTHS_INVALID", 409)

    output_dir = (
        Path(os.getenv("CLIMATE_OUTPUT_DIR", DEFAULT_OUTDIR)) / "raw" / "isimip3b"
    )
    try:
        download = prepare_projection_records(
            ProjectionRequest(
                scenario=scenario,
                start_year=start_year,
                end_year=end_year,
                season_months=(3, 4, 5),
                bbox=place["bbox"],
                geometry=place["geometry"],
                admin_unit_code=place["code"],
                admin_unit_level=place["level"],
                boundary_version=place["boundary_version"],
                output_dir=output_dir,
            )
        )
    except Exception as error:
        detail = str(error)
        code = (
            detail.split(":", 1)[0]
            if detail.startswith("ISIMIP_")
            else "CLIMATE_PROJECTION_SOURCE_UNAVAILABLE"
        )
        raise ClimateServiceError(code, 503, detail) from error

    manifest = ProjectionManifest(
        dataset_family="ISIMIP3b",
        dataset_name="bias-adjusted atmospheric climate input data",
        source_version=download.source_version,
        source_uri="https://doi.org/10.48364/ISIMIP.842396.1",
        source_license="CC0 1.0",
        source_calendar="gregorian",
        source_variable="tasmax",
        source_unit="degC",
        scenario=scenario,
        approved_scenarios=APPROVED_SCENARIOS,
        model_member=download.ensemble_summary,
        bias_adjustment="W5E5 v2.0",
        downscaling_method="native 0.5 degree grid; no local downscaling",
        generated_at=datetime.now(timezone.utc),
        admin_unit_code=place["code"],
        admin_unit_level=place["level"],
        boundary_version=place["boundary_version"],
        projection_period_start=download.valid_from,
        projection_period_end=download.valid_to,
    )
    records = adapt_projection_months(
        manifest,
        [
            ProjectionMonthValue(period_month=month, monthly_mean_daily_tmax=value)
            for month, value in sorted(download.values_c.items())
        ],
    )
    with session_factory() as session:
        admin_unit = session.get(AdminUnit, place["id"])
        assert admin_unit is not None
        run = load_monthly_climate_records(
            session,
            admin_unit=admin_unit,
            records=records,
            raw_object_uri=download.raw_object_uri,
            raw_object_hash=download.raw_object_hash,
            provider="Inter-Sectoral Impact Model Intercomparison Project",
            product="ISIMIP3b InputData bias-adjusted tasmax",
            access_method="isimip_files_api_v2",
        )
        session.commit()
        log("Loaded ISIMIP3b projection run %s for %s %s", run.id, scenario, period)
        return run.id


def _place_snapshot(admin_unit: AdminUnit) -> dict:
    coordinates = (
        admin_unit.bbox_north,
        admin_unit.bbox_west,
        admin_unit.bbox_south,
        admin_unit.bbox_east,
    )
    if any(value is None for value in coordinates):
        raise ClimateServiceError("CLIMATE_PLACE_BBOX_MISSING", 409)
    if admin_unit.boundary is None:
        raise ClimateServiceError("CLIMATE_PLACE_BOUNDARY_MISSING", 409)
    boundary = admin_unit.boundary
    if isinstance(boundary, str):
        geometry = json.loads(boundary)
    else:
        geometry = mapping(to_shape(boundary))
    return {
        "id": admin_unit.id,
        "code": admin_unit.code,
        "name": admin_unit.name,
        "level": admin_unit.level,
        "bbox": coordinates,
        "geometry": geometry,
        "boundary_version": admin_unit.boundary_version or "unknown",
        "country_preset": admin_unit.geography.slug,
        "geography_id": admin_unit.app_geography_id,
        "country_code": (
            admin_unit.app_geography.country_code if admin_unit.app_geography else None
        ),
    }


def _write_provider_output(slug, df, meta, start_year, end_year):
    outdir = Path(os.getenv("CLIMATE_OUTPUT_DIR", DEFAULT_OUTDIR))
    outdir.mkdir(parents=True, exist_ok=True)
    table_path, meta_path = output_paths(
        outdir,
        district=slug,
        start_year=start_year,
        end_year=end_year,
        table_format="csv",
    )
    write_table(df, table_path, "csv")
    write_json(meta, meta_path)
    return table_path, meta_path


def _selected_row_needs_live_refresh(row, source_as_of: datetime) -> bool:
    _, run, _, _ = row
    if run.data_label.value == "sample" or run.quality_status == "sample":
        return True
    if run.fresh_until is None:
        return True
    fresh_until = run.fresh_until
    if fresh_until.tzinfo is None:
        fresh_until = fresh_until.replace(tzinfo=timezone.utc)
    return fresh_until < source_as_of


def _acquisition_identity(
    place: dict,
    *,
    source_class: str,
    months: list[date],
    **values,
) -> dict[str, object]:
    return {
        "contract": "chart-climate-acquisition-v1",
        "admin_unit_id": place["id"],
        "admin_unit_code": place["code"],
        "boundary_version": place["boundary_version"],
        "source_class": source_class,
        "months": sorted(month.isoformat() for month in months),
        **values,
    }
