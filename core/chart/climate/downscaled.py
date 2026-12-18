"""Daily temperature for a place from two sources, side by side.

CHART's own series is the ERA5 daily maximum the worker ingested
(``district_climate_day``). The second is the Expert Analytics downscaled
service, read live over HTTP: its regions are Kenya constituencies and
Madhya Pradesh sub-districts, so a CHART county or district is the
pixel-weighted mean of its sub-regions (``expert_analytics_regions.json``).
Kelvin becomes Celsius here. ``EXPERT_ANALYTICS_API_URL`` unset turns the
second source off.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from chart.shared.db.models import DistrictClimateDay

from .daily_windows import DAILY_VARIABLE

TIMEOUT_SECONDS = 20.0
#: Daily maximum when the service has it, otherwise the daily mean.
VARIABLES = ("temperature_2m_max", "temperature_2m")
KELVIN = 273.15


@dataclass
class DownscaledDay:
    date: date
    mean_c: float
    min_c: float
    max_c: float


@dataclass
class DownscaledSeries:
    variable: str
    status: str
    sub_regions: int
    days: list[DownscaledDay] = field(default_factory=list)


class DownscalingUnavailable(Exception):
    """The service is off, unknown for this place, or did not answer."""


def service_url() -> str:
    return os.environ.get("EXPERT_ANALYTICS_API_URL", "").rstrip("/")


def _normalise(name: str) -> str:
    return " ".join(re.sub(r"[\W_]+", " ", name.casefold()).split())


@lru_cache(maxsize=1)
def _regions() -> dict[str, list[str]]:
    path = Path(__file__).with_name("expert_analytics_regions.json")
    return json.loads(path.read_text())["parents"]


def sub_regions_for(place_name: str) -> list[str]:
    """Expert Analytics region ids inside a CHART place, by its name.

    "Nairobi City" and "Nairobi County" both mean the parent "Nairobi"."""
    wanted = _normalise(place_name)
    regions = _regions()
    if wanted in regions:
        return regions[wanted]
    for suffix in (" city", " county", " district", " division"):
        if wanted.endswith(suffix) and wanted[: -len(suffix)] in regions:
            return regions[wanted[: -len(suffix)]]
    return []


def load_era5_days(
    session: Session, admin_unit_id: int, start: date, end: date
) -> list[tuple[date, float]]:
    """ERA5 daily maxima for the window, newest climate run per date."""
    rows = session.scalars(
        select(DistrictClimateDay).where(
            DistrictClimateDay.admin_unit_id == admin_unit_id,
            DistrictClimateDay.variable == DAILY_VARIABLE,
            DistrictClimateDay.period_date >= start,
            DistrictClimateDay.period_date <= end,
        )
    )
    by_date: dict[date, DistrictClimateDay] = {}
    for row in rows:
        current = by_date.get(row.period_date)
        if current is None or row.climate_run_id > current.climate_run_id:
            by_date[row.period_date] = row
    return [(key, float(by_date[key].value)) for key in sorted(by_date)]


async def _available_variable(client: httpx.AsyncClient, start: date, end: date) -> str:
    for variable in VARIABLES:
        response = await client.get(
            "/api/v1/climate/dates", params={"variable": variable}
        )
        response.raise_for_status()
        for period in response.json().get("periods", []):
            if (
                period["start"] <= end.isoformat()
                and period["end"] >= start.isoformat()
            ):
                return variable
    raise DownscalingUnavailable("no downscaled days in this window")


async def _region_series(
    client: httpx.AsyncClient, variable: str, region_id: str, start: date, end: date
) -> list[dict]:
    response = await client.get(
        "/api/v1/climate/region/series",
        params={
            "variable": variable,
            "region_id": region_id,
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
        },
    )
    response.raise_for_status()
    return response.json()["days"]


async def fetch_downscaled(place_name: str, start: date, end: date) -> DownscaledSeries:
    base = service_url()
    if not base:
        raise DownscalingUnavailable("EXPERT_ANALYTICS_API_URL is not set")
    regions = sub_regions_for(place_name)
    if not regions:
        raise DownscalingUnavailable(f"no downscaled regions for {place_name}")
    try:
        async with httpx.AsyncClient(base_url=base, timeout=TIMEOUT_SECONDS) as client:
            variable = await _available_variable(client, start, end)
            series = await asyncio.gather(
                *(_region_series(client, variable, rid, start, end) for rid in regions)
            )
    except httpx.HTTPError as error:
        raise DownscalingUnavailable(f"Expert Analytics service: {error}") from error

    # Pixel-weighted mean of the sub-regions, per date.
    totals: dict[str, list[float]] = {}
    statuses: set[str] = set()
    for days in series:
        for day in days:
            if day.get("mean") is None:
                continue
            weight = float(day.get("pixel_count") or 1)
            bucket = totals.setdefault(day["date"], [0.0, 0.0, 0.0, 0.0])
            bucket[0] += weight
            bucket[1] += weight * float(day["mean"])
            bucket[2] += weight * float(day["min"])
            bucket[3] += weight * float(day["max"])
            statuses.add(day.get("status", "provisional"))
    days_out = [
        DownscaledDay(
            date=date.fromisoformat(key),
            mean_c=round(w_mean / weight - KELVIN, 2),
            min_c=round(w_min / weight - KELVIN, 2),
            max_c=round(w_max / weight - KELVIN, 2),
        )
        for key, (weight, w_mean, w_min, w_max) in sorted(totals.items())
        if weight
    ]
    return DownscaledSeries(
        variable=variable,
        status="provisional" if "provisional" in statuses else "final",
        sub_regions=len(regions),
        days=days_out,
    )
