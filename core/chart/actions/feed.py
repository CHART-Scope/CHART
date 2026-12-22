"""Read the published action feed, keep the last good copy, resolve it per country.

``CHART_ACTIONS_URL`` names the feed: an ``https://`` URL, or an ``s3://``
URL read with the process's AWS credentials (on the server, the instance
role). Unset or empty, only the copy bundled with the package
(``actions.json``) is served, so a fresh checkout works with no account or
key. A feed that cannot be read or fails validation never replaces the last
good copy; before any good read, the bundled copy is served.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.request
from functools import lru_cache
from pathlib import Path

from pydantic import ValidationError

from .schemas import (
    ActionContent,
    ActionFeed,
    ActionList,
    Document,
    FeedAction,
    FeedSource,
)

#: No feed unless the deployment names one; the bundled copy is the default.
DEFAULT_FEED_URL = ""
BUNDLED_PATH = Path(__file__).with_name("actions.json")
MAX_BYTES = 5 * 1024 * 1024
MAX_DOCUMENT_BYTES = 25 * 1024 * 1024

logger = logging.getLogger(__name__)
_lock = threading.Lock()
# (checked_at, feed, source) of the last good read.
_cache: tuple[float, ActionFeed, FeedSource] | None = None


def load_feed() -> tuple[ActionFeed, FeedSource]:
    """The current feed and whether it is the remote ``feed`` or ``bundled``."""

    global _cache
    url = os.getenv("CHART_ACTIONS_URL", DEFAULT_FEED_URL).strip()
    if not url:
        return _bundled(), "bundled"
    ttl = float(os.getenv("CHART_ACTIONS_CACHE_SECONDS", "300"))
    now = time.monotonic()
    with _lock:
        if _cache is not None and now - _cache[0] < ttl:
            return _cache[1], _cache[2]
    try:
        feed = _fetch(url)
    except (OSError, ValueError, ValidationError) as exc:
        logger.warning("Action feed %s unavailable (%s); keeping last good", url, exc)
        with _lock:
            # Retry after the TTL, not on every request, while the feed is down.
            _cache = (now, *(_cache[1:] if _cache else (_bundled(), "bundled")))
            return _cache[1], _cache[2]
    with _lock:
        _cache = (now, feed, "feed")
    return feed, "feed"


def list_actions(country: str | None, *, generic_only: bool = False) -> ActionList:
    """Published actions for ``country`` in its wording, or every action.

    ``generic_only`` keeps the actions that apply in every country, in their
    generic wording: what the public action repository shows.
    """

    feed, source = load_feed()
    return ActionList(
        country=country,
        source=source,
        published_at=feed.published_at,
        items=[
            resolve(action, country)
            for action in feed.actions
            if _applies(action, country, generic_only)
        ],
    )


def find_action(action_id: str) -> ActionContent | None:
    """One generic action, in its generic wording; None if not published."""

    feed, _source = load_feed()
    for action in feed.actions:
        if action.id == action_id and not action.countries:
            return resolve(action, None)
    return None


def _applies(action: FeedAction, country: str | None, generic_only: bool) -> bool:
    if not action.countries:
        return True
    return not generic_only and (country is None or country in action.countries)


def resolve(action: FeedAction, country: str | None) -> ActionContent:
    """The action as read in ``country``: the generic text followed by the
    country's own, and the country's own lists where it has some."""

    content = action.model_dump(exclude={"countries", "by_country"})
    local = action.by_country.get(country or "")
    for field, value in (local.model_dump() if local else {}).items():
        if not value:
            continue
        if isinstance(value, str) and content[field]:
            value = f"{content[field]}\n\n{value}"
        content[field] = value
    return ActionContent.model_validate(content)


def _fetch(url: str) -> ActionFeed:
    timeout = float(os.getenv("CHART_ACTIONS_TIMEOUT_SECONDS", "5"))
    if url.startswith("s3://"):
        body = _read_s3(url, timeout)
    else:
        request = urllib.request.Request(url, headers={"User-Agent": "CHART"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError("action feed is larger than 5 MB")
    return ActionFeed.model_validate(json.loads(body))


def find_document(name: str) -> Document | None:
    """A PDF the current feed publishes, by its file name."""

    feed, _source = load_feed()
    for action in feed.actions:
        for document in action.documents:
            if document.url.rsplit("/", 1)[-1] == name:
                return document
    return None


def read_document(name: str) -> bytes:
    """The PDF's bytes, read from beside the feed (never from a URL in it)."""

    return read_asset("documents", name)


#: Folders the publisher writes beside ``actions.json``.
ASSET_FOLDERS = ("images", "documents")


def find_asset(folder: str, name: str) -> bool:
    """Whether the current feed publishes ``<folder>/<name>``: a thumbnail,
    a picture, a PDF or a PDF's preview. Only published files are served."""

    feed, _source = load_feed()
    suffix = f"/{folder}/{name}"
    for action in feed.actions:
        urls = [image.url for image in action.images]
        if action.thumbnail:
            urls.append(action.thumbnail.url)
        for document in action.documents:
            urls.append(document.url)
            if document.preview_url:
                urls.append(document.preview_url)
        if any(url.endswith(suffix) for url in urls):
            return True
    return False


def read_asset(folder: str, name: str) -> bytes:
    """Bytes of ``<folder>/<name>`` from beside the feed, read the same way as
    the feed itself (``https://`` anonymously, ``s3://`` with credentials).
    The bucket is private, so the browser gets these through the API."""

    if folder not in ASSET_FOLDERS:
        raise ValueError(f"not an asset folder: {folder}")
    base = os.getenv("CHART_ACTIONS_URL", DEFAULT_FEED_URL).strip()
    if not base:
        raise OSError("no action feed is configured")
    url = f"{base.rsplit('/', 1)[0]}/{folder}/{name}"
    if url.startswith("s3://"):
        body = _read_s3(url, timeout=30, limit=MAX_DOCUMENT_BYTES)
    else:
        request = urllib.request.Request(url, headers={"User-Agent": "CHART"})
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read(MAX_DOCUMENT_BYTES + 1)
    if len(body) > MAX_DOCUMENT_BYTES:
        raise ValueError("document is larger than 25 MB")
    return body


def _read_s3(url: str, timeout: float, limit: int = MAX_BYTES) -> bytes:
    """The object at ``s3://bucket/key``, read with the ambient AWS credentials.

    The bucket is private: on the server the instance role grants the read,
    on a laptop a signed-in CLI profile does. At most ``limit + 1`` bytes are
    read so the caller can reject an oversized object. Failures surface as
    ``OSError`` so the caller treats them like any unreachable feed.
    """
    import boto3
    from botocore.config import Config
    from botocore.exceptions import BotoCoreError, ClientError

    bucket, _, key = url[len("s3://") :].partition("/")
    if not bucket or not key:
        raise ValueError(f"not an s3://bucket/key URL: {url}")
    client = boto3.client(
        "s3", config=Config(connect_timeout=timeout, read_timeout=timeout)
    )
    try:
        response = client.get_object(Bucket=bucket, Key=key)
        return response["Body"].read(limit + 1)
    except (BotoCoreError, ClientError) as exc:
        raise OSError(f"cannot read {url}: {exc}") from exc


@lru_cache(maxsize=1)
def _bundled() -> ActionFeed:
    return ActionFeed.model_validate_json(BUNDLED_PATH.read_bytes())
