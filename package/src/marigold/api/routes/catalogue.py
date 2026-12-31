"""Model catalogue: lists and model details.

Details add resolved settings, last load, recent lifecycle events and a
usage summary to the catalogue entry. Submissions use POST on the same
address; see inference.py.
"""


from fastapi import Request, Security, APIRouter
from fastapi.responses import JSONResponse
from marigold.api.auth import apikey_auth

from marigold.core.db_models import WorkerEvent
from marigold.core.enums import ModelType
from marigold.core.model_types import MODEL_TYPES
from marigold.core.model_settings import resolve_settings
from marigold.core.schedule_models import EventType
from marigold.core.usage import model_usage_summary
from marigold.core.catalogue import get_all_models, get_model, get_models_by_type


router = APIRouter()

# Events returned with a model's detail, newest first.
RECENT_EVENTS = 50

# Event fields included in model details.
EVENT_FIELDS = {"timestamp", "event_type", "message_id", "payload"}


def last_load(conn, table: str, model_hash: str) -> dict | None:
    """Return the latest MODEL_LOADED or MODEL_LOAD_FAILED event, or None.

    Filters on row data: the sort key begins with the timestamp.
    """
    pk = WorkerEvent.format_key(WorkerEvent.pk_pattern, model_hash=model_hash)

    with conn.cursor() as cursor:
        cursor.execute(
            f"SELECT data FROM {table} WHERE pk = %s"
            " AND data->>'event_type' IN (%s, %s)"
            " ORDER BY sk DESC LIMIT 1",
            (pk, EventType.MODEL_LOADED, EventType.MODEL_LOAD_FAILED),
        )
        row = cursor.fetchone()

    if row is None:
        return None

    return WorkerEvent.model_validate(row[0]).model_dump(mode="json", include=EVENT_FIELDS)


@router.get("/models")
async def model_list(request: Request, user=Security(apikey_auth)):
    table = request.app.state.model_catalogue_table
    backend = request.app.state.table_backend
    items = get_all_models(backend, table)

    return JSONResponse(status_code=200, content=[i.model_dump(mode="json") for i in items])


@router.get("/models/{model_type}")
async def model_type_list(
    request: Request, model_type: ModelType, user=Security(apikey_auth)
):
    table = request.app.state.model_catalogue_table
    backend = request.app.state.table_backend
    items = get_models_by_type(backend, table, model_type)

    return JSONResponse(status_code=200, content=[i.model_dump(mode="json") for i in items])


@router.get("/models/{model_type}/{model_name:path}")
async def model_detail(
    request: Request, model_type: ModelType, model_name: str, user=Security(apikey_auth)
):
    table = request.app.state.model_catalogue_table
    backend = request.app.state.table_backend

    item = get_model(backend, table, model_type, model_name)

    if item is None:
        return JSONResponse(
            status_code=404,
            content={"status": "error", "message": f"no such model: {model_type}/{model_name}"},
        )

    events = request.app.state.table_backend.query(
        request.app.state.events_table,
        WorkerEvent,
        model_hash=item.hash,
        limit=RECENT_EVENTS,
        reverse=True,
    )

    content = item.model_dump(mode="json")
    spec = MODEL_TYPES.get(item.type)
    content["request"] = spec.request_model.model_json_schema() if spec and spec.served else None
    content["settings"] = resolve_settings(
        item.type, item.name, item.settings, request.app.state.host_settings
    )
    content["last_load"] = last_load(
        request.app.state.connection, request.app.state.events_table, item.hash
    )
    content["events"] = [event.model_dump(mode="json", include=EVENT_FIELDS) for event in events]
    content["usage"] = model_usage_summary(
        request.app.state.connection, request.app.state.usage_table, item.type, item.name
    )

    return JSONResponse(status_code=200, content=content)
