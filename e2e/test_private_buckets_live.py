"""Private buckets end to end: the account refuses anonymous reads, and the
application reads the same objects with credentials.

Runs against the real AWS account (``make e2e-infra``). It needs a signed-in
session, for example ``aws login --profile chart`` followed by
``eval "$(aws configure export-credentials --profile chart --format env)"``,
and fails explicitly without one, like the other live suites. Before the
Terraform root in ``infra/aws/terraform`` is applied, the anonymous probes
fail (the buckets answered 200); afterwards they pass.

Evidence: ``outputs/e2e/infra/private-buckets.json`` records every probe.
"""

from __future__ import annotations

import json
import os
import ssl
import urllib.error
import urllib.request
from pathlib import Path

import boto3
import certifi
import pytest
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "outputs" / "e2e" / "infra" / "private-buckets.json"
REGION = "eu-north-1"
MODEL_BUCKET = os.environ.get("MODEL_BUCKET", "chart-predictive-models")
ACTIONS_BUCKET = os.environ.get("CHART_ACTIONS_BUCKET", "chart-actions-repository")
CHART_BUCKETS = (
    MODEL_BUCKET,
    ACTIONS_BUCKET,
    os.environ.get("CHART_AGENT_BUCKET", "chart-agent"),
    os.environ.get("CHART_BACKUP_BUCKET", "chart-backups-826087505956"),
)
#: A grid published to the mirror on 6 Nov 2026 (Madhya Pradesh ERA5).
MIRROR_KEY = "000c00a337495bad"

_record: dict[str, object] = {"anonymous": {}, "buckets": {}}


def _endpoint(bucket: str) -> str:
    return f"https://{bucket}.s3.{REGION}.amazonaws.com"


def _anonymous_status(url: str) -> int:
    """HTTP status of an unsigned request, as any stranger on the internet gets.

    Uses certifi's CA bundle so the probe does not depend on the machine's
    Python having a certificate store installed."""
    context = ssl.create_default_context(cafile=certifi.where())
    try:
        with urllib.request.urlopen(url, timeout=20, context=context) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


@pytest.fixture(scope="module")
def account() -> str:
    try:
        return boto3.client("sts", region_name=REGION).get_caller_identity()["Account"]
    except (NoCredentialsError, BotoCoreError, ClientError) as exc:
        pytest.fail(
            "This suite needs AWS credentials for the CHART account "
            f"(aws login --profile chart, then export them): {exc}"
        )


@pytest.fixture(scope="module", autouse=True)
def write_evidence():
    yield
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps(_record, indent=2, default=str) + "\n")


def test_anonymous_list_and_get_are_refused():
    probes = {
        f"{MODEL_BUCKET} list": f"{_endpoint(MODEL_BUCKET)}/?list-type=2&max-keys=1",
        f"{MODEL_BUCKET} get": f"{_endpoint(MODEL_BUCKET)}/outlooks/index.json",
        f"{ACTIONS_BUCKET} list": f"{_endpoint(ACTIONS_BUCKET)}/?list-type=2&max-keys=1",
        f"{ACTIONS_BUCKET} get": f"{_endpoint(ACTIONS_BUCKET)}/v1/actions.json",
    }
    statuses = {name: _anonymous_status(url) for name, url in probes.items()}
    _record["anonymous"] = statuses
    assert all(status == 403 for status in statuses.values()), statuses


def test_every_chart_bucket_blocks_public_access_and_keeps_versions(account):
    s3 = boto3.client("s3", region_name=REGION)
    for bucket in CHART_BUCKETS:
        block = s3.get_public_access_block(Bucket=bucket)[
            "PublicAccessBlockConfiguration"
        ]
        versioning = s3.get_bucket_versioning(Bucket=bucket).get("Status")
        policy = json.loads(s3.get_bucket_policy(Bucket=bucket)["Policy"])
        public_allows = [
            statement["Sid"]
            for statement in policy["Statement"]
            if statement["Effect"] == "Allow"
            and statement.get("Principal") in ("*", {"AWS": "*"})
        ]
        _record["buckets"][bucket] = {
            "public_access_block": block,
            "versioning": versioning,
            "public_allow_statements": public_allows,
        }
        assert all(block.values()), (bucket, block)
        assert versioning == "Enabled", (bucket, versioning)
        assert public_allows == [], (bucket, public_allows)

    account_block = boto3.client(
        "s3control", region_name=REGION
    ).get_public_access_block(AccountId=account)["PublicAccessBlockConfiguration"]
    _record["account_public_access_block"] = account_block
    assert all(account_block.values()), account_block


def test_the_feed_is_read_with_credentials(monkeypatch, account):
    """The private object is read and parsed through the feed loader's S3
    path. Whether the parsed feed then validates belongs to the actions
    suite, which pins the schema the publisher writes."""
    from chart.actions import feed

    # The deployment's default region is not the bucket's; the signed read
    # must still land (the SDK follows the bucket's region).
    monkeypatch.setenv("AWS_REGION", "eu-west-2")

    body = feed._read_s3(f"s3://{ACTIONS_BUCKET}/v1/actions.json", timeout=10)
    published = json.loads(body)

    assert published["schema_version"] == 1
    assert published["actions"], "the published feed holds actions"
    _record["feed"] = {
        "published_at": published["published_at"],
        "actions": len(published["actions"]),
    }


def test_an_unreadable_feed_url_keeps_the_last_good_copy(monkeypatch, account):
    from chart.actions import feed

    monkeypatch.setenv(
        "CHART_ACTIONS_URL", f"s3://{ACTIONS_BUCKET}/does-not-exist.json"
    )
    monkeypatch.setattr(feed, "_cache", None)

    loaded, source = feed.load_feed()

    assert source == "bundled"
    assert loaded.actions


def test_the_bundled_feed_is_the_default(monkeypatch):
    from chart.actions import feed

    monkeypatch.delenv("CHART_ACTIONS_URL", raising=False)
    monkeypatch.setattr(feed, "_cache", None)

    loaded, source = feed.load_feed()

    assert source == "bundled"
    assert loaded.actions


def test_the_mirror_is_read_with_credentials(tmp_path: Path, monkeypatch, account):
    from era5_heat import cds_client

    monkeypatch.setenv("ERA5_MIRROR_URL", f"s3://{MODEL_BUCKET}/era5-cache")
    monkeypatch.setenv("AWS_REGION", "eu-west-2")
    nc_path = tmp_path / f"{MIRROR_KEY}.nc"
    meta_path = tmp_path / f"{MIRROR_KEY}.json"

    assert cds_client._fetch_mirror(MIRROR_KEY, nc_path, meta_path)
    assert cds_client._cached_path_ok(nc_path)
    assert json.loads(meta_path.read_text())
    assert nc_path.stat().st_size > 100_000
    _record["mirror"] = {"key": MIRROR_KEY, "bytes": nc_path.stat().st_size}


def test_without_a_mirror_setting_nothing_is_fetched(tmp_path: Path, monkeypatch):
    from era5_heat import cds_client

    monkeypatch.delenv("ERA5_MIRROR_URL", raising=False)
    nc_path = tmp_path / f"{MIRROR_KEY}.nc"
    meta_path = tmp_path / f"{MIRROR_KEY}.json"

    assert not cds_client._fetch_mirror(MIRROR_KEY, nc_path, meta_path)
    assert not nc_path.exists() and not meta_path.exists()
    assert list(tmp_path.iterdir()) == []
