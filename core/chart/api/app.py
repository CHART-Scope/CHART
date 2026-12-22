from __future__ import annotations

import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager
from contextlib import suppress
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.encoders import jsonable_encoder
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import text

from chart.actions.routes import router as actions_router
from chart.api.openapi import build_openapi_schema
from chart.audit.routes import router as audit_router
from chart.auth.routes import router as auth_router
from chart.climate.routes import router as climate_router
from chart.climate.schemas import ErrorResponse, HealthResponse
from chart.erf_registry.routes import router as erf_registry_router
from chart.setup.bootstrap_routes import router as bootstrap_router
from chart.geographies.routes import router as geographies_router
from chart.api.map_geometry import MapGeometryMiddleware
from chart.api.read_cache import ReadCacheMiddleware
from chart.heat_outlook.observed import start_observed_cache_warmer
from chart.heat_outlook.routes import router as heat_outlook_router
from chart.model_registry.routes import (
    releases_router as model_releases_router,
    router as model_catalog_router,
)
from chart.learning.routes import router as learning_router
from chart.heat_seasons.routes import router as heat_seasons_router
from chart.access.routes import router as access_router
from chart.model_settings.routes import router as model_settings_router
from chart.risk.routes import router as risk_router
from chart.recommendations.routes import router as recommendations_router
from chart.saved_plans.routes import router as saved_plans_router
from chart.setup.routes import router as setup_router
from chart.shared.db.session import dispose_engines, get_session_factory
from chart.telemetry.routes import router as telemetry_router
from chart.vra.routes import router as vra_router
from chart.workspaces.routes import router as workspaces_router

API_DESCRIPTION = """
The single CHART application API for authentication, geography-scoped planning,
climate data preparation, model predictions, setup, users, workspaces, hazards,
and public solutions.

Protected routes use a Keycloak bearer token and enforce both role and geography
scope. Prediction submission is durable: HTTP 200 means a completed request was
available, while HTTP 202 means background work has been queued for the worker. Swagger is
available at `/docs` and ReDoc at `/redoc`.
"""

logger = logging.getLogger(__name__)


async def _restore_models_after_startup() -> None:
    """Retry until the database and model runtime are both ready."""

    delay_seconds = 1
    while True:
        try:
            from chart.setup.service import restore_deployed_models

            await asyncio.to_thread(restore_deployed_models)
            return
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - retry handles service start order
            logger.exception(
                "Model release restoration failed; retrying in %s seconds",
                delay_seconds,
            )
            await asyncio.sleep(delay_seconds)
            delay_seconds = min(30, delay_seconds * 2)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # The R runtime intentionally starts with an empty in-memory cache. On API
    # startup, reconcile immutable manifests and warm every installed artifact
    # so a service restart does not leave active DB assignments unscoreable.
    #
    # This runs in the background rather than before accepting traffic.
    # Blocking meant the API refused every request until all releases were
    # warmed - around a minute once a fourth release was installed - and the
    # frontend renders an unreachable API as "your account has not been
    # invited yet", which is alarming and wrong. Warming behind an open door
    # is safe because scoring an unwarmed artifact is already guarded: the
    # runtime answers MODEL_RELEASE_NOT_LOADED (api_registry.R:140), a clear
    # error rather than a stale or wrong result. Trading a whole-app outage
    # for a precise error on one endpoint is the better bargain.
    restore_task = asyncio.create_task(_restore_models_after_startup())
    # Kenya's observed months are scored from stored ERA5; keep them scored
    # in the background so no request waits on a full rescoring.
    if os.getenv("DATABASE_URL"):
        start_observed_cache_warmer(get_session_factory)
    try:
        yield
    finally:
        restore_task.cancel()
        with suppress(asyncio.CancelledError):
            await restore_task
        dispose_engines()


class ChartFastAPI(FastAPI):
    def openapi(self) -> dict[str, Any]:
        if self.openapi_schema is None:
            self.openapi_schema = build_openapi_schema(self)
        return self.openapi_schema


app = ChartFastAPI(
    title="CHART API",
    version="0.2.0",
    description=API_DESCRIPTION,
    docs_url=None,
    redoc_url=None,
    lifespan=lifespan,
)
app.include_router(auth_router)
app.include_router(geographies_router)
app.include_router(climate_router)
app.include_router(setup_router)
app.include_router(actions_router)
app.include_router(workspaces_router)
app.include_router(risk_router)
app.include_router(heat_outlook_router)
# Published reads are built once per data version and revalidated by ETag.
app.add_middleware(ReadCacheMiddleware)
# Outermost, so the flag is set before the read cache builds a response.
app.add_middleware(MapGeometryMiddleware)
app.include_router(vra_router)
app.include_router(model_settings_router)
app.include_router(heat_seasons_router)
app.include_router(access_router)
app.include_router(saved_plans_router)
app.include_router(recommendations_router)
app.include_router(learning_router)
app.include_router(erf_registry_router)
app.include_router(model_catalog_router)
app.include_router(model_releases_router)
app.include_router(bootstrap_router)
app.include_router(audit_router)
app.include_router(telemetry_router)


