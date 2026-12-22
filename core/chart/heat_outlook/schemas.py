"""Response shapes for the Kenya heat outlook."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel


class Option(BaseModel):
    code: str
    label: str
    exploratory: bool = False


class ObservedCapability(BaseModel):
    source: Literal["outlook", "monthly"] | None = None
    release: str | None = None
    reason: str | None = None
    model_area_name: str | None = None
    batch_enabled: bool = False


class OutlookCapabilities(BaseModel):
    published: bool
    data_modes: list[str]
    level: str | None = None
    projection_release: str | None = None
    observed: ObservedCapability


class OddsRatio(BaseModel):
    value: float
    low: float
    high: float
    at_tmax_c: float


class MonthPart(BaseModel):
    side: Literal["heat", "cool", "total"]
    value_percent: float | None
    low_percent: float | None
    high_percent: float | None
    message: str | None = None


class OutlookMonth(BaseModel):
    month: int
    tmax_c: float | None
    parts: list[MonthPart]
    odds_ratio: OddsRatio | None = None


class Ratio(BaseModel):
    """The ratio behind a period's attributable share, with its 95% CI.

    Converted from the modeller's share and its CI bounds (a monotonic
    transform, so the bounds stay bounds): LBW reports an odds ratio, under-five
    a risk ratio. Shown even when the share is suppressed, as the guides ask.
    """

    kind: Literal["odds_ratio", "risk_ratio"]
    value: float
    low: float
    high: float
    precision: Literal["high", "moderate", "low"]


class PeriodPart(MonthPart):
    gcm_min_percent: float | None
    gcm_max_percent: float | None
    change_pp: float | None
    change_low_pp: float | None
    change_high_pp: float | None
    share_above_p99_percent: float | None
    thin_data: bool
    ratio: Ratio | None = None


class OutlookPeriod(BaseModel):
    period: str
    label: str
    is_baseline: bool
    parts: list[PeriodPart]


class OfficialHeatSeason(BaseModel):
    """The country's heat season as its meteorological department defines it."""

    label: str
    months: list[int]
    peak_month: int
    source_name: str
    source_uri: str


class PeakSeason(BaseModel):
    """The three consecutive months of the period with the highest heat share.

    Ranked by health share, not temperature, so it is not the weather heat
    season: for LBW the months are birth months, whose pregnancies were
    exposed to the heat of earlier months. The share is the mean of the three
    months' typical-month shares; the range is the spread of the climate
    models, not a confidence interval.
    """

    months: list[int]
    label: str
    part: MonthPart
    gcm_min_percent: float | None
    gcm_max_percent: float | None


class HeatOutlookResponse(BaseModel):
    geography_id: str
    place: str
    level: str
    outcome: str
    release: str
    source_uri: str
    metadata_note: str | None = None
    baseline_period: str
    reference_note: str
    scenarios: list[Option]
    periods: list[Option]
    selectors: list[Option]
    scenario: str
    period: str
    selector: str
    selector_note: str | None
    months: list[OutlookMonth]
    period_summary: list[OutlookPeriod]
    peak_season: PeakSeason | None = None
    #: The heat share over the place's heat season as configured in Settings
    #: (its own, an ancestor's or the official season), not ranked by share.
    heat_season_share: PeakSeason | None = None
    heat_season: OfficialHeatSeason | None = None
    data_modes: list[str] = ["observed", "projection"]


class ObservedInput(BaseModel):
    """One temperature behind an observed estimate, before and after calibration."""

    label: str
    era5_c: float | None
    model_scale_c: float
    counted: bool


class ObservedEstimate(MonthPart):
    side: Literal["heat", "cool", "total"] = "heat"
    ratio: Ratio | None = None
    thin_data: bool
    counties: int


class ObservedMonth(BaseModel):
    month: str
    value_percent: float | None


class ObservedResponse(BaseModel):
    geography_id: str
    place: str
    level: str
    outcome: str
    release: str
    selectors: list[Option]
    selector: str
    selector_note: str | None
    month: str | None
    #: The day (UTC) the ERA5 temperatures held for ``month`` were last
    #: refreshed; None without a month or when the run recorded no date.
    refreshed_on: date | None = None
    available_months: list[str]
    estimate: ObservedEstimate | None
    inputs: list[ObservedInput]
    history: list[ObservedMonth]
    reference_note: str
    calibration_note: str
    data_modes: list[str]
