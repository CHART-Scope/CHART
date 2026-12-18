"""Climate lab: one day in one place at two resolutions.

Local design work for the downscaling comparison (canvas boards 36e to
36g). The 100 m side comes from the Expert Analytics export endpoint, one
NetCDF per sub-region, mosaicked. The 10 km side is ERA5-Land hourly from
CHART's own downloader (mirror first, then Copernicus), averaged over the UTC
day. Both are cut to the place's sub-regions. Nothing is stored beyond the
NetCDF files cached on disk. Off unless ``CHART_CLIMATE_LAB=1``.
"""

from __future__ import annotations

import base64
import json
import math
import os
import threading
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import httpx
import numpy as np
from era5_heat.cds_client import LAND_DATASET, acquisition_bbox, download_year
from shapely.geometry import Point, shape
from shapely.ops import unary_union

from .downscaled import KELVIN, DownscalingUnavailable, service_url

CELL = 0.1  # ERA5-Land, degrees
MAX_SIDE = 600  # pixels sent per raster side
NODATA = -32768
EXPORT_TIMEOUT = 180.0


@dataclass
class Raster:
    values: np.ndarray  # 2-D, NaN outside
    north: float
    south: float
    west: float
    east: float

    @property
    def ny(self) -> int:
        return int(self.values.shape[0])

    @property
    def nx(self) -> int:
        return int(self.values.shape[1])

    def lat_centres(self) -> np.ndarray:
        step = (self.north - self.south) / self.ny
        return self.north - step * (np.arange(self.ny) + 0.5)

    def lon_centres(self) -> np.ndarray:
        step = (self.east - self.west) / self.nx
        return self.west + step * (np.arange(self.nx) + 0.5)


@dataclass
class LabResult:
    place: str
    name: str
    date: date
    variable: str
    status: str
    regions: list[dict]
    outline: dict
    frame: dict
    fine: dict
    coarse: dict | None
    coarse_unavailable: str | None
    diff: dict | None
    stats: dict
    profile: dict | None = None
    notes: list[str] = field(default_factory=list)


def enabled() -> bool:
    return os.environ.get("CHART_CLIMATE_LAB", "0") == "1"


def _outlines() -> dict:
    return json.loads(Path(__file__).with_name("lab_outlines.json").read_text())[
        "places"
    ]


def places() -> dict[str, str]:
    """slug -> display name."""
    return {name.lower().replace(" ", "-"): name for name in _outlines()}


def _cache_dir() -> Path:
    root = Path(os.environ.get("CLIMATE_OUTPUT_DIR", "outputs/climate")) / "lab"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _export(region_id: str, variable: str, day: date) -> Path:
    target = _cache_dir() / f"{region_id}_{variable}_{day.isoformat()}.nc"
    if target.is_file() and target.stat().st_size > 0:
        return target
    base = service_url()
    if not base:
        raise DownscalingUnavailable("EXPERT_ANALYTICS_API_URL is not set")
    response = httpx.get(
        f"{base}/api/v1/climate/export",
        params={
            "variable": variable,
            "region_id": region_id,
            "start_date": day.isoformat(),
            "end_date": day.isoformat(),
        },
        timeout=EXPORT_TIMEOUT,
    )
    if response.status_code != 200:
        raise DownscalingUnavailable(
            f"export {region_id} {day}: {response.status_code} {response.text[:200]}"
        )
    partial = target.with_suffix(".partial")
    partial.write_bytes(response.content)
    os.replace(partial, target)
    return target


def _open_export(
    path: Path, variable: str
) -> tuple[np.ndarray, np.ndarray, np.ndarray, str]:
    import xarray as xr

    with xr.open_dataset(path) as ds:
        data = ds[variable].isel(time=0)
        y = data["y"].values.astype(float)
        x = data["x"].values.astype(float)
        values = data.values.astype("float32") - KELVIN
        status = str(ds["status"].values[0]) if "status" in ds else "provisional"
    if y[0] < y[-1]:  # north first
        y = y[::-1]
        values = values[::-1, :]
    return values, y, x, status


def _mosaic(parts: list[tuple[np.ndarray, np.ndarray, np.ndarray]]) -> Raster:
    """Sub-regions share one 100 m target grid, so union the axes and place."""
    ys = np.unique(np.round(np.concatenate([p[1] for p in parts]), 6))[::-1]
    xs = np.unique(np.round(np.concatenate([p[2] for p in parts]), 6))
    out = np.full((ys.size, xs.size), np.nan, dtype="float32")
    for values, y, x in parts:
        iy = np.searchsorted(-ys, -np.round(y, 6))
        ix = np.searchsorted(xs, np.round(x, 6))
        block = out[np.ix_(iy, ix)]
        out[np.ix_(iy, ix)] = np.where(np.isnan(block), values, block)
    dy = float(np.median(np.abs(np.diff(ys)))) if ys.size > 1 else CELL
    dx = float(np.median(np.abs(np.diff(xs)))) if xs.size > 1 else CELL
    return Raster(
        out,
        float(ys[0] + dy / 2),
        float(ys[-1] - dy / 2),
        float(xs[0] - dx / 2),
        float(xs[-1] + dx / 2),
    )


