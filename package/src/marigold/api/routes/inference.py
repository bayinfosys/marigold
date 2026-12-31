"""Job submission: POST /models/{model_type}/{model_name}.

The model type in the path selects the schema of the body. Several types
accept the same fields, so the type cannot be determined from the body.
"""

from typing import Annotated, Any, Union

from fastapi import APIRouter, Body, Request, Response, Security
from fastapi.exceptions import RequestValidationError
from pydantic import PlainValidator, ValidationError

from marigold.api.auth import apikey_auth
from marigold.core.enums import ModelType
from marigold.core.model_types import MODEL_TYPES
from marigold.core.receiver_logic import handle_submission
from marigold.core.responses import ApiError
from marigold.core.schemas import ModelRequest, SubmissionResponse

router = APIRouter()

SCHEMAS: dict[ModelType, type[ModelRequest]] = {
    model_type: spec.request_model for model_type, spec in MODEL_TYPES.items()
    if spec.served and issubclass(spec.request_model, ModelRequest)
}

# Published as one of the request schemas. Validated by parse().
RequestBody = Annotated[
    Any,
    PlainValidator(
        lambda value: value,
        json_schema_input_type=Union[tuple(SCHEMAS.values())],
    ),
]

DESCRIPTION = """Submit a job. The model type determines the request schema.

| model_type | Request schema | Description |
|---|---|---|
""" + "\n".join(
    f"| `{model_type.value}` | {schema.__name__} | {MODEL_TYPES[model_type].description} |"
    for model_type, schema in SCHEMAS.items()
)


def parse(model_type: ModelType, body: Any) -> ModelRequest:
    """Validate a body with the request schema of a model type.

    Raises ApiError 404 for a type that accepts no requests, and
    RequestValidationError for an invalid body.
    """
    if model_type not in SCHEMAS:
        raise ApiError(404, f"model type '{model_type.value}' accepts no requests")

    try:
        return SCHEMAS[model_type].model_validate(body)
    except ValidationError as e:
        errors = [{**error, "loc": ("body", *error["loc"])} for error in e.errors(include_url=False)]
        raise RequestValidationError(errors, body=body) from None


@router.post(
    # Last path parameter: model names contain slashes.
    "/models/{model_type}/{model_name:path}",
    description=DESCRIPTION,
    response_model=SubmissionResponse,
    response_model_exclude_none=True,
)
async def submit(
    request: Request, response: Response, model_type: ModelType, model_name: str, body: Annotated[RequestBody, Body()],
    user=Security(apikey_auth),
) -> SubmissionResponse:
    state = request.app.state
    model_name = model_name.lower()
    parsed = parse(model_type, body)

    if parsed.model not in (None, model_name):
        raise ApiError(400, f"the path names '{model_name}' and the body '{parsed.model}'")

    submission = handle_submission(
        user_id=user.id,
        # The message ID is a hash of this body, model name included.
        body={**parsed.model_dump(), "model": model_name},
        model_type=model_type,
        catalogue_backend=state.table_backend,
        catalogue_table=state.model_catalogue_table,
        queue_backend=state.queue_backend,
        notification_backend=state.notification_backend,
        results_cache=state.results_cache,
        topic=state.topic,
    )
    response.headers["Location"] = f"/outputs/{submission.message_id}"
    return submission
