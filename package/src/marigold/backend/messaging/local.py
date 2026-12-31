"""Notification backend that stores lifecycle events as WorkerEvent rows."""

import logging

from dynawrap.backends.base import DBBackend

from marigold.core.db_models import WorkerEvent
from marigold.core.schedule_models import LifecycleEvent

from marigold.core.messaging import NotificationBackend

logger = logging.getLogger(__name__)


class LocalNotificationBackend(NotificationBackend):
    """Store each published event in the events table.

    Args:
        table_backend: DBBackend holding the events table.
        table:         Events table name.
    """

    def __init__(self, table_backend: DBBackend, table: str):
        self.table_backend = table_backend
        self.table = table

    def publish(self, topic: str, payload: dict) -> None:
        event = LifecycleEvent.model_validate(payload)
        self.table_backend.save(self.table, WorkerEvent.from_lifecycle_event(event))
        logger.debug("event: %s", event.event_type)

    def create_topic(self, topic: str) -> None:
        pass
