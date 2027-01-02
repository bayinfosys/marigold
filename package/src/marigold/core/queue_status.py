"""Queue status: waiting and running requests for each model, and its latest activity."""

from dynawrap.backends.base import DBBackend

from marigold.core.catalogue import get_all_models
from marigold.core.messaging import QueueBackend
from marigold.core.responses import QueueStatus
from marigold.core.schedule_models import EventType

# Event sort keys are EVENT#<timestamp>#<event type>. Read backwards on the
# index (pk, sk).
_LAST = """
    SELECT split_part(sk, '#', 2)
    FROM {table}
    WHERE pk = %s AND sk LIKE %s
    ORDER BY sk DESC
    LIMIT 1
"""


def queue_statuses(
    conn, backend: DBBackend, queues: QueueBackend, catalogue_table: str, events_table: str,
) -> list[QueueStatus]:
    """Return the status of every model's queue, longest first."""

    def last(model_hash: str, type: EventType) -> str | None:
        """Return the time of a model's latest event of a type."""
        with conn.cursor() as cursor:
            cursor.execute(_LAST.format(table=events_table), (f"WORKER#{model_hash}", f"EVENT#%#{type}"))
            row = cursor.fetchone()
        return row[0] if row else None

    statuses = [
        QueueStatus(
            model_type=model.type,
            model_name=model.name,
            failed_reason=model.failed_reason,
            **queues.content(model.queue_name)._asdict(),
            last_queued_at=last(model.hash, EventType.REQUEST_QUEUED),
            last_dequeued_at=last(model.hash, EventType.REQUEST_DEQUEUED),
        )
        for model in get_all_models(backend, catalogue_table)
    ]
    return sorted(statuses, key=lambda s: (-s.waiting - s.running, s.model_type, s.model_name))
