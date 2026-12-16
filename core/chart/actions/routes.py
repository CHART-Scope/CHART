"""Published actions and public proposals for review."""

from __future__ import annotations

from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, HTTPException, Path, Query, Response
from starlette.concurrency import run_in_threadpool

from chart.shared.db.models import AppGeography
from chart.shared.db.session import get_session_factory

from .feed import find_asset, find_document, list_actions, read_asset, read_document
from .schemas import ActionList
from .submissions import Proposal, SubmissionError, notify_reviewer, submit_proposal

router = APIRouter(tags=["actions"])


@router.post("/actions/submissions", status_code=201)
async def submit_action(
    proposal: Proposal, background: BackgroundTasks
) -> dict[str, str]:
    try:
        record_id = await submit_proposal(proposal)
    except SubmissionError as exc:
        raise HTTPException(
            status_code=503, detail="ACTION_SUBMISSION_UNAVAILABLE"
        ) from exc
    background.add_task(notify_reviewer, record_id)
    return {"status": "pending_review"}


@router.get("/actions", response_model=ActionList)
async def read_actions(
    geography: Annotated[str | None, Query(max_length=128)] = None,
) -> ActionList:
    """Every published action, or those for a place's country in its wording."""

    country = await run_in_threadpool(_country_of, geography) if geography else None
    # The first read (or a refresh) fetches the feed over HTTP.
    return await run_in_threadpool(list_actions, country)


@router.get(
    "/actions/documents/{name}",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
async def download_document(
    name: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}\.pdf$")],
) -> Response:
    """A published action's PDF as a download, under its original file name."""

    document = await run_in_threadpool(find_document, name)
    if document is None:
        raise HTTPException(status_code=404, detail="DOCUMENT_NOT_FOUND")
    try:
        body = await run_in_threadpool(read_document, name)
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="DOCUMENT_UNAVAILABLE") from exc
    filename = (
        document.filename
        if document.filename.lower().endswith(".pdf")
        else f"{document.filename}.pdf"
    )
    fallback = "".join(c if c.isascii() and c not in '"\\' else "_" for c in filename)
    return Response(
        body,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{fallback}"; '
                f"filename*=UTF-8''{quote(filename)}"
            ),
            "Cache-Control": "public, max-age=300",
        },
    )


ASSET_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
}


@router.get(
    "/actions/files/{folder}/{name}",
    response_class=Response,
    responses={200: {"content": {"image/*": {}, "application/pdf": {}}}},
)
async def read_file(
    folder: Annotated[str, Path(pattern=r"^(images|documents)$")],
    name: Annotated[
        str, Path(pattern=r"^[A-Za-z0-9_-]{1,80}\.(png|jpe?g|gif|webp|pdf)$")
    ],
) -> Response:
    """A published action's picture, PDF preview or PDF, shown inline. The
    feed's files live in a private bucket, so the browser reads them here."""

    if not await run_in_threadpool(find_asset, folder, name):
        raise HTTPException(status_code=404, detail="FILE_NOT_FOUND")
    try:
        body = await run_in_threadpool(read_asset, folder, name)
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="FILE_UNAVAILABLE") from exc
    suffix = name[name.rfind(".") :].lower()
    return Response(
        body,
        media_type=ASSET_TYPES[suffix],
        headers={
            "Content-Disposition": "inline",
            "Cache-Control": "public, max-age=3600",
        },
    )


def _country_of(geography_id: str) -> str:
    with get_session_factory()() as session:
        place = session.get(AppGeography, geography_id)
    if place is None:
        raise HTTPException(status_code=404, detail="GEOGRAPHY_NOT_FOUND")
    return place.country_code