def _coarse(frame: Raster, day: date) -> Raster:
    box = acquisition_bbox(
        (frame.north, frame.west, frame.south, frame.east), LAND_DATASET
    )
    result = download_year(day.year, box, months=(day.month,), dataset=LAND_DATASET)
    import xarray as xr

    with xr.open_dataset(result.path) as ds:
        name = "t2m" if "t2m" in ds else list(ds.data_vars)[0]
        tdim = "valid_time" if "valid_time" in ds.dims else "time"
        start = np.datetime64(day.isoformat())
        sel = ds[name].sel({tdim: slice(start, start + np.timedelta64(23, "h"))})
        if sel.sizes[tdim] == 0:
            raise DownscalingUnavailable(f"ERA5-Land has no hours for {day} yet")
        daily = sel.mean(tdim).load()
        lat = daily["latitude"].values.astype(float)
        lon = daily["longitude"].values.astype(float)
        values = daily.values.astype("float32") - KELVIN
    if lat[0] < lat[-1]:
        lat = lat[::-1]
        values = values[::-1, :]
    return Raster(
        values,
        float(lat[0] + CELL / 2),
        float(lat[-1] - CELL / 2),
        float(lon[0] - CELL / 2),
        float(lon[-1] + CELL / 2),
    )


def _clip(coarse: Raster, frame: Raster) -> Raster:
    """Keep the coarse cells that touch the fine frame."""
    lat = coarse.lat_centres()
    lon = coarse.lon_centres()
    rows = np.where((lat + CELL / 2 > frame.south) & (lat - CELL / 2 < frame.north))[0]
    cols = np.where((lon + CELL / 2 > frame.west) & (lon - CELL / 2 < frame.east))[0]
    values = coarse.values[rows[0] : rows[-1] + 1, cols[0] : cols[-1] + 1]
    return Raster(
        values,
        float(lat[rows[0]] + CELL / 2),
        float(lat[rows[-1]] - CELL / 2),
        float(lon[cols[0]] - CELL / 2),
        float(lon[cols[-1]] + CELL / 2),
    )


def _cell_of(fine: Raster, coarse: Raster) -> np.ndarray:
    """The coarse value under every fine pixel (NaN where no cell)."""
    lat = fine.lat_centres()
    lon = fine.lon_centres()
    iy = np.floor((coarse.north - lat) / CELL).astype(int)
    ix = np.floor((lon - coarse.west) / CELL).astype(int)
    ok_y = (iy >= 0) & (iy < coarse.ny)
    ok_x = (ix >= 0) & (ix < coarse.nx)
    iy = np.clip(iy, 0, coarse.ny - 1)
    ix = np.clip(ix, 0, coarse.nx - 1)
    under = coarse.values[np.ix_(iy, ix)].astype("float32")
    under[~ok_y, :] = np.nan
    under[:, ~ok_x] = np.nan
    return under


def _encode(values: np.ndarray) -> dict:
    stride = max(1, math.ceil(max(values.shape) / MAX_SIDE))
    small = values[::stride, ::stride]
    ints = np.where(np.isnan(small), NODATA, np.round(small * 100)).astype("<i2")
    return {
        "ny": int(small.shape[0]),
        "nx": int(small.shape[1]),
        "scale": 0.01,
        "nodata": NODATA,
        "stride": stride,
        "values": base64.b64encode(ints.tobytes()).decode(),
    }


def _stats(
    fine: Raster,
    coarse: Raster | None,
    inside: np.ndarray | None,
    under: np.ndarray | None,
) -> dict:
    f = fine.values[~np.isnan(fine.values)]
    out = {
        "fine_pixels": int(f.size),
        "fine_mean": round(float(f.mean()), 2) if f.size else None,
        "fine_min": round(float(f.min()), 2) if f.size else None,
        "fine_max": round(float(f.max()), 2) if f.size else None,
    }
    if coarse is not None and inside is not None:
        c = coarse.values[inside]
        out.update(
            coarse_cells_shown=int(np.isfinite(coarse.values).sum()),
            coarse_cells_inside=int(c.size),
            coarse_mean=round(float(np.nanmean(c)), 2) if c.size else None,
            coarse_min=round(float(np.nanmin(coarse.values)), 2),
            coarse_max=round(float(np.nanmax(coarse.values)), 2),
        )
    if under is not None:
        d = (fine.values - under)[~np.isnan(fine.values) & ~np.isnan(under)]
        if d.size:
            out.update(
                diff_mean=round(float(d.mean()), 2),
                diff_p5=round(float(np.percentile(d, 5)), 2),
                diff_p95=round(float(np.percentile(d, 95)), 2),
                diff_min=round(float(d.min()), 2),
                diff_max=round(float(d.max()), 2),
                diff_share_over_half=round(float((np.abs(d) > 0.5).mean()), 3),
                diff_share_over_one=round(float((np.abs(d) > 1.0).mean()), 3),
            )
    return out


