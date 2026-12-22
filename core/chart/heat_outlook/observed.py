"""Kenya's heat-attributable share for an observed month, from ERA5.

The published tables (``service.py``) answer "what does a typical month of a
future period look like". This module answers "what did this month look
like": it reads the ERA5 temperatures CHART already ingests for every county,
moves them onto the scale the models were fitted on, and scores them with
the modeller's DLNM (``dlnm.py``).

Scale. The models were fitted on a 0.1 deg C daily Tmax product (the
hand-over's ``Kenya_Combined_rasters``), not on ERA5. Over 2011-2020 ERA5 runs
warmer than it, by about 1 deg C on average and by 2.6 deg C in Baringo (up to
4 deg C in some months), so scoring raw ERA5 would overstate heat risk. Each ERA5 value is
therefore shifted by a fixed offset per county and calendar month: the
model-scale 2011-2020 mean Tmax for that month (the modeller's typical-month
table, mean of its three scenarios) minus ERA5's own 2011-2020 mean. Only
ERA5's departure from its own climate is used, which is what an anomaly
method keeps. ``publish.py --era5-climatology`` writes the offsets.

Low birth weight: births in month M are scored on the calibrated monthly
mean Tmax of M and the eight months before it (lag 0 is the birth month).
Under-five: every day of M is scored on that day and the three before it,
relative to the county's 1991-2020 mean daily Tmax, and the month is the
mean of the daily attributable shares - the same ``trailing_window_mean``
reduction the India under-five path uses.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from calendar import monthrange
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from chart.risk.schemas import MapResponse
from chart.risk.service import load_map_view
from chart.shared.db.models import (
    AdminUnit,
    AppGeography,
    ClimateRun,
    DataLabel,
    DistrictClimate,
    DistrictClimateDay,
)

from . import dlnm
from .schemas import ObservedEstimate, ObservedInput, ObservedMonth, ObservedResponse
from .service import (
    DEFAULT_SELECTOR,
    LBW_OUTCOME,
    OUTCOMES,
    THIN_DATA,
    THIN_DATA_SHARE_PERCENT,
    Option,
    OutlookNotAvailable,
    OutlookRestriction,
    OutlookSelectionInvalid,
    _ratio,
    _selector_note,
    ViewTurnedOff,
    _shown,
    enabled_views,
    model_selector_options,
    _calibrated,
    outlook_release,
)

MONTHLY_VARIABLE = "tmax_monthly_mean_c"
DAILY_VARIABLE = "tmax_c"
OBSERVED_LABELS = (DataLabel.observed, DataLabel.reanalysis)
LBW_LAGS = 9
U5_LAGS = 4
KENYA = "geo-ke"
#: Share of counties (percent) that must score a month for Kenya to show it.
NATIONAL_COVERAGE = 50


class ObservedNotCalibrated(LookupError):
    """The release has no ERA5 offsets, so no observed month can be scored."""


@dataclass(frozen=True)
class Calibration:
    offsets: dict[str, list[float]]
    u5_reference: dict[str, float]
    note: str


@dataclass(frozen=True)
class CountyMonth:
    value_percent: float
    low_percent: float
    high_percent: float
    thin_data: bool
    inputs: list[ObservedInput]


@lru_cache(maxsize=4)
def calibration(release: str) -> Calibration:
    path = dlnm.release_dir(release) / "calibration.json"
    if not path.is_file():
        raise ObservedNotCalibrated(release)
    document = json.loads(path.read_text())
    # Counties and constituencies, each calibrated from its own temperatures.
    areas = {**document["counties"], **document.get("constituencies", {})}
    return Calibration(
        offsets={key: value["offset_c"] for key, value in areas.items()},
        u5_reference={
            key: value["u5_reference_tmax_c"] for key, value in areas.items()
        },
        note=document["note"],
    )


def load_observed(
    session: Session,
    geography_id: str,
    outcome: str,
    *,
    month: str | None = None,
    selector: str | None = None,
    restriction: OutlookRestriction | None = None,
) -> ObservedResponse:
    if restriction is not None and not restriction.allows("observed"):
        raise ViewTurnedOff("observed")
    release = outlook_release()
    units = _units(session, geography_id, outcome)
    selectors, selector = _resolve_selector(outcome, release, selector, restriction)
    scored = _score_units(session, units, outcome, selector, release)
    available = _available(scored)
    if month is not None and month not in available:
        raise OutlookSelectionInvalid(month)
    chosen = month or _default_month(
        session, geography_id, outcome, selector, release, available
    )

    estimate = None
    inputs: list[ObservedInput] = []
    if chosen is not None:
        values = [
            by_month[chosen] for by_month in scored.values() if chosen in by_month
        ]
        estimate = _estimate(outcome, selector, values, release)
        if len(units) == 1:
            inputs = values[0].inputs

    history = [
        ObservedMonth(
            month=key,
            value_percent=_estimate(
                outcome,
                selector,
                [by_month[key] for by_month in scored.values() if key in by_month],
                release,
            ).value_percent,
        )
        for key in available
    ]
    level = "country" if geography_id == KENYA else units[0].level
    return ObservedResponse(
        geography_id=geography_id,
        place=(
            "Kenya"
            if geography_id == KENYA
            else f"{units[0].name} County" if level == "county" else units[0].name
        ),
        level=level,
        outcome=outcome,
        release=release,
        selectors=selectors,
        selector=selector,
        selector_note=_selector_note(outcome, selector, selectors),
        month=chosen,
        refreshed_on=era5_refreshed_on(
            session, [unit.id for unit in units], outcome, chosen
        ),
        available_months=available,
        estimate=estimate,
        inputs=inputs,
        history=history,
        reference_note=_reference_note(outcome, release),
        calibration_note=calibration(release).note,
        data_modes=enabled_views(restriction),
    )


def load_observed_map(
    session: Session,
    geography_id: str,
    outcome: str,
    *,
    month: str | None = None,
    selector: str | None = None,
    restriction: OutlookRestriction | None = None,
) -> MapResponse:
    """Frame the selected place; shade only exactly calibrated county areas."""

    if restriction is not None and not restriction.allows("observed"):
        raise ViewTurnedOff("observed")
    release = outlook_release()
    _, selector = _resolve_selector(outcome, release, selector, restriction)
    units = _frame_units(session, geography_id, outcome)
    scored = _score_units(session, units, outcome, selector, release)
    # Any month one county can score may be mapped: a county's newest month
    # is often newer than Kenya's, and the map shows the others as missing.
    any_county = sorted({key for by_month in scored.values() for key in by_month})
    national = _available(scored)
    chosen = month or (national[-1] if national else None)
    if month is not None and month not in any_county:
        raise OutlookSelectionInvalid(month)

    # Drill-down uses the same hierarchy as projections. Constituencies keep
    # their own outlines and missing values; a county's calibrated estimate
    # belongs only to that county, never to each of its children.
    frame = load_map_view(
        session, geography_id, chosen, outcome=outcome, with_values=False
    )
    by_geography = {unit.app_geography_id: scored[unit.id] for unit in units}
    for area in frame.areas:
        value = by_geography.get(area.geography_id or "", {}).get(chosen or "")
        area.odds_ratio = None
        area.value_percent = None
        area.on_training_support = None
        if value is None:
            area.missing_reason = (
                "not_reported" if area.geography_id in by_geography else "no_model"
            )
            continue
        estimate = _estimate(outcome, selector, [value], release)
        area.value_percent = estimate.value_percent
        area.missing_reason = (
            None if estimate.value_percent is not None else "no_excess"
        )
        area.odds_ratio = estimate.ratio.value if estimate.ratio else None
        area.on_training_support = not estimate.thin_data
    frame.metric = "heat_attributable_share_observed_month"
    return frame


def _default_month(
    session: Session,
    geography_id: str,
    outcome: str,
    selector: str,
    release: str,
    available: list[str],
) -> str | None:
    """The newest month Kenya can show, when this place has it.

    A county's own newest month is often one few others have reached yet, so
    opening on it would leave the map beside it mostly empty.
    """

    if not available:
        return None
    if geography_id == KENYA:
        return available[-1]
    national = _score_units(
        session, _units(session, KENYA, outcome), outcome, selector, release
    )
    shared = [key for key in _available(national) if key in available]
    return shared[-1] if shared else available[-1]


def _available(scored: dict[int, dict[str, CountyMonth]]) -> list[str]:
    """Months that can be shown: for one county, any month it can score.

    For Kenya, a month most counties cannot score yet (the newest pull often
    reaches only a few) would stand for the country on a handful of them, so
    a national month needs at least half the counties.
    """

    counts: dict[str, int] = {}
    for by_month in scored.values():
        for key in by_month:
            counts[key] = counts.get(key, 0) + 1
    needed = (
        1 if len(scored) == 1 else max(1, -(-len(scored) * NATIONAL_COVERAGE // 100))
    )
    return sorted(key for key, count in counts.items() if count >= needed)


def _units(session: Session, geography_id: str, outcome: str) -> list[AdminUnit]:
    if outcome not in OUTCOMES:
        raise OutlookNotAvailable(geography_id)
    if geography_id == KENYA:
        query = select(AdminUnit).where(
            AdminUnit.level == "county",
            AdminUnit.app_geography_id.like(f"{KENYA}-%"),
        )
    elif geography_id.startswith(f"{KENYA}-"):
        query = select(AdminUnit).where(
            AdminUnit.level.in_(("county", "constituency")),
            AdminUnit.app_geography_id == geography_id,
        )
    else:
        raise OutlookNotAvailable(geography_id)
    units = list(session.scalars(query.order_by(AdminUnit.name)))
    if not units:
        raise OutlookNotAvailable(geography_id)
    return units


def _frame_units(session: Session, geography_id: str, outcome: str) -> list[AdminUnit]:
    """The areas a frame's map shows: Kenya's counties, a county's
    constituencies, or a constituency itself."""
    if geography_id == KENYA:
        return _units(session, KENYA, outcome)
    children = list(
        session.scalars(
            select(AdminUnit)
            .join(AppGeography, AppGeography.id == AdminUnit.app_geography_id)
            .where(AppGeography.parent_id == geography_id)
            .order_by(AdminUnit.name)
        )
    )
    return children or _units(session, geography_id, outcome)


def _resolve_selector(
    outcome: str,
    release: str,
    selector: str | None,
    restriction: OutlookRestriction | None,
) -> tuple[list[Option], str]:
    options = model_selector_options(outcome, release)
    if restriction is not None:
        options = [option for option in options if option.code in restriction.selectors]
    default = (restriction and restriction.default_selector) or DEFAULT_SELECTOR[
        outcome
    ]
    chosen = selector or default
    if chosen not in {option.code for option in options}:
        raise OutlookSelectionInvalid(chosen)
    return options, chosen


def _score_units(
    session: Session,
    units: list[AdminUnit],
    outcome: str,
    selector: str,
    release: str,
) -> dict[int, dict[str, CountyMonth]]:
    """Each county's scored months, from the cache when its climate is unchanged.

    Scoring is pure given the stored ERA5 and the release, and expensive:
    under-five scores every day of every county's history (about 350,000 DLNM
    evaluations for twenty years of Kenya), which took longer than the proxy
    allows. Results are kept per county until a new ERA5 run is stored.
    """
    version = (id(session.get_bind()), _climate_version(session))
    keys = {unit.id: (unit.id, outcome, selector, release, version) for unit in units}
    with _CACHE_LOCK:
        missing = [unit for unit in units if keys[unit.id] not in _SCORED]
    if missing:
        # One computation per request shape; concurrent callers wait for it.
        with _COMPUTE_LOCK:
            with _CACHE_LOCK:
                missing = [unit for unit in missing if keys[unit.id] not in _SCORED]
            if missing:
                # A restart keeps its scores: they are saved beside the models.
                path = _disk_path(outcome, selector, release, version[1])
                saved = _read_disk(path)
                fresh = {
                    unit.id: saved[unit.app_geography_id]
                    for unit in missing
                    if unit.app_geography_id in saved
                }
                todo = [unit for unit in missing if unit.id not in fresh]
                if todo:
                    computed = _compute_scores(
                        session, todo, outcome, selector, release
                    )
                    fresh.update(computed)
                    for unit in todo:
                        saved[unit.app_geography_id or ""] = computed.get(unit.id, {})
                    _write_disk(path, saved)
                with _CACHE_LOCK:
                    if any(key[4] != version for key in _SCORED):
                        # A new climate version retires every older entry.
                        for stale in [k for k in _SCORED if k[4] != version]:
                            del _SCORED[stale]
                    for unit in missing:
                        _SCORED[keys[unit.id]] = fresh.get(unit.id, {})
    with _CACHE_LOCK:
        return {unit.id: _SCORED[keys[unit.id]] for unit in units}


_SCORED: dict[tuple, dict[str, CountyMonth]] = {}
#: Places the background warmer scores per turn of the lock.
WARM_BATCH = 8


def _disk_path(outcome: str, selector: str, release: str, version: int) -> Path | None:
    """Where scores for one climate version are kept across restarts."""
    root = os.getenv("CHART_OBSERVED_CACHE_DIR") or (
        str(Path(os.environ["MODEL_CACHE_DIR"]) / "observed-scores")
        if os.getenv("MODEL_CACHE_DIR")
        else None
    )
    if not root:
        return None
    return Path(root) / f"{release}-{outcome}-{selector}-{version}.json"


def _read_disk(path: Path | None) -> dict[str, dict[str, CountyMonth]]:
    if path is None or not path.is_file():
        return {}
    try:
        document = json.loads(path.read_text())
        return {
            geography_id: {
                month: CountyMonth(
                    value_percent=item["value_percent"],
                    low_percent=item["low_percent"],
                    high_percent=item["high_percent"],
                    thin_data=item["thin_data"],
                    inputs=[ObservedInput(**row) for row in item["inputs"]],
                )
                for month, item in months.items()
            }
            for geography_id, months in document.items()
        }
    except (OSError, ValueError, KeyError, TypeError):
        logger.warning("observed score file %s unreadable; rescoring", path)
        return {}


def _write_disk(path: Path | None, scores: dict[str, dict[str, CountyMonth]]) -> None:
    if path is None:
        return
    document = {
        geography_id: {
            month: {
                "value_percent": item.value_percent,
                "low_percent": item.low_percent,
                "high_percent": item.high_percent,
                "thin_data": item.thin_data,
                "inputs": [row.model_dump() for row in item.inputs],
            }
            for month, item in months.items()
        }
        for geography_id, months in scores.items()
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{os.getpid()}.partial")
        temporary.write_text(json.dumps(document))
        os.replace(temporary, path)
    except OSError:
        logger.warning("observed scores not saved to %s", path, exc_info=True)


_CACHE_LOCK = threading.Lock()
_COMPUTE_LOCK = threading.Lock()
logger = logging.getLogger(__name__)


def _climate_version(session: Session) -> int:
    """The newest observed ERA5 run; ERA5-Land context runs do not count."""
    return (
        session.scalar(
            select(func.max(ClimateRun.id)).where(
                ClimateRun.data_label.in_(OBSERVED_LABELS),
                or_(
                    ClimateRun.resolution.is_(None),
                    ~ClimateRun.resolution.like("ERA5-Land%"),
                ),
            )
        )
        or 0
    )


def _compute_scores(
    session: Session,
    units: list[AdminUnit],
    outcome: str,
    selector: str,
    release: str,
) -> dict[int, dict[str, CountyMonth]]:
    cal = calibration(release)
    if outcome == LBW_OUTCOME:
        monthly = _monthly_tmax(session, [unit.id for unit in units])
        return {
            unit.id: _score_lbw(monthly.get(unit.id, {}), cal, unit, selector, release)
            for unit in units
        }
    daily = _daily_tmax(session, [unit.id for unit in units])
    return {
        unit.id: _score_u5(daily.get(unit.id, {}), cal, unit, selector, release)
        for unit in units
    }


def warm_observed_cache(get_factory, *, interval_seconds: float = 600) -> None:
    """Keep Kenya's default observed views scored, so no visitor waits for it.

    Runs forever in a daemon thread: scores every county for each outcome's
    default selector, then rechecks every ``interval_seconds`` and rescores
    only after a new ERA5 run (the cache key changes).
    """
    while True:
        try:
            if _calibrated():
                release = outlook_release()
                # Resolved here, not at startup: a database that is not
                # reachable yet must never stop the API from starting.
                with get_factory()() as session:
                    # Counties and constituencies, so every map opens warm.
                    units = _units(session, KENYA, LBW_OUTCOME) + list(
                        session.scalars(
                            select(AdminUnit).where(
                                AdminUnit.level == "constituency",
                                AdminUnit.app_geography_id.like(f"{KENYA}-%"),
                            )
                        )
                    )
                    for outcome, selector in DEFAULT_SELECTOR.items():
                        started = time.monotonic()
                        # Small batches: a visitor's request waits for one
                        # batch at most, not for every place in Kenya.
                        for first in range(0, len(units), WARM_BATCH):
                            _score_units(
                                session,
                                units[first : first + WARM_BATCH],
                                outcome,
                                selector,
                                release,
                            )
                        logger.info(
                            "observed cache warm: %s/%s in %.1fs",
                            outcome,
                            selector,
                            time.monotonic() - started,
                        )
        except Exception:  # noqa: BLE001 - warming must never stop the API
            logger.exception("observed cache warm failed; retrying later")
        time.sleep(interval_seconds)


def start_observed_cache_warmer(get_factory) -> threading.Thread:
    thread = threading.Thread(
        target=warm_observed_cache,
        args=(get_factory,),
        name="observed-cache-warmer",
        daemon=True,
    )
    thread.start()
    return thread


def _score_lbw(
    by_month: dict[date, float],
    cal: Calibration,
    unit: AdminUnit,
    window: str,
    release: str,
) -> dict[str, CountyMonth]:
    offsets = cal.offsets.get(unit.app_geography_id or "")
    if offsets is None:
        return {}
    model = dlnm.lbw_model(release)
    p99 = float(model.meta["tmax_percentiles"]["99%"])
    out: dict[str, CountyMonth] = {}
    for target in sorted(by_month):
        months = [_months_before(target, lag) for lag in range(LBW_LAGS)]
        if any(month not in by_month for month in months):
            continue
        scale = [by_month[month] + offsets[month.month - 1] for month in months]
        score = model.score(scale, window)
        rr = (
            dlnm.or_to_rr(value, model.p0)
            for value in (score.ratio, score.ratio_low, score.ratio_high)
        )
        value, low, high = (100 * (1 - 1 / ratio) for ratio in rr)
        used = [scale[lag] for lag in model.lags(window)]
        out[target.strftime("%Y-%m")] = CountyMonth(
            value_percent=value,
            low_percent=low,
            high_percent=high,
            thin_data=_thin(used, p99),
            inputs=[
                ObservedInput(
                    label=month.strftime("%b %Y"),
                    era5_c=round(by_month[month], 2),
                    model_scale_c=round(scale[lag], 2),
                    counted=lag in model.lags(window),
                )
                for lag, month in enumerate(months)
            ],
        )
    return out


def _score_u5(
    by_day: dict[date, float],
    cal: Calibration,
    unit: AdminUnit,
    name: str,
    release: str,
) -> dict[str, CountyMonth]:
    key = unit.app_geography_id or ""
    offsets, reference = cal.offsets.get(key), cal.u5_reference.get(key)
    if offsets is None or reference is None:
        return {}
    models = dlnm.u5_models(release)
    p99 = float(models.meta["tmax_percentiles"]["99%"])
    out: dict[str, CountyMonth] = {}
    for first in sorted({day.replace(day=1) for day in by_day}):
        days = [
            first + timedelta(days=n)
            for n in range(monthrange(first.year, first.month)[1])
        ]
        window = [days[0] - timedelta(days=n) for n in range(U5_LAGS - 1, 0, -1)] + days
        if any(day not in by_day for day in window):
            continue
        scale = {day: by_day[day] + offsets[day.month - 1] for day in window}
        shares = []
        for day in days:
            lags = [scale[day - timedelta(days=lag)] for lag in range(U5_LAGS)]
            score = models.score(lags, reference, name, "heat")
            shares.append(
                tuple(
                    100 * (1 - 1 / ratio)
                    for ratio in (score.ratio, score.ratio_low, score.ratio_high)
                )
            )
        month_values = [scale[day] for day in days]
        out[first.strftime("%Y-%m")] = CountyMonth(
            value_percent=_mean(share[0] for share in shares),
            low_percent=_mean(share[1] for share in shares),
            high_percent=_mean(share[2] for share in shares),
            thin_data=_thin(month_values, p99),
            inputs=[
                ObservedInput(
                    label="Mean daily max",
                    era5_c=round(_mean(by_day[day] for day in days), 2),
                    model_scale_c=round(_mean(month_values), 2),
                    counted=True,
                ),
                ObservedInput(
                    label=f"Days above the {reference:.1f} °C reference",
                    era5_c=None,
                    model_scale_c=float(
                        sum(value > reference for value in month_values)
                    ),
                    counted=True,
                ),
            ],
        )
    return out


def _estimate(
    outcome: str, selector: str, values: list[CountyMonth], release: str
) -> ObservedEstimate:
    """One estimate from one county, or the mean of the counties of Kenya."""

    value = _mean(item.value_percent for item in values)
    low = _mean(item.low_percent for item in values)
    high = _mean(item.high_percent for item in values)
    thin = (
        100 * sum(item.thin_data for item in values) / len(values)
        > THIN_DATA_SHARE_PERCENT
    )
    shown = _shown(outcome, selector, "heat", value, low, high)
    if thin and shown["message"] is None:
        shown["message"] = THIN_DATA
    document = {"outcome": outcome, "p0": dlnm.lbw_model(release).p0}
    ratio = _ratio(document, {"value_pct": value, "low_pct": low, "high_pct": high})
    return ObservedEstimate(
        value_percent=_rounded(shown["value_percent"]),
        low_percent=_rounded(shown["low_percent"]),
        high_percent=_rounded(shown["high_percent"]),
        message=shown["message"],
        ratio=ratio,
        thin_data=thin,
        counties=len(values),
    )


def _monthly_tmax(
    session: Session, unit_ids: list[int]
) -> dict[int, dict[date, float]]:
    rows = session.execute(
        select(
            DistrictClimate.admin_unit_id,
            DistrictClimate.period_month,
            DistrictClimate.value,
            DistrictClimate.observed_days,
            DistrictClimate.expected_days,
            ClimateRun.generated_at,
            ClimateRun.id,
        )
        .join(ClimateRun, ClimateRun.id == DistrictClimate.climate_run_id)
        .where(
            DistrictClimate.admin_unit_id.in_(unit_ids),
            DistrictClimate.variable == MONTHLY_VARIABLE,
            ClimateRun.data_label.in_(OBSERVED_LABELS),
        )
    ).all()
    # A partial month is not a month: the reanalysis rule of input_windows.
    complete = [
        row
        for row in rows
        if row.expected_days and row.observed_days == row.expected_days
    ]
    return _latest(complete, "period_month")


def _daily_tmax(session: Session, unit_ids: list[int]) -> dict[int, dict[date, float]]:
    rows = session.execute(
        select(
            DistrictClimateDay.admin_unit_id,
            DistrictClimateDay.period_date,
            DistrictClimateDay.value,
            ClimateRun.generated_at,
            ClimateRun.id,
        )
        .join(ClimateRun, ClimateRun.id == DistrictClimateDay.climate_run_id)
        .where(
            DistrictClimateDay.admin_unit_id.in_(unit_ids),
            DistrictClimateDay.variable == DAILY_VARIABLE,
            ClimateRun.data_label.in_(OBSERVED_LABELS),
        )
    ).all()
    return _latest(rows, "period_date")


def era5_refreshed_on(
    session: Session, unit_ids: list[int], outcome: str, month: str | None
) -> date | None:
    """The day the ERA5 behind an observed month was last refreshed.

    Reads the rows the outcome's model reads (monthly for low birth weight,
    daily for under-five) with the same rules: observed runs only, and no
    partial month.
    """
    if month is None:
        return None
    first = date.fromisoformat(f"{month}-01")
    query = select(func.max(ClimateRun.generated_at)).where(
        ClimateRun.data_label.in_(OBSERVED_LABELS)
    )
    if outcome == LBW_OUTCOME:
        query = query.join(
            DistrictClimate, DistrictClimate.climate_run_id == ClimateRun.id
        ).where(
            DistrictClimate.admin_unit_id.in_(unit_ids),
            DistrictClimate.variable == MONTHLY_VARIABLE,
            DistrictClimate.period_month == first,
            DistrictClimate.observed_days == DistrictClimate.expected_days,
        )
    else:
        last = first.replace(day=monthrange(first.year, first.month)[1])
        query = query.join(
            DistrictClimateDay, DistrictClimateDay.climate_run_id == ClimateRun.id
        ).where(
            DistrictClimateDay.admin_unit_id.in_(unit_ids),
            DistrictClimateDay.variable == DAILY_VARIABLE,
            DistrictClimateDay.period_date.between(first, last),
        )
    refreshed = session.scalar(query)
    if refreshed is None:
        return None
    if refreshed.tzinfo is not None:
        refreshed = refreshed.astimezone(timezone.utc)
    return refreshed.date()


def _latest(rows: Iterable, period: str) -> dict[int, dict[date, float]]:
    """The newest run's value for each unit and period."""

    newest: dict[tuple[int, date], tuple] = {}
    for row in rows:
        key = (row.admin_unit_id, getattr(row, period))
        rank = (row.generated_at is not None, row.generated_at, row.id)
        if key not in newest or rank > newest[key][0]:
            newest[key] = (rank, row.value)
    out: dict[int, dict[date, float]] = {}
    for (unit_id, when), (_, value) in newest.items():
        out.setdefault(unit_id, {})[when] = float(value)
    return out


def _months_before(month: date, count: int) -> date:
    index = month.year * 12 + month.month - 1 - count
    return date(index // 12, index % 12 + 1, 1)


def _thin(values: list[float], p99: float) -> bool:
    share = 100 * sum(value > p99 for value in values) / len(values)
    return share > THIN_DATA_SHARE_PERCENT


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def _mean(values: Iterable[float]) -> float:
    items = list(values)
    return sum(items) / len(items)


def _reference_note(outcome: str, release: str) -> str:
    if outcome == LBW_OUTCOME:
        mmt = dlnm.lbw_model(release).mmt
        return (
            "Births in the chosen month, scored on the mean daily maximum "
            "temperature of that month and the eight before it. Only months "
            f"warmer than the national minimum-risk temperature ({mmt:.1f} °C) "
            "count."
        )
    return (
        "Each day of the month scored on that day and the three before it, "
        "against the area's own 1991–2020 mean daily maximum; the month is "
        "the mean of its days."
    )