@app.get("/live", tags=["system"], response_model=HealthResponse)
def live() -> HealthResponse:
    return HealthResponse(status="ok")


@lru_cache(maxsize=1)
def _expected_alembic_head() -> str:
    """Resolve the current alembic head from the on-disk migration set.

    Reading the head here (rather than hardcoding a revision string) keeps
    ``/ready`` in step with the migrations shipped in this build, so every new
    migration does not require updating this file — and a stale hardcoded
    revision will not block the deploy script's readiness wait.
    """

    from alembic.config import Config
    from alembic.script import ScriptDirectory

    ini_path = Path(__file__).resolve().parents[2] / "alembic.ini"
    config = Config(str(ini_path))
    config.set_main_option("script_location", str(ini_path.parent / "alembic"))
    script_dir = ScriptDirectory.from_config(config)
    head = script_dir.get_current_head()
    if head is None:
        raise RuntimeError("no alembic head is configured for this build")
    return head


@app.get("/ready", tags=["system"], response_model=HealthResponse)
def ready() -> HealthResponse:
    """Verify required durable state before accepting production traffic."""

    try:
        expected_head = _expected_alembic_head()
        with get_session_factory()() as session:
            session.execute(text("SELECT 1"))
            revision = session.scalar(text("SELECT version_num FROM alembic_version"))
            if revision != expected_head:
                raise RuntimeError(
                    f"database revision is {revision!r}; expected {expected_head!r}"
                )
            from chart.inference.env import resolve_lbw_service_url

            if (
                os.getenv("CHART_REQUIRE_ACTIVE_MODEL", "0") == "1"
                or resolve_lbw_service_url().strip()
            ):
                assignments = session.scalar(
                    text("SELECT count(*) FROM active_model_assignment")
                )
                if not assignments:
                    raise RuntimeError("no active model assignment")
    except Exception as error:
        logger.warning("readiness_check_failed: %r", error)
        raise HTTPException(status_code=503, detail="SERVICE_NOT_READY") from error
    return HealthResponse(status="ok")


@app.get("/health", tags=["system"], response_model=HealthResponse)
def health() -> HealthResponse:
    """Compatibility alias for readiness; use /live for process liveness."""

    return ready()


@app.get("/docs", include_in_schema=False)
def swagger_ui() -> HTMLResponse:
    return get_swagger_ui_html(openapi_url="/openapi.json", title="CHART API")


@app.get("/redoc", include_in_schema=False)
def redoc_ui() -> HTMLResponse:
    return get_redoc_html(openapi_url="/openapi.json", title="CHART API")


@app.exception_handler(HTTPException)
def http_exception_handler(_request, exc: HTTPException):
    detail = exc.detail if isinstance(exc.detail, str) else "REQUEST_FAILED"
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(error=detail).model_dump(),
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
def validation_exception_handler(request, exc: RequestValidationError):
    """Log which field rejected a request before returning the usual 422.

    A 422 otherwise appears in the server log as a bare status code, so the
    only way to learn which field was at fault was to reproduce the call by
    hand with a valid token. The response body is deliberately unchanged -
    this handler exists to make the failure visible on the server side.
    """
    fields = [
        ".".join(str(part) for part in error.get("loc", ()) if part != "body") or "body"
        for error in exc.errors()
    ]
    logger.warning(
        "validation_failed: %s %s rejected fields=%s detail=%s",
        request.method,
        request.url.path,
        ", ".join(fields) or "(none)",
        "; ".join(error.get("msg", "") for error in exc.errors()),
    )
    return JSONResponse(
        status_code=422, content={"detail": jsonable_encoder(exc.errors())}
    )


def export_openapi(output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(app.openapi(), indent=2) + "\n", encoding="utf-8")
    return output_path


def main() -> None:
    import uvicorn
    from dotenv import load_dotenv

    # core/.env is where operators are expected to keep local overrides
    # (feature flags, model catalog toggles). Load it before reading any env
    # so edits to that file actually reach the process without also touching
    # the Makefile launcher.
    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)

    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "3210"))
    uvicorn.run("chart.api.app:app", host=host, port=port, reload=False)
