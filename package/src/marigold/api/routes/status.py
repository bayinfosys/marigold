"""Platform status. Read-only. Hardware data is reported by workers (models/status.py)."""

import os

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, Security
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse

from marigold.api.auth import apikey_auth
from marigold.core import usage
from marigold.core.database import get_database_connection
from marigold.core.worker_status import IDENTITY, hardware, running_workers

router = APIRouter()


def _usage_table() -> str:
    return os.getenv("MARIGOLD_USAGE_TABLE", "usage")


@router.get("/status")
async def status(request: Request):
    """Return version, start time and database state. 503 if the database is unreachable."""
    state = request.app.state

    try:
        with state.connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        database = True
    except Exception:
        database = False

    return JSONResponse(status_code=200 if database else 503, content={
        "status": "ok" if database else "error",
        "version": request.app.version,
        "started_at": state.started_at,
        "database": database,
    })


@router.get("/status/platform")
async def platform(request: Request, user=Security(apikey_auth)):
    """Return the configuration that determines results.

    Version, host model settings, and hardware and libraries of the running
    workers.
    """
    state = request.app.state
    running = running_workers(state.table_backend, state.workers_table)

    return JSONResponse(content={
        "version": request.app.version,
        "models": state.host_settings.model_dump(mode="json", exclude_defaults=True),
        "workers": hardware([environment for _, environment in running]),
    })


@router.get("/status/workers")
async def workers(request: Request, user=Security(apikey_auth)):
    """Return the running workers and the model each has loaded."""
    state = request.app.state

    return JSONResponse(content=[
        {
            "worker_id": report.worker_id,
            "started_at": report.started_at,
            "seen_at": report.seen_at,
            "model": report.model,
            "environment": environment and environment.model_dump(mode="json", exclude=IDENTITY),
        }
        for report, environment in running_workers(state.table_backend, state.workers_table)
    ])


Model = Annotated[str | None, Query(description="Model name.")]
Application = Annotated[str | None, Query(description="Application id.")]
Since = Annotated[datetime | None, Query(description="Earliest time, ISO 8601. UTC unless a zone is given.")]
Until = Annotated[datetime | None, Query(description="End of the period, exclusive.")]


@router.get("/status/usage")
def usage_status(
    model: Model = None, application: Application = None, since: Since = None, until: Until = None,
    user=Security(apikey_auth),
):
    """Return usage totals for each model and application."""
    conn = get_database_connection()

    try:
        return JSONResponse(content=usage.usage_totals(
            conn, _usage_table(), model=model, application=application, since=since, until=until,
        ))
    finally:
        conn.close()


@router.get("/status/usage/export")
async def usage_export(
    model: Model = None, application: Application = None, since: Since = None, until: Until = None,
    format: Literal["csv", "json"] = "csv", user=Security(apikey_auth),
):
    """Return one record per request, as CSV or JSON."""
    records = usage.usage_records(
        await run_in_threadpool(get_database_connection), _usage_table(),
        model=model, application=application, since=since, until=until,
    )

    if format == "json":
        return StreamingResponse(usage.as_json(records), media_type="application/json")
    return StreamingResponse(usage.as_csv(records), media_type="text/csv; charset=utf-8")
