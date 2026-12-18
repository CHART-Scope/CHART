"""The acquisition path end to end, against the deployed site and the real
bucket (``make e2e-infra``).

The running CHART publishes the plan; ``era5_heat.mirror`` must read it,
agree on every cache key, see what the mirror already holds, and upload a
grid under the planned key so the worker's downloader then finds it. The
upload uses a disposable prefix and a small synthetic grid; nothing reaches
Copernicus. Needs AWS credentials for the CHART account.
"""

from __future__ import annotations

import json
import os
import secrets
import ssl
import subprocess
import sys
import urllib.request
from pathlib import Path

import boto3
import certifi
import numpy as np
import pandas as pd
import pytest
import xarray as xr
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

from era5_heat.cds_client import DATASETS, _mirror_s3_copy, acquisition_bbox, cache_key
from era5_heat.mirror import fill, planned_requests

PUBLIC = os.environ.get(
    "CHART_PUBLIC_ORIGIN", "https://chartforclimateaction.org"
).rstrip("/")
BUCKET = os.environ.get("CHART_MODEL_BUCKET", "chart-predictive-models")
REGION = os.environ.get("AWS_REGION", "eu-north-1")
CONTEXT = ssl.create_default_context(cafile=certifi.where())
EVIDENCE = Path(__file__).resolve().parents[1] / "outputs/e2e/infra"


@pytest.fixture(scope="module")
def plan() -> dict:
    with urllib.request.urlopen(
        f"{PUBLIC}/chart-core/climate/acquisition-plan", timeout=30, context=CONTEXT
    ) as response:
        document = json.load(response)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / "acquisition-plan.json").write_text(json.dumps(document, indent=2))
    return document


@pytest.fixture(scope="module")
def s3():
    try:
        boto3.client("sts", region_name=REGION).get_caller_identity()
    except (NoCredentialsError, BotoCoreError, ClientError) as exc:
        pytest.fail(f"This suite needs AWS credentials for the CHART account: {exc}")
    return boto3.client("s3", region_name=REGION)


def test_the_plan_names_every_country_with_grid_snapped_boxes_and_matching_keys(plan):
    assert plan["lag_days"] >= 1
    assert len(plan["months"]) == 2
    assert {c["country_code"] for c in plan["countries"]} >= {"KE", "IN"}
    for country in plan["countries"]:
        box = country["bbox"]
        ordered = (box["north"], box["west"], box["south"], box["east"])
        # Snapped outward to the native grid, so the key never moves as areas are added.
        cell = DATASETS[country["dataset"]]
        assert all(abs(edge / cell - round(edge / cell)) < 1e-9 for edge in ordered)
        assert (
            acquisition_bbox(ordered, country["dataset"]) != ordered
        )  # one cell wider
        for item in country["requests"]:
            assert item["cache_key"] == cache_key(
                item["year"], ordered, tuple(item["months"]), country["dataset"]
            )
    # The mirror client accepts the plan as published.
    assert len(planned_requests(plan)) >= len(plan["countries"])


def test_the_mirror_client_uploads_a_planned_grid_the_downloader_then_reads(
    plan, s3, tmp_path: Path
):
    prefix = f"era5-cache-e2e/{secrets.token_hex(4)}"
    country = next(c for c in plan["countries"] if c["country_code"] == "KE")
    request = country["requests"][-1]
    box = country["bbox"]
    ordered = (box["north"], box["west"], box["south"], box["east"])
    key = request["cache_key"]

    # A small synthetic grid under the planned key: the mirror client must
    # not download what is already cached locally, only upload it.
    cache = tmp_path / "cache"
    cache.mkdir()
    hours = pd.date_range(f"{request['year']}-01-01", periods=48, freq="h")
    xr.Dataset(
        {"t2m": (("valid_time", "latitude", "longitude"), np.full((48, 2, 2), 300.15))},
        coords={"valid_time": hours, "latitude": [1.0, 0.0], "longitude": [35.0, 36.0]},
    ).to_netcdf(cache / f"{key}.nc")
    (cache / f"{key}.json").write_text(json.dumps({"request": "e2e", "e2e": True}))

    one = [
        {
            "country_code": "KE",
            "dataset": country["dataset"],
            "bbox": ordered,
            "year": request["year"],
            "months": tuple(request["months"]),
            "cache_key": key,
        }
    ]
    try:
        first = fill(one, bucket_url=f"s3://{BUCKET}/{prefix}", cache_dir=cache)
        assert first == {"planned": 1, "present": 0, "uploaded": 1, "failed": 0}
        # Second run: already there, nothing uploaded.
        second = fill(one, bucket_url=f"s3://{BUCKET}/{prefix}", cache_dir=cache)
        assert second["present"] == 1 and second["uploaded"] == 0
        # The worker's downloader reads it back under the same key.
        partial = tmp_path / "copy.nc"
        sidecar = _mirror_s3_copy(f"s3://{BUCKET}/{prefix}", key, partial)
        assert json.loads(sidecar)["e2e"] is True
        assert partial.stat().st_size == (cache / f"{key}.nc").stat().st_size
        (EVIDENCE / "acquisition-upload.json").write_text(
            json.dumps({"prefix": prefix, "key": key, "first": first, "second": second})
        )
    finally:
        for suffix in (".nc", ".json"):
            s3.delete_object(Bucket=BUCKET, Key=f"{prefix}/{key}{suffix}")


def test_the_command_line_reports_what_is_missing_without_downloading(plan, tmp_path):
    plan_file = tmp_path / "plan.json"
    plan_file.write_text(json.dumps(plan))
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "era5_heat.mirror",
            "--plan",
            str(plan_file),
            "--bucket",
            f"s3://{BUCKET}/era5-cache",
            "--dry-run",
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout.strip().splitlines()[-1])
    assert summary["planned"] == len(planned_requests(plan))
    assert summary["uploaded"] == 0 and summary["failed"] == 0
    (EVIDENCE / "acquisition-dry-run.txt").write_text(result.stderr + result.stdout)