def _profile(fine: Raster, under: np.ndarray | None, lon: float) -> dict:
    lons = fine.lon_centres()
    col = int(np.argmin(np.abs(lons - lon)))
    lats = fine.lat_centres()
    stride = max(1, fine.ny // 400)
    samples = []
    for i in range(0, fine.ny, stride):
        f = fine.values[i, col]
        c = under[i, col] if under is not None else np.nan
        if np.isnan(f) and np.isnan(c):
            continue
        samples.append(
            {
                "lat": round(float(lats[i]), 5),
                "fine": None if np.isnan(f) else round(float(f), 2),
                "coarse": None if np.isnan(c) else round(float(c), 2),
            }
        )
    return {"lon": round(float(lons[col]), 4), "samples": samples}


_BUILD_LOCK = threading.Lock()


def build(place: str, day: date, variable: str = "temperature_2m") -> LabResult:
    """One build at a time: the NetCDF libraries dislike concurrent opens."""
    with _BUILD_LOCK:
        return _build(place, day, variable)


def _build(place: str, day: date, variable: str = "temperature_2m") -> LabResult:
    outlines = _outlines()
    names = places()
    if place not in names:
        raise KeyError(place)
    name = names[place]
    regions = outlines[name]["regions"]
    parts = []
    status = "provisional"
    for region in regions:
        values, y, x, status = _open_export(
            _export(region["region_id"], variable, day), variable
        )
        parts.append((values, y, x))
    fine = _mosaic(parts)
    polygon = unary_union([shape(r["geometry"]) for r in regions])
    frame = {
        "north": fine.north,
        "south": fine.south,
        "west": fine.west,
        "east": fine.east,
    }

    coarse = None
    unavailable = None
    under = None
    inside = None
    notes: list[str] = []
    try:
        coarse = _clip(_coarse(fine, day), fine)
        under = _cell_of(fine, coarse)
        lat = coarse.lat_centres()
        lon = coarse.lon_centres()
        inside = np.array([[polygon.contains(Point(x, y)) for x in lon] for y in lat])
    except DownscalingUnavailable as error:
        unavailable = str(error)
    except (
        Exception
    ) as error:  # Copernicus or cache trouble: the 100 m side still shows
        unavailable = f"ERA5-Land grid not available: {type(error).__name__}: {error}"[
            :300
        ]

    centroid = polygon.centroid
    return LabResult(
        place=place,
        name=name,
        date=day,
        variable=variable,
        status=status,
        regions=[{"region_id": r["region_id"], "name": r["name"]} for r in regions],
        outline={
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {"name": r["name"]},
                    "geometry": r["geometry"],
                }
                for r in regions
            ],
        },
        frame=frame,
        fine={**_encode(fine.values), **frame},
        coarse=(
            None
            if coarse is None
            else {
                "ny": coarse.ny,
                "nx": coarse.nx,
                "north": coarse.north,
                "south": coarse.south,
                "west": coarse.west,
                "east": coarse.east,
                "cell": CELL,
                "values": [
                    [None if np.isnan(v) else round(float(v), 2) for v in row]
                    for row in coarse.values
                ],
                "inside": inside.tolist() if inside is not None else None,
            }
        ),
        coarse_unavailable=unavailable,
        diff=None if under is None else {**_encode(fine.values - under), **frame},
        stats=_stats(fine, coarse, inside, under),
        profile=_profile(fine, under, float(centroid.x)),
        notes=notes,
    )


def available_days() -> tuple[date, date] | None:
    """The window the Expert Analytics service covers for the daily mean."""
    base = service_url()
    if not base:
        return None
    try:
        response = httpx.get(
            f"{base}/api/v1/climate/dates",
            params={"variable": "temperature_2m"},
            timeout=30,
        )
        response.raise_for_status()
        periods = response.json().get("periods", [])
    except httpx.HTTPError:
        return None
    if not periods:
        return None
    return date.fromisoformat(periods[0]["start"]), date.fromisoformat(
        periods[-1]["end"]
    )


def default_day() -> date:
    window = available_days()
    return window[1] if window else date.today() - timedelta(days=7)
