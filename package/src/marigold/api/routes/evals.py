"""Evaluation results of installed applications. Read-only.

Evaluations are started by the CLI: the API cannot create containers.
"""

import io
import os

from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Request, Security
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

from marigold.api.auth import apikey_auth
from marigold.core.catalogue import get_application
from marigold.evals import results

router = APIRouter()


def _error(status_code: int, message: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"status": "error", "message": message})


async def _runs(request: Request, name: str) -> list[results.Run] | None:
    """Return the stored runs, or None when the application is not installed."""
    state = request.app.state

    # The catalogue lookup also restricts name to a valid directory.
    if get_application(state.table_backend, state.applications_table, name) is None:
        return None

    root = Path(os.getenv("MARIGOLD_APPLICATIONS_ROOT", "/data/applications"))
    return await run_in_threadpool(results.read_runs, root / name / "evals")


@router.get("/apps/{name}/evals")
async def evals_status(request: Request, name: str, user=Security(apikey_auth)):
    """Progress and failures of each evaluation."""
    runs = await _runs(request, name)

    if runs is None:
        return _error(404, f"no application '{name}' is installed on this host")

    return JSONResponse(content=[results.as_status(run) for run in runs])


@router.get("/apps/{name}/evals/export")
async def evals_export(
    request: Request, name: str, format: Literal["csv", "json"] = "csv", user=Security(apikey_auth),
):
    """Every stored row, as CSV or JSON."""
    runs = await _runs(request, name)

    if runs is None:
        return _error(404, f"no application '{name}' is installed on this host")
    if not runs:
        return _error(404, f"application '{name}' has no stored evaluations")

    if format == "json":
        return JSONResponse(content=results.as_document(name, runs))

    file = io.StringIO()
    results.write_csv(runs, file)
    return Response(file.getvalue(), media_type="text/csv; charset=utf-8")
