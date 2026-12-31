"""Queue message and lifecycle event schemas.

Used by API submission, the worker and model loaders.
"""
import logging
import os
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from pydantic import BaseModel


logger = logging.getLogger(__name__)
logger.setLevel(os.getenv("LOG_LEVEL", "INFO"))


class MarigoldMessage(BaseModel):
    """Message body of every model queue.

    model_inputs is passed to the model handler unchanged. Other fields are
    used for routing, logging and result storage.
    """

    user_id: str
    message_id: str
    model_type: str
    model_name: str
    model_inputs: Dict[str, Any]


def make_job_id(message: MarigoldMessage) -> str:
    """Return the results cache key of a message: its message_id."""
    return message.message_id


class EventType:
    REQUEST_QUEUED = "REQUEST_QUEUED"
    REQUEST_DEQUEUED = "REQUEST_DEQUEUED"
    WORKER_LAUNCHING = "WORKER_LAUNCHING"
    WORKER_STARTED = "WORKER_STARTED"
    MODEL_LOADING = "MODEL_LOADING"
    MODEL_LOADED = "MODEL_LOADED"
    MODEL_LOAD_FAILED = "MODEL_LOAD_FAILED"
    REQUEST_PROCESSING = "REQUEST_PROCESSING"
    REQUEST_COMPLETE = "REQUEST_COMPLETE"
    REQUEST_ERROR = "REQUEST_ERROR"
    WORKER_IDLE = "WORKER_IDLE"
    WORKER_EXITING = "WORKER_EXITING"
    INSTANCE_START = "INSTANCE_START"
    INSTANCE_TERMINATE = "INSTANCE_TERMINATE"


class LifecycleEvent(BaseModel):
    """State change of a request, model or worker.

    Published through a NotificationBackend and stored as a WorkerEvent.
    """
    event_type: str
    model_name: str
    model_hash: str
    message_id: Optional[str] = None
    timestamp: str = ""
    payload: dict = {}

    def model_post_init(self, __context):
        if not self.timestamp:
            self.timestamp = datetime.now(timezone.utc).isoformat()

    def post(self) -> None:
        raise NotImplementedError("LIFECYCLE_TOPICS unavailable")
