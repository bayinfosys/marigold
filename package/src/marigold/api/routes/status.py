"""What the platform is running on, and what it is doing.

Read-only. The API sees no devices: the workers do, and report them
(models/status.py).
"""

from fastapi import APIRouter, Request, Security
from fastapi.responses import JSONResponse

from marigold.api.auth import apikey_auth
from marigold.core.worker_status import IDENTITY, hardware, running_workers

router = APIRouter()


@router.get("/status")
async def status(request: Request):
    """Whether the platform answers, and its version."""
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
    """What a result depends on here: the version, the host's model
    settings, and the hardware and libraries of the workers that are
    running. It changes only when one of those does."""
    state = request.app.state
    running = running_workers(state.table_backend, state.workers_table)

    return JSONResponse(content={
        "version": request.app.version,
        "models": state.host_settings.model_dump(mode="json", exclude_defaults=True),
        "workers": hardware([environment for _, environment in running]),
    })


@router.get("/status/workers")
async def workers(request: Request, user=Security(apikey_auth)):
    """The workers that are running, and the model each holds."""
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
