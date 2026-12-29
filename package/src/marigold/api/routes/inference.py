"""Submission routes, one per model type that MODEL_TYPES serves.

The route called fixes the model type: a request to /gen/instruct is
always for an instruct model, whatever its body says.
"""

from fastapi import APIRouter, Request, Security

from marigold.api.auth import apikey_auth
from marigold.api.routes._submit import _submit
from marigold.core.enums import ModelType
from marigold.core.model_types import MODEL_TYPES, ModelTypeSpec
from marigold.core.schemas import SubmissionResponse

router = APIRouter()


def _add_route(model_type: ModelType, spec: ModelTypeSpec) -> None:
    async def submit(request: Request, body: spec.request_model, user=Security(apikey_auth)):
        return await _submit(request, user.id, body.model_dump(), model_type, spec.mode)

    router.add_api_route(
        spec.route,
        submit,
        methods=["POST"],
        name=f"{spec.mode.value}_{spec.task}".replace("-", "_"),
        description=spec.description,
        response_model=SubmissionResponse,
        tags=[spec.mode.value],
    )


for _model_type, _spec in MODEL_TYPES.items():
    if _spec.served:
        _add_route(_model_type, _spec)
