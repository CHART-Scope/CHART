"""Fill the ERA5 mirror in object storage from a CHART acquisition plan.

The plan (``GET /climate/acquisition-plan`` on a running CHART) names, per
country, the exact box, dataset and months the worker will ask for, with
the cache key of each request. For every key not yet in the bucket this
command downloads the grid from Copernicus with the same request and uploads
the NetCDF file and its sidecar under that key, so the worker's next pull is
a mirror hit instead of a Copernicus queue wait.

    python -m era5_heat.mirror --plan https://<chart>/chart-core/climate/acquisition-plan \\
        --bucket s3://<bucket>/era5-cache

Credentials: ``CDSAPI_URL``/``CDSAPI_KEY`` for Copernicus and the ambient
AWS credentials for the bucket (a GitHub OIDC role in CI).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import tempfile
import urllib.request
from pathlib import Path

from .cds_client import cache_key, download_year

log = logging.getLogger("era5_heat.mirror")


def load_plan(source: str) -> dict:
    """The plan as a dict, from an http(s) URL or a local file."""
    if source.startswith(("http://", "https://")):
        with urllib.request.urlopen(source, timeout=60) as response:
            return json.load(response)
    return json.loads(Path(source).read_text())


def planned_requests(plan: dict) -> list[dict]:
    """One entry per download: country, dataset, bbox, year, months, key."""
    requests: list[dict] = []
    for country in plan["countries"]:
        bbox = country["bbox"]
        box = (bbox["north"], bbox["west"], bbox["south"], bbox["east"])
        for item in country["requests"]:
            months = tuple(int(m) for m in item["months"])
            key = cache_key(int(item["year"]), box, months, country["dataset"])
            if key != item["cache_key"]:
                raise ValueError(
                    f"{country['country_code']} {item['year']}: plan key "
                    f"{item['cache_key']} differs from this client's {key}; "
                    "the two sides run different era5_heat versions"
                )
            requests.append(
                {
                    "country_code": country["country_code"],
                    "dataset": country["dataset"],
                    "bbox": box,
                    "year": int(item["year"]),
                    "months": months,
                    "cache_key": key,
                }
            )
    return requests


def _split_bucket(url: str) -> tuple[str, str]:
    if not url.startswith("s3://"):
        raise ValueError("--bucket must look like s3://bucket/prefix")
    bucket, _, prefix = url[len("s3://") :].partition("/")
    prefix = prefix.strip("/")
    return bucket, f"{prefix}/" if prefix else ""


def missing_in_bucket(
    client, bucket: str, prefix: str, requests: list[dict]
) -> list[dict]:
    from botocore.exceptions import ClientError

    missing = []
    for item in requests:
        try:
            client.head_object(Bucket=bucket, Key=f"{prefix}{item['cache_key']}.nc")
        except ClientError as error:
            if error.response["Error"]["Code"] not in {"404", "NoSuchKey", "NotFound"}:
                raise
            missing.append(item)
    return missing


def fill(
    requests: list[dict],
    *,
    bucket_url: str,
    cache_dir: Path,
    dry_run: bool = False,
) -> dict:
    """Download every request missing from the bucket and upload it.

    Returns counts: planned, present, uploaded, failed."""
    import boto3

    bucket, prefix = _split_bucket(bucket_url)
    client = boto3.client("s3")
    missing = missing_in_bucket(client, bucket, prefix, requests)
    summary = {
        "planned": len(requests),
        "present": len(requests) - len(missing),
        "uploaded": 0,
        "failed": 0,
    }
    for item in missing:
        label = f"{item['country_code']} {item['year']} months={list(item['months'])}"
        if dry_run:
            log.info("would download %s (%s)", label, item["cache_key"])
            continue
        try:
            result = download_year(
                item["year"],
                item["bbox"],
                cache_dir,
                months=item["months"],
                dataset=item["dataset"],
            )
        except Exception:  # one failed month must not stop the others
            log.exception("download failed for %s", label)
            summary["failed"] += 1
            continue
        sidecar = result.path.with_suffix(".json")
        client.upload_file(str(result.path), bucket, f"{prefix}{item['cache_key']}.nc")
        if sidecar.is_file():
            client.upload_file(
                str(sidecar), bucket, f"{prefix}{item['cache_key']}.json"
            )
        summary["uploaded"] += 1
        log.info("uploaded %s as %s", label, item["cache_key"])
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--plan", required=True, help="Plan URL or file.")
    parser.add_argument(
        "--bucket", required=True, help="s3://bucket/prefix of the mirror."
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=None,
        help="Where downloads land before upload (default: a temporary directory).",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Only report what is missing."
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    requests = planned_requests(load_plan(args.plan))
    with tempfile.TemporaryDirectory() as scratch:
        summary = fill(
            requests,
            bucket_url=args.bucket,
            cache_dir=args.cache_dir or Path(scratch),
            dry_run=args.dry_run,
        )
    print(json.dumps(summary))
    return 1 if summary["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
