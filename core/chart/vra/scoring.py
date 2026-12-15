"""CEEW's VRA method ("ceew-v1") as plain functions over numbers.

No FastAPI, Dagster or database imports: the service gathers the latest value
per indicator and area, calls :func:`score`, and stores what comes back.

Recipe, as in CEEW's VRA workbook (also in core/chart/vra/README.md):

1. Each indicator is min-max scaled across the areas that have it:
   (x - min) / (max - min), or (max - x) / (max - min) where it runs against
   its component. A constant indicator scores 1. Blanks stay blank.
   Hazard, exposure and sensitivity scores point towards risk; adaptive
   capacity scores point towards capacity.
2. A component is the weighted sum of the indicator scores an area has
   (weights default to 1), min-max scaled again across the areas. An area with
   none of a component's indicators has no score for it.
3. Vulnerability V = (S + a) / (AC + b) with a = 0.001, b = 0.01.
4. Risk = (H + a) x (E + a) x V, then min-max scaled to 0-1.
5. Areas are ranked by risk (1 = highest) and split into five quantile
   classes, very high to very low. Each component is classed the same way.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

METHOD_VERSION = "ceew-v1"
COMPONENTS = ("hazard", "exposure", "sensitivity", "adaptive_capacity")
#: Highest first: class 0 holds the top fifth of areas.
CLASSES = ("very_high", "high", "moderate", "low", "very_low")
OFFSET_A = 0.001
OFFSET_B = 0.01
DRIVER_THRESHOLD = 0.8
MAX_DRIVERS = 3

PARAMS = {
    "normalisation": "min-max across areas; constant -> 1",
    "component": "weighted sum of indicator scores, min-max scaled",
    "vulnerability": "(S + a) / (AC + b)",
    "risk": "(H + a) * (E + a) * V, min-max scaled",
    "offset_a": OFFSET_A,
    "offset_b": OFFSET_B,
    "classing": "five quantile classes by rank",
    "driver_threshold": DRIVER_THRESHOLD,
}


@dataclass(frozen=True)
class Indicator:
    code: str
    component: str
    direction_to_risk: int
    weight: float = 1.0

    @property
    def flipped(self) -> bool:
        """Whether the score runs against the raw value. Capacity indicators
        score towards capacity, so they flip when more of them is more risk."""
        if self.component == "adaptive_capacity":
            return self.direction_to_risk > 0
        return self.direction_to_risk < 0


@dataclass
class IndicatorScore:
    raw: float | None = None
    normalised: float | None = None
    weight: float | None = None
    contribution: float | None = None
    excluded_reason: str | None = None


@dataclass
class AreaScore:
    components: dict[str, float | None]
    vulnerability: float | None
    risk: float | None
    coverage: dict[str, float]
    indicators: dict[str, IndicatorScore]
    drivers: list[str] = field(default_factory=list)
    risk_class: str | None = None
    rank: int | None = None
    missing_reason: str | None = None


@dataclass
class Assessment:
    bounds: dict[str, dict]
    areas: dict[int, AreaScore]
    scored_indicators: list[str]
    #: The unscaled vulnerability ratio and risk index per area, as in the
    #: workbook's "Vulnerability" and "Risk" columns.
    raw: dict[int, dict[str, float | None]] = field(default_factory=dict)


def min_max(values: dict[int, float]) -> dict[int, float]:
    """Scale to 0-1 across the given areas; a constant series scores 1."""

    if not values:
        return {}
    lo, hi = min(values.values()), max(values.values())
    if hi == lo:
        return {area: 1.0 for area in values}
    return {area: (v - lo) / (hi - lo) for area, v in values.items()}


def quantile_classes(values: dict[int, float]) -> dict[int, str]:
    """Five equal-count classes by rank, highest value first."""

    ordered = sorted(values, key=lambda a: (-values[a], a))
    n = len(ordered)
    return {area: CLASSES[i * len(CLASSES) // n] for i, area in enumerate(ordered)}


def score(
    indicators: list[Indicator],
    areas: list[int],
    values: dict[str, dict[int, float]],
) -> Assessment:
    """Score ``areas`` on ``indicators`` given ``values[code][area]``."""

    bounds: dict[str, dict] = {}
    scores: dict[str, dict[int, float]] = {}
    for ind in indicators:
        present = {a: v for a, v in values.get(ind.code, {}).items() if a in areas}
        if not present:
            bounds[ind.code] = {
                "lo": None,
                "hi": None,
                "n": 0,
                "excluded_reason": "no_data",
            }
            continue
        scaled = min_max(present)
        if ind.flipped and len(set(present.values())) > 1:
            scaled = {a: 1 - s for a, s in scaled.items()}
        scores[ind.code] = scaled
        bounds[ind.code] = {
            "lo": min(present.values()),
            "hi": max(present.values()),
            "n": len(present),
            "excluded_reason": None,
        }
    scored = [ind for ind in indicators if ind.code in scores]

    details: dict[int, dict[str, IndicatorScore]] = {}
    sums: dict[str, dict[int, float]] = {c: {} for c in COMPONENTS}
    coverage: dict[int, dict[str, float]] = {}
    for area in areas:
        detail: dict[str, IndicatorScore] = {}
        for ind in indicators:
            raw = values.get(ind.code, {}).get(area)
            item = IndicatorScore(raw=raw)
            if ind.code not in scores:
                item.excluded_reason = "no_data"
            elif area not in scores[ind.code]:
                item.excluded_reason = "missing"
            else:
                item.normalised = scores[ind.code][area]
                item.weight = ind.weight
                item.contribution = ind.weight * item.normalised
            detail[ind.code] = item
        details[area] = detail
        coverage[area] = {}
        for component in COMPONENTS:
            members = [ind for ind in scored if ind.component == component]
            present = [
                ind for ind in members if detail[ind.code].normalised is not None
            ]
            coverage[area][component] = len(present) / len(members) if members else 0.0
            if present:
                sums[component][area] = sum(
                    detail[ind.code].contribution or 0.0 for ind in present
                )
    components = {c: min_max(sums[c]) for c in COMPONENTS}

    raw: dict[int, dict[str, float | None]] = {}
    for area in areas:
        h, e, s, ac = (components[c].get(area) for c in COMPONENTS)
        v = None if s is None or ac is None else (s + OFFSET_A) / (ac + OFFSET_B)
        r = (
            None
            if h is None or e is None or v is None
            else (h + OFFSET_A) * (e + OFFSET_A) * v
        )
        raw[area] = {"vulnerability": v, "risk": r}
    v_norm = min_max(
        {
            a: x["vulnerability"]
            for a, x in raw.items()
            if x["vulnerability"] is not None
        }
    )
    r_norm = min_max({a: x["risk"] for a, x in raw.items() if x["risk"] is not None})
    classes = quantile_classes(r_norm)
    ranks = {
        a: i
        for i, a in enumerate(sorted(r_norm, key=lambda a: (-r_norm[a], a)), start=1)
    }

    results: dict[int, AreaScore] = {}
    for area in areas:
        detail = details[area]

        def towards_risk(code: str, ind: Indicator) -> float:
            n = detail[code].normalised or 0.0
            return 1 - n if ind.component == "adaptive_capacity" else n

        drivers = sorted(
            (
                ind.code
                for ind in scored
                if detail[ind.code].normalised is not None
                and towards_risk(ind.code, ind) >= DRIVER_THRESHOLD
            ),
            key=lambda code: (
                -towards_risk(code, next(i for i in scored if i.code == code)),
                code,
            ),
        )[:MAX_DRIVERS]
        results[area] = AreaScore(
            components={c: components[c].get(area) for c in COMPONENTS},
            vulnerability=v_norm.get(area),
            risk=r_norm.get(area),
            coverage=coverage[area],
            indicators=detail,
            drivers=drivers,
            risk_class=classes.get(area),
            rank=ranks.get(area),
            missing_reason=None if area in r_norm else "insufficient_data",
        )

    return Assessment(
        bounds=bounds,
        areas=results,
        scored_indicators=[ind.code for ind in scored],
        raw=raw,
    )


def digest(payload: object) -> str:
    """Stable SHA-256 of JSON-able data; floats rounded so reruns compare equal."""

    def clean(value: object) -> object:
        if isinstance(value, float):
            return round(value, 12)
        if isinstance(value, dict):
            return {str(k): clean(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [clean(v) for v in value]
        return value

    text = json.dumps(clean(payload), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
