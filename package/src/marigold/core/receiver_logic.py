import logging
import threading

from hashlib import md5

from marigold.core.messaging import NotificationBackend, QueueBackend
from dynawrap.backends.postgres import PostgresBackend
from marigold.core.catalogue import get_model
from marigold.core.enums import ModelType, StatusCode
from marigold.core.responses import ApiError
from marigold.core.schemas import DeleteCacheResponse, PollResponse, SubmissionResponse
from marigold.core.schedule_models import MarigoldMessage, EventType, LifecycleEvent
from marigold.core.results_cache import ResultsCache

logger = logging.getLogger(__name__)

# Held from the check for a stored job until the job is queued. Identical
# requests in different threads create one job.
_submitting = threading.Lock()


def handle_submission(
    user_id: str,
    body: dict,
    model_type: ModelType,
    catalogue_backend: PostgresBackend,
    catalogue_table: str,
    queue_backend: QueueBackend,
    notification_backend: NotificationBackend,
    results_cache: ResultsCache,
    topic: str,
) -> SubmissionResponse:
    """Validate, deduplicate and enqueue a request.

    message_id is a hash of the model type and the body, which includes the
    model name. The type is included because several types share a request
    schema.

    Stored results are returned without creating a job, except errors, which
    are resubmitted.

    Raises ApiError: 400 for an unknown model, 409 for a model that failed to
    load, 500 when the queue is unavailable. 400 and 409 create no result
    record.
    """
    model_name = body.get("model")
    if not model_name:
        raise ApiError(400, "model field required")

    model_name = model_name.lower()
    body_hash = md5(f"{model_type.value}{body}".encode()).hexdigest()
    message_id = "API#" + body_hash

    with _submitting:
        existing = results_cache.get_status(user_id, message_id)
        if existing and existing != "error":
            logger.info("[%s/%s] cache hit status=%s", user_id, message_id, existing)
            return SubmissionResponse(message_id=body_hash, status=existing)

        model = get_model(catalogue_backend, catalogue_table, model_type, model_name)
        if model is None:
            logger.warning("[%s] unknown model: '%s' (%s)", user_id, model_name, model_type)
            raise ApiError(400, "unknown model")

        if model.failed_reason:
            logger.warning(
                "[%s] model unavailable: '%s' (%s): %s",
                user_id, model_name, model_type, model.failed_reason,
            )
            raise ApiError(409, model.failed_reason, StatusCode.MODEL_LOAD_FAILED)

        results_cache.create(user_id, message_id, status="queued")
        logger.info("[%s/%s] queued for model '%s'", user_id, message_id, model_name)

        msg = MarigoldMessage(
            user_id=user_id,
            message_id=message_id,
            model_type=model.type,
            model_name=model_name,
            model_inputs=body,
        )

        logger.info("[%s/%s] submitting %s to %s", user_id, message_id, msg.model_dump_json()[:200], model.queue_name)

        try:
            queue_backend.send(model.queue_name, msg.model_dump(), message_id=message_id)
        except Exception as e:
            logger.exception("[%s/%s] failed to enqueue: %s", user_id, message_id, e)
            results_cache.write_error(user_id, message_id, "failed to enqueue", StatusCode.UNSPECIFIED)
            raise ApiError(500, "internal error") from e

    try:
        event = LifecycleEvent(
            event_type=EventType.REQUEST_QUEUED,
            model_name=model_name,
            model_hash=model.hash,
            message_id=message_id,
            payload={"user_id": user_id, "model_type": model.type},
        )
        notification_backend.publish(topic, event.model_dump())
    except Exception as e:
        logger.warning("[%s/%s] failed to publish lifecycle event: %s", user_id, message_id, e)

    return SubmissionResponse(message_id=body_hash)


def handle_status(user_id: str, message_id: str, results_cache: ResultsCache) -> PollResponse:
    """Return a job from the results cache. Raises ApiError 404 for an unknown job."""
    full_id = "API#" + message_id
    status = results_cache.get_status(user_id, full_id)

    if not status:
        raise ApiError(404, "job not found")

    if status not in ("complete", "error"):
        return PollResponse(status=status, message_id=message_id)

    return PollResponse(
        status=status,
        message_id=message_id,
        code=results_cache.get_code(user_id, full_id) or StatusCode.OK,
        result=results_cache.get_response(user_id, full_id),
    )


def handle_delete(user_id: str, message_id: str, results_cache: ResultsCache) -> DeleteCacheResponse:
    """Delete a job from the results cache."""
    results_cache.delete(user_id, "API#" + message_id)
    return DeleteCacheResponse(message_id=message_id)
