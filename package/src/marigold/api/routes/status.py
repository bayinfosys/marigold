"""Platform status. Read-only. Hardware data is reported by workers (models/status.py)."""

import os

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, Response, Security
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from marigold.api.auth import apikey_auth
from marigold.core import usage
from marigold.core.database import get_database_connection
from marigold.core.queue_status import PERIOD, queue_statuses
from marigold.core.responses import (
    LoadedModel, PlatformStatus, QueueStatus, ServiceStatus, UsageDocument, UsageTotals, WorkerReport,
)
from marigold.core.worker_status import distinct_hardware, hardware_of, running_workers

router = APIRouter()


def _usage_table() -> str:
    return os.getenv("MARIGOLD_USAGE_TABLE", "usage")


@router.get("/status", responses={503: {"model": ServiceStatus}})
def status(request: Request, response: Response) -> ServiceStatus:
    """Return version, start time and database state. 503 if the database is unreachable."""
    state = request.app.state

    try:
        with state.database.cursor() as cursor:
            cursor.execute("SELECT 1")
        database = True
    except Exception:
        database = False
        response.status_code = 503

    return ServiceStatus(
        status="ok" if database else "error",
        version=request.app.version,
        started_at=state.started_at,
        database=database,
    )


@router.get("/status/platform")
def platform(request: Request, user=Security(apikey_auth)) -> PlatformStatus:
    """Return the configuration that determines results.

    Version, host model settings, and hardware and libraries of the running
    workers.
    """
    state = request.app.state
    running = running_workers(state.table_backend, state.workers_table)

    return PlatformStatus(
        version=request.app.version,
        models=state.host_settings.model_dump(mode="json", exclude_defaults=True),
        workers=distinct_hardware([environment for _, environment in running]),
    )


@router.get("/status/workers")
def workers(request: Request, user=Security(apikey_auth)) -> list[WorkerReport]:
    """Return the running workers and the model each has loaded."""
    state = request.app.state

    return [
        WorkerReport(
            worker_id=report.worker_id,
            started_at=report.started_at,
            seen_at=report.seen_at,
            model=LoadedModel.model_validate(report.model) if report.model else None,
            environment=hardware_of(environment) if environment else None,
        )
        for report, environment in running_workers(state.table_backend, state.workers_table)
    ]


@router.get("/status/queues")
def queues(
    request: Request,
    period: Annotated[int, Query(ge=1, le=86400, description="Seconds over which requests are counted.")] = PERIOD,
    user=Security(apikey_auth),
) -> list[QueueStatus]:
    """Return the waiting and running requests, and the throughput, of each model."""
    state = request.app.state

    return queue_statuses(
        state.database, state.table_backend, state.queue_backend,
        state.model_catalogue_table, state.events_table, period=period,
    )


Model = Annotated[str | None, Query(description="Model name.")]
Application = Annotated[str | None, Query(description="Application id.")]
Since = Annotated[datetime | None, Query(description="Earliest time, ISO 8601. UTC unless a zone is given.")]
Until = Annotated[datetime | None, Query(description="End of the period, exclusive.")]


@router.get("/status/usage")
def usage_status(
    model: Model = None, application: Application = None, since: Since = None, until: Until = None,
    user=Security(apikey_auth),
) -> list[UsageTotals]:
    """Return usage totals for each model and application."""
    conn = get_database_connection()

    try:
        return usage.usage_totals(
            conn, _usage_table(), model=model, application=application, since=since, until=until,
        )
    finally:
        conn.close()


@router.get(
    "/status/usage/export",
    response_class=StreamingResponse,
    responses={200: {"model": UsageDocument, "content": {"text/csv": {}}}},
)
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
