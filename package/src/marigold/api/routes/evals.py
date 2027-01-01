"""Evaluation results of installed applications. Read-only.

Evaluations are started by the CLI: the API cannot create containers.
"""

import io
import os

from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Request, Security
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from marigold.api.auth import apikey_auth
from marigold.core.catalogue import get_application
from marigold.core.responses import ApiError
from marigold.evals import results

router = APIRouter()


async def _runs(request: Request, name: str) -> list[results.Run]:
    """Return the stored runs. Raises ApiError 404 when the application is not installed."""
    state = request.app.state

    # The catalogue lookup also restricts name to a valid directory.
    if await run_in_threadpool(get_application, state.table_backend, state.applications_table, name) is None:
        raise ApiError(404, f"no application '{name}' is installed on this host")

    root = Path(os.getenv("MARIGOLD_APPLICATIONS_ROOT", "/data/applications"))
    return await run_in_threadpool(results.read_runs, root / name / "evals")


@router.get("/apps/{name}/evals")
async def evals_status(
    request: Request, name: str, user=Security(apikey_auth),
) -> list[results.EvaluationStatus]:
    """Progress and failures of each evaluation."""
    return [results.as_status(run) for run in await _runs(request, name)]


@router.get(
    "/apps/{name}/evals/export",
    responses={200: {"model": results.EvaluationDocument, "content": {"text/csv": {}}}},
)
async def evals_export(
    request: Request, name: str, format: Literal["csv", "json"] = "csv", user=Security(apikey_auth),
) -> Response:
    """Every stored row, as CSV or JSON."""
    runs = await _runs(request, name)

    if not runs:
        raise ApiError(404, f"application '{name}' has no stored evaluations")

    if format == "json":
        document = results.as_document(name, runs)
        return Response(document.model_dump_json(by_alias=True), media_type="application/json")

    file = io.StringIO()
    results.write_csv(runs, file)
    return Response(file.getvalue(), media_type="text/csv; charset=utf-8")
