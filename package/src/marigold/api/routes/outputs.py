"""Job outputs: /outputs/{message_id}.

message_id is a hash of the model type and request body, including the
model name. Identical submissions share a message_id and stored output.
"""

import posixpath

from fastapi import APIRouter, Request, Response, Security
from fastapi.responses import JSONResponse, StreamingResponse

from marigold.core.schemas import DeleteCacheResponse, PollResponse
from marigold.api.auth import apikey_auth
from marigold.core.receiver_logic import handle_delete, handle_status
from marigold.core.responses import ApiError
from marigold.core.storage import ObjectNotFound, StorageError, get_storage

router = APIRouter()


@router.get(
    "/outputs/{message_id}",
    description="the output of a submission, or its status until there is one",
    response_model=PollResponse,
    response_model_exclude_unset=True,
)
async def poll_result(
    request: Request, response: Response, message_id: str, user=Security(apikey_auth),
) -> PollResponse:
    job = handle_status(user.id, message_id, request.app.state.results_cache)
    response.status_code = 200 if job.ended else 202
    return job


@router.delete("/outputs/{message_id}", description="delete a stored output")
async def delete_result(
    request: Request, message_id: str, user=Security(apikey_auth),
) -> DeleteCacheResponse:
    return handle_delete(user.id, message_id, request.app.state.results_cache)


@router.get(
    "/outputs/{message_id}/{field}",
    description="one binary field of an output, such as an image",
)
async def get_output(
    request: Request,
    message_id: str,
    field: str,
    user=Security(apikey_auth),
):
    """Return one binary output with its stored Content-Type.

    202: job queued or running. 404: unknown job, failed job, undeclared
    field, or missing object.
    """
    job = handle_status(user.id, message_id, request.app.state.results_cache)

    if not job.ended:
        return JSONResponse(status_code=202, content=job.model_dump(mode="json", exclude_unset=True))

    if job.status == "error":
        raise ApiError(404, "job ended in error; it has no outputs")

    ref = ((job.result or {}).get("outputs") or {}).get(field)

    if not ref:
        raise ApiError(404, f"no output field '{field}' on this job")

    key, mimetype = ref["path"], ref["mimetype"]
    storage = get_storage()

    try:
        stat = storage.stat(key)
    except ObjectNotFound:
        raise ApiError(404, "output is missing from the object store")
    except StorageError:
        raise ApiError(502, "object store unavailable")

    headers = {
        "Content-Length": str(stat.size),
        "Content-Disposition": f'inline; filename="{posixpath.basename(key)}"',
    }

    if ref.get("sha256"):
        headers["ETag"] = f'"{ref["sha256"]}"'

    return StreamingResponse(storage.stream(key), media_type=mimetype, headers=headers)
