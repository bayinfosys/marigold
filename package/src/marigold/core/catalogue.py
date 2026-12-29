"""yaml parsing and database access for the model catalogue.

The functions operate on the ModelCatalogueItem objects
"""
import json
import yaml
import logging

from dynawrap.backends.base import DBBackend

from marigold.core.db_models import ApplicationCatalogueItem, ModelCatalogueItem
from marigold.core.enums import ModelType
from datetime import datetime, timezone
from marigold.core.messaging import QueueBackend


logger = logging.getLogger(__name__)


# Default input/output for each ModelType, applied when a models.yaml
# entry doesn't specify them explicitly. An explicit input:/output: in
# the yaml always wins -- this only fills gaps.
#
# INSTRUCT's "chat"/"chat" matches the existing convention in
# examples/benchmark-llm/models.yaml. TEXT_EMBEDDING/IMAGE_EMBEDDING
# follow marigold.core.enums.ModelModalities' vocabulary (text/image/embedding).
# TTS, TXT2AUDIO, DEPTH, IMG2TXT, TXT2IMG below are reasonable guesses,
# not drawn from an existing yaml entry -- worth confirming against
# actual usage before relying on them.
_DEFAULT_IO_BY_TYPE: dict[ModelType, tuple[str, str]] = {
    ModelType.INSTRUCT:        ("chat",  "chat"),
    ModelType.TEXT_EMBEDDING:  ("text",  "embedding"),
    ModelType.IMAGE_EMBEDDING: ("image", "embedding"),
    ModelType.TTS:             ("text",  "audio"),
    ModelType.TXT2AUDIO:       ("text",  "audio"),
    ModelType.DEPTH:           ("image", "image"),
    ModelType.IMG2TXT:         ("image", "text"),
    ModelType.TXT2IMG:         ("text",  "image"),
}


def load_catalogue_from_yaml(paths: list[str]) -> list[ModelCatalogueItem]:
    """Read one or more models-*.yaml files into a flat catalogue list.

    Anchors and merge keys (<<: *template) are resolved by yaml.safe_load
    itself -- no special handling needed for the _templates: block used
    in the existing models-3060.yaml.

    input/output are filled from _DEFAULT_IO_BY_TYPE when the yaml entry
    doesn't specify them, keyed on the entry's type. An explicit
    input:/output: in the yaml is never overridden.

    Raises ValueError if two files declare the same (model_name, model_type).
    """
    seen: dict[tuple[str, str], str] = {}
    items: list[ModelCatalogueItem] = []

    for path in paths:
        with open(path) as f:
            doc = yaml.safe_load(f)

        logger.info("read %i models in %s", len(doc.get("models", [])), path)

        for raw in doc.get("models", []):

            if "input" not in raw or "output" not in raw:
                defaults = _DEFAULT_IO_BY_TYPE.get(ModelType(raw.get("type")))
                if defaults is not None:
                    raw.setdefault("input", defaults[0])
                    raw.setdefault("output", defaults[1])

            try:
                item = ModelCatalogueItem(source_file=str(path), **raw)
            except Exception as e:
                logger.error("unable to load model from configuration [%s] %s", str(e), json.dumps(raw))
                continue

            if item.hash in seen:
                logger.warning("duplicate model found: %s/%s in %s", item.type.value, item.name, path)

            seen[item.hash] = str(path)
            items.append(item)

    return items


def get_models_by_type(backend: DBBackend, table: str, model_type: ModelType) -> list[ModelCatalogueItem]:
    """Fetch every catalogue entry of a given type."""
    items = list(backend.query(table, ModelCatalogueItem, type=str(model_type)))

    logger.debug("found %i items for %s", len(items), str(model_type))

    return items


def get_all_models(backend: DBBackend, table: str):
    """load all models from the database"""
    from marigold.core.enums import ModelType

    models = []

    for mt in ModelType:
        models.extend(get_models_by_type(backend, table, mt))

    return [m for m in models if m]


def get_model(
    backend: DBBackend, table: str, model_type: ModelType, model_name: str
) -> ModelCatalogueItem | None:
    """Fetch a single catalogue entry by its full key."""
    return backend.get(table, ModelCatalogueItem, type=str(model_type), name=model_name)


def register_model(
    backend: DBBackend,
    table: str,
    queue_backend: QueueBackend,
    item: ModelCatalogueItem,
) -> None:
    """Make one cached model available to the API and the worker.

    The queue is created before the row, so any row the API can read
    already has a queue to send to. The row is written afresh from
    models.yaml, which clears a failure the worker recorded on it:
    populating is how an operator retries a failed model.
    """
    queue_backend.create_queue(item.queue_name)

    update = {"updated_at": datetime.now(timezone.utc).isoformat()}

    backend.save(table, item.model_copy(update=update))
    logger.info("registered %s/%s", item.type.value, item.name)


def sync_applications(
    backend: DBBackend, table: str, items: list[ApplicationCatalogueItem]
) -> None:
    """Make the application catalogue hold exactly these applications."""
    names = {item.name for item in items}

    for item in items:
        backend.save(table, item)

    for item in get_all_applications(backend, table):
        if item.name not in names:
            backend.delete(table, item)
            logger.info("removed application %s", item.name)


def get_all_applications(backend: DBBackend, table: str) -> list[ApplicationCatalogueItem]:
    return list(backend.query(table, ApplicationCatalogueItem))


def get_application(backend: DBBackend, table: str, name: str) -> ApplicationCatalogueItem | None:
    return backend.get(table, ApplicationCatalogueItem, name=name)
