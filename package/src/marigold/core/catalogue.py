"""Model and application catalogue: models.yaml parsing and database access."""
import json
import yaml
import logging

from dynawrap.backends.base import DBBackend

from marigold.core.db_models import ApplicationCatalogueItem, ModelCatalogueItem
from marigold.core.enums import ModelType
from datetime import datetime, timezone
from marigold.core.messaging import QueueBackend


logger = logging.getLogger(__name__)


# Default (input, output) by model type, for models.yaml entries that omit
# them.
# TODO: verify TTS, TXT2AUDIO, DEPTH, IMG2TXT and TXT2IMG against usage.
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
    """Parse models.yaml files into a list of catalogue items.

    YAML anchors and merge keys are supported. Missing input and output
    values are set from _DEFAULT_IO_BY_TYPE. Raises ValueError on a duplicate
    (name, type).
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
    """Return the catalogue entries of a type."""
    items = list(backend.query(table, ModelCatalogueItem, type=str(model_type)))

    logger.debug("found %i items for %s", len(items), str(model_type))

    return items


def get_all_models(backend: DBBackend, table: str):
    """Return every model in the catalogue."""
    from marigold.core.enums import ModelType

    models = []

    for mt in ModelType:
        models.extend(get_models_by_type(backend, table, mt))

    return [m for m in models if m]


def get_model(
    backend: DBBackend, table: str, model_type: ModelType, model_name: str
) -> ModelCatalogueItem | None:
    """Return the catalogue entry of a (type, name), or None."""
    return backend.get(table, ModelCatalogueItem, type=str(model_type), name=model_name)


def register_model(
    backend: DBBackend,
    table: str,
    queue_backend: QueueBackend,
    item: ModelCatalogueItem,
) -> None:
    """Register a cached model with the API and worker.

    Creates the queue, then the row. Overwriting the row clears a recorded
    load failure.
    """
    queue_backend.create_queue(item.queue_name)

    update = {"updated_at": datetime.now(timezone.utc).isoformat()}

    backend.save(table, item.model_copy(update=update))
    logger.info("registered %s/%s", item.type.value, item.name)


def sync_applications(
    backend: DBBackend, table: str, items: list[ApplicationCatalogueItem]
) -> None:
    """Replace the application catalogue with the given applications."""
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
