"""Platform status. Read-only. Hardware data is reported by workers (models/status.py)."""

from fastapi import APIRouter, Request, Security
from fastapi.responses import JSONResponse

from marigold.api.auth import apikey_auth
from marigold.core.worker_status import IDENTITY, hardware, running_workers

router = APIRouter()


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


@router.get("/status/system")
async def system(request: Request, user=Security(apikey_auth)):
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
