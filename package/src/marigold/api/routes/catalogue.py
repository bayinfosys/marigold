"""Model catalogue: lists and model details.

Details add resolved settings, last load, recent lifecycle events and a
usage summary to the catalogue entry. Submissions use POST on the same
address; see inference.py.
"""


from fastapi import Request, Security, APIRouter
from marigold.api.auth import apikey_auth

from marigold.core.db_models import ModelCatalogueItem, WorkerEvent
from marigold.core.enums import ModelType
from marigold.core.model_types import MODEL_TYPES
from marigold.core.model_settings import resolve_settings
from marigold.core.responses import ApiError, ModelDetail, ModelEvent, ModelSummary, ResolvedSetting
from marigold.core.schedule_models import EventType
from marigold.core.usage import model_usage_summary
from marigold.core.catalogue import get_all_models, get_model, get_models_by_type


router = APIRouter()

# Events returned with a model's detail, newest first.
RECENT_EVENTS = 50


def last_load(conn, table: str, model_hash: str) -> ModelEvent | None:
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

    return row and as_event(WorkerEvent.model_validate(row[0]))


def as_event(event: WorkerEvent) -> ModelEvent:
    return ModelEvent.model_validate(event.model_dump(mode="json", include=set(ModelEvent.model_fields)))


def as_summary(item: ModelCatalogueItem) -> ModelSummary:
    return ModelSummary.model_validate(item.model_dump(mode="json"))


@router.get("/models")
async def model_list(request: Request, user=Security(apikey_auth)) -> list[ModelSummary]:
    """List all models in the catalogue."""
    state = request.app.state
    return [as_summary(item) for item in get_all_models(state.table_backend, state.model_catalogue_table)]


@router.get("/models/{model_type}")
async def model_type_list(
    request: Request, model_type: ModelType, user=Security(apikey_auth)
) -> list[ModelSummary]:
    """List the models of one type."""
    state = request.app.state
    items = get_models_by_type(state.table_backend, state.model_catalogue_table, model_type)
    return [as_summary(item) for item in items]


@router.get("/models/{model_type}/{model_name:path}")
async def model_detail(
    request: Request, model_type: ModelType, model_name: str, user=Security(apikey_auth)
) -> ModelDetail:
    """Return a model with its request schema, settings, events and usage."""
    state = request.app.state
    item = get_model(state.table_backend, state.model_catalogue_table, model_type, model_name)

    if item is None:
        raise ApiError(404, f"no such model: {model_type}/{model_name}")

    events = state.table_backend.query(
        state.events_table,
        WorkerEvent,
        model_hash=item.hash,
        limit=RECENT_EVENTS,
        reverse=True,
    )
    settings = resolve_settings(item.type, item.name, item.settings, state.host_settings)
    spec = MODEL_TYPES.get(item.type)

    return ModelDetail(
        **item.model_dump(exclude={"settings"}, include=set(ModelDetail.model_fields)),
        settings={name: ResolvedSetting.model_validate(setting) for name, setting in settings.items()},
        request=spec.request_model.model_json_schema() if spec and spec.served else None,
        last_load=last_load(state.connection, state.events_table, item.hash),
        events=[as_event(event) for event in events],
        usage=model_usage_summary(state.connection, state.usage_table, item.type.value, item.name),
    )
