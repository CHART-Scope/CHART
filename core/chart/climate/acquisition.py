"""What the scheduled acquisition job should fetch from Copernicus.

The worker on the host asks Copernicus for one country-sized box per month,
and looks in the ERA5 mirror (``ERA5_MIRROR_URL``) first. This plan tells a
job running elsewhere (GitHub Actions, ``era5_heat.mirror``) the same boxes,
dataset and months, with each request's cache key, so what it uploads is
exactly what the worker will look for.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from era5_heat.cds_client import acquisition_bbox, cache_key
from sqlalchemy import select
from sqlalchemy.orm import Session

from chart.shared.db.models import AdminUnit, AppGeography

from .country_pull import PRODUCTS, configured_areas, country_envelope
from .ingestion_jobs import (
    ERA5_PUBLICATION_LAG_DAYS,
    TOP_UP_MONTHS,
    recent_complete_months,
)

#: The product the worker's automatic top-ups use.
PRODUCT = "era5"


@dataclass
class PlannedRequest:
    year: int
    months: list[int]
    cache_key: str


@dataclass
class CountryPlan:
    country_code: str
    dataset: str
    bbox: dict[str, float]
    requests: list[PlannedRequest]


@dataclass
class AcquisitionPlan:
    generated_on: date
    lag_days: int
    months: list[str]
    countries: list[CountryPlan]


def _countries(session: Session) -> list[str]:
    rows = session.scalars(
        select(AppGeography.country_code)
        .join(AdminUnit, AdminUnit.app_geography_id == AppGeography.id)
        .where(AdminUnit.boundary.is_not(None))
        .distinct()
        .order_by(AppGeography.country_code)
    )
    return [str(code) for code in rows]


def build_plan(session: Session, today: date | None = None) -> AcquisitionPlan:
    today = today or date.today()
    months = recent_complete_months(today, count=TOP_UP_MONTHS)
    dataset = PRODUCTS[PRODUCT].dataset
    countries: list[CountryPlan] = []
    for code in _countries(session):
        units = configured_areas(session, code)
        try:
            box = acquisition_bbox(country_envelope(units), dataset)
        except ValueError:
            continue
        by_year: dict[int, list[int]] = {}
        for month in months:
            by_year.setdefault(month.year, []).append(month.month)
        countries.append(
            CountryPlan(
                country_code=code,
                dataset=dataset,
                bbox={"north": box[0], "west": box[1], "south": box[2], "east": box[3]},
                requests=[
                    PlannedRequest(
                        year=year,
                        months=sorted(items),
                        cache_key=cache_key(year, box, tuple(sorted(items)), dataset),
                    )
                    for year, items in sorted(by_year.items())
                ],
            )
        )
    return AcquisitionPlan(
        generated_on=today,
        lag_days=ERA5_PUBLICATION_LAG_DAYS,
        months=[m.strftime("%Y-%m") for m in months],
        countries=countries,
    )
