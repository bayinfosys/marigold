"""Submission: POST /models/{model_type}/{model_name}.

A model is read about and sent work at one address. One route is made
per model type that MODEL_TYPES serves, so the published schema gives
the body each type takes.
"""

from fastapi import APIRouter, Request, Security
from fastapi.responses import JSONResponse

from marigold.api.auth import apikey_auth
from marigold.core.enums import ModelType
from marigold.core.model_types import MODEL_TYPES, ModelTypeSpec
from marigold.core.receiver_logic import handle_submission
from marigold.core.schemas import SubmissionResponse

router = APIRouter()


def _submit(state, user_id: str, model_type: ModelType, model_name: str, body: dict) -> JSONResponse:
    """Queue a request. The body carries the model's name from here on,
    since it is part of the content hash that identifies the output."""
    model_name = model_name.lower()

    if body["model"] not in (None, model_name):
        return JSONResponse(
            status_code=400,
            content={
                "status": "error",
                "message": f"the path names '{model_name}' and the body '{body['model']}'",
            },
        )

    code, response = handle_submission(
        user_id=user_id,
        body={**body, "model": model_name},
        model_type=model_type,
        catalogue_backend=state.table_backend,
        catalogue_table=state.model_catalogue_table,
        queue_backend=state.queue_backend,
        notification_backend=state.notification_backend,
        results_cache=state.results_cache,
        topic=state.topic,
    )

    headers = {}

    # Error responses carry no message_id.
    if code < 400 and "message_id" in response:
        headers["Location"] = f"/outputs/{response['message_id']}"

    return JSONResponse(status_code=code, content=response, headers=headers)


def _add_route(model_type: ModelType, spec: ModelTypeSpec) -> None:
    async def submit(
        request: Request, model_name: str, body: spec.request_model, user=Security(apikey_auth)
    ):
        return _submit(request.app.state, user.id, model_type, model_name, body.model_dump())

    router.add_api_route(
        # A model's name holds slashes, so it ends the path.
        f"/models/{model_type.value}/{{model_name:path}}",
        submit,
        methods=["POST"],
        name="submit_" + model_type.value.replace("-", "_"),
        description=spec.description,
        response_model=SubmissionResponse,
    )


for _model_type, _spec in MODEL_TYPES.items():
    if _spec.served:
        _add_route(_model_type, _spec)
