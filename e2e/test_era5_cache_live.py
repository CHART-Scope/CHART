"""Exercise the ERA5 command against disposable, real cached NetCDF grids."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pandas as pd
import xarray as xr

from era5_heat.cds_client import cache_key


def test_parallel_cached_era5_pull_persists_monthly_results(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    evidence = root / "outputs/e2e/sandbox-climate-recovery/era5-cache"
    evidence.mkdir(parents=True, exist_ok=True)
    cache = tmp_path / "cache"
    cache.mkdir()
    bbox = (1.0, 35.0, 0.0, 36.0)
    before = {}
    for year in (2024, 2025):
        hours = pd.date_range(
            f"{year}-01-01", f"{year + 1}-01-01", inclusive="left", freq="h"
        )
        # Synthetic Kelvin temperatures with a known daily maximum: 27 C.
        dataset = xr.Dataset(
            {
                "t2m": (
                    ("valid_time", "latitude", "longitude"),
                    np.full((len(hours), 2, 2), 300.15, dtype="float64"),
                )
            },
            coords={
                "valid_time": hours,
                "latitude": [1.0, 0.0],
                "longitude": [35.0, 36.0],
            },
        )
        dataset.t2m.attrs["units"] = "K"
        path = cache / f"{cache_key(year, bbox)}.nc"
        dataset.to_netcdf(path, engine="netcdf4")
        dataset.close()
        before[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()

    environment = os.environ.copy()
    # Any unexpected cache miss must not contact CDS with real credentials.
    environment["CDSAPI_URL"] = "http://127.0.0.1:1/no-network-expected"
    environment["ERA5_MIRROR_URL"] = ""
    environment["CDSAPI_KEY"] = "disposable-cache-test"
    record = {
        "revision": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True
        ).strip(),
        "working_tree": subprocess.check_output(
            ["git", "status", "--short"], cwd=root, text=True
        ),
        "fixture": "Synthetic 2024-2025 hourly 2x2 grids, constant 300.15 K",
        "cache_sha256": before,
        "runs": [],
        "result": "running",
    }
    manifest = evidence / "verification.json"
    manifest.write_text(json.dumps(record, indent=2) + "\n")
    try:
        # Repeated process starts exercise native backend initialization and
        # retrying the same cached pull. Both download workers remain enabled.
        for attempt in range(4):
            output = tmp_path / f"output-{attempt}"
            command = [
                sys.executable,
                "-X",
                "faulthandler",
                "-m",
                "era5_heat",
                "--district",
                "disposable-native-cache-fixture",
                "--bbox",
                *map(str, bbox),
                "--years",
                "2",
                "--end-year",
                "2025",
                "--cache-dir",
                str(cache),
                "--outdir",
                str(output),
                "--max-workers",
                "2",
                "-v",
            ]
            log = evidence / f"attempt-{attempt}.log"
            run = {"command": command, "returncode": None, "log": str(log)}
            record["runs"].append(run)
            with log.open("w") as stream:
                process = subprocess.run(
                    command,
                    cwd=root,
                    env=environment,
                    stdout=stream,
                    stderr=subprocess.STDOUT,
                    timeout=45,
                    check=False,
                )
            run["returncode"] = process.returncode
            assert process.returncode == 0, log.read_text()
            basename = "disposable-native-cache-fixture_2024_2025"
            csv = output / f"{basename}.csv"
            metadata = json.loads((output / f"{basename}.json").read_text())
            table = pd.read_csv(csv)
            assert len(table) == metadata["row_count"] == 24
            assert list(table["month"]) == [
                day.strftime("%Y-%m-%d")
                for day in pd.date_range("2024-01-01", "2025-12-01", freq="MS")
            ]
            np.testing.assert_allclose(table["tmax_monthly_mean_c"], 27.0)
            np.testing.assert_allclose(table["tmax_monthly_max_c"], 27.0)
            assert table["heatwave_days"].eq(0).all()
            assert [item["year"] for item in metadata["cache"]] == [2024, 2025]
            assert all(item["cache_hit"] for item in metadata["cache"])
            assert (
                metadata["output_data"]["sha256"]
                == hashlib.sha256(csv.read_bytes()).hexdigest()
            )
            assert {
                path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                for path in cache.glob("*.nc")
            } == before
            # Retain the observable outputs as repeatable evidence.
            (evidence / f"attempt-{attempt}.csv").write_bytes(csv.read_bytes())
            (evidence / f"attempt-{attempt}.json").write_text(
                json.dumps(metadata, indent=2) + "\n"
            )
        record["result"] = "passed"
    except Exception as exc:
        record["result"] = "failed"
        record["error"] = type(exc).__name__
        raise
    finally:
        manifest.write_text(json.dumps(record, indent=2) + "\n")


def test_no_mirror_is_consulted_unless_one_is_configured(tmp_path: Path) -> None:
    """The mirror used to default to a public bucket URL. The bucket is private
    now and the default is no mirror: an install that sets nothing asks
    Copernicus and never touches the network for a mirror. The credentialed
    read of the private mirror is covered by ``test_private_buckets_live``."""
    from era5_heat import cds_client

    key = "000c00a337495bad"
    nc_path = tmp_path / f"{key}.nc"
    meta_path = tmp_path / f"{key}.json"
    os.environ.pop("ERA5_MIRROR_URL", None)

    assert cds_client.DEFAULT_MIRROR_URL == ""
    assert not cds_client._fetch_mirror(key, nc_path, meta_path)
    assert list(tmp_path.iterdir()) == []


def test_weather_notebook_compares_final_daily_highs(tmp_path: Path) -> None:
    """Run the published notebook on disposable NetCDF and point-series files."""
    root = Path(__file__).resolve().parents[1]
    notebook = root / "pipelines/era5_heat/notebooks/weather_comparison.ipynb"
    cells = json.loads(notebook.read_text())["cells"]
    script = tmp_path / "comparison.py"
    script.write_text(
        "\n\n".join("".join(c["source"]) for c in cells if c["cell_type"] == "code")
    )
    hours = pd.date_range("2026-08-01", periods=744, freq="h")
    grid = xr.Dataset(
        {
            "t2m": (
                ("valid_time", "latitude", "longitude"),
                np.full((744, 9, 9), 300.15),
            )
        },
        coords={
            "valid_time": hours,
            "latitude": np.arange(0.5, -1.75, -0.25),
            "longitude": np.arange(36, 38.25, 0.25),
        },
    )
    grid.t2m.attrs["units"] = "K"
    grid.to_netcdf(tmp_path / "era5.nc")
    point = {
        "variable": "temperature_2m_max",
        "unit": "K",
        "version": "fixture",
        "lat": -0.5,
        "lon": 37.0,
        "values": [
            {"date": "2026-08-01", "value": 302.15, "status": "final"},
            {"date": "2026-08-02", "value": 310.15, "status": "provisional"},
        ],
    }
    response = tmp_path / "weather.json"
    land = tmp_path / "land.csv"
    land.write_text("date,tmax_c,lon,lat\n2026-08-01,28,37,-0.5\n")
    records = tmp_path / "calibration_records_temperature_2m_max.csv"
    records.write_text(
        "station_id,date,lon,lat,observed,raw_land,stage1_value,predicted\n"
        "A,2026-08-01,37,-0.5,302.15,299.15,301.15,302.15\n"
        "A,2026-09-01,37,-0.5,270,270,270,270\n"
        "B,2026-08-01,40,-0.5,280,280,280,280\n"
    )
    env = dict(
        os.environ,
        CHART_STATION_RECORDS=str(records),
        CHART_ERA5_FILE=str(tmp_path / "era5.nc"),
        CHART_WEATHER_JSON=str(response),
        CHART_LAND_CSV=str(land),
    )

    def run():
        response.write_text(json.dumps(point))
        return subprocess.run(
            [sys.executable, str(script)],
            cwd=root,
            env=env,
            text=True,
            capture_output=True,
            timeout=60,
        )

    result = run()
    assert result.returncode == 0, result.stderr
    assert "Downscaled minus ERA5 matched days 1 missing 30" in result.stdout
    assert "(°C) 2.0 2.0 2.0" in result.stdout
    assert "Downscaled minus Land matched days 1 missing 30" in result.stdout
    assert "Matched station-days 1 of 3 stations 1" in result.stdout
    assert "MAE gain vs ERA5 2.0" in result.stdout
    assert "MAE gain vs raw_land 3.0" in result.stdout
    point["variable"] = "temperature_2m"
    rejected = run()
    assert rejected.returncode != 0 and "AssertionError" in rejected.stderr
