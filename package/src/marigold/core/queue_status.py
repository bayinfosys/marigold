"""Queue status: waiting and running requests, and throughput, for each model.

Queue contents are read from the queue. Times and counts are read from the
lifecycle events.
"""

from datetime import datetime, timedelta, timezone

from dynawrap.backends.base import DBBackend

from marigold.core.catalogue import get_all_models
from marigold.core.messaging import QueueBackend
from marigold.core.responses import QueueStatus
from marigold.core.schedule_models import EventType

# Seconds over which requests are counted. Default.
PERIOD = 300

# Event sort keys are EVENT#<timestamp>#<event type>. The index on (pk, sk)
# answers both statements.
_COUNTS = """
    SELECT split_part(sk, '#', 3), count(*), min(split_part(sk, '#', 2))
    FROM {table}
    WHERE pk = %(pk)s AND sk >= %(since)s
    GROUP BY 1
"""

_LAST = """
    SELECT split_part(sk, '#', 2)
    FROM {table}
    WHERE pk = %(pk)s AND sk LIKE %(type)s
    ORDER BY sk DESC
    LIMIT 1
"""


def _remaining(requests: int, completed: int, first: str | None, now: datetime) -> float | None:
    """Return the seconds to end requests at the rate since first, or None without a rate."""
    if not requests:
        return 0
    if not completed or not first:
        return None
    return requests * (now - datetime.fromisoformat(first)).total_seconds() / completed


def queue_statuses(
    conn, backend: DBBackend, queues: QueueBackend, catalogue_table: str, events_table: str,
    period: int = PERIOD, now: datetime | None = None,
) -> list[QueueStatus]:
    """Return the status of every model's queue, longest first.

    Args:
        period:     seconds over which requests are counted.
    """
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(seconds=period)).isoformat(timespec="microseconds")
    statuses = []

    def select(statement: str, **values) -> list[tuple]:
        with conn.cursor() as cursor:
            cursor.execute(statement.format(table=events_table), values)
            return cursor.fetchall()

    def last(pk: str, type: str) -> str | None:
        return next((time for time, in select(_LAST, pk=pk, type=f"EVENT#%#{type}")), None)

    for model in get_all_models(backend, catalogue_table):
        pk = f"WORKER#{model.hash}"
        events = {type: (count, first) for type, count, first in select(_COUNTS, pk=pk, since=f"EVENT#{since}")}
        queued, completed, failed = (
            events.get(type, (0, None))[0]
            for type in (EventType.REQUEST_QUEUED, EventType.REQUEST_COMPLETE, EventType.REQUEST_ERROR)
        )
        _, first = events.get(EventType.REQUEST_DEQUEUED, (0, None))
        content = queues.content(model.queue_name)

        statuses.append(QueueStatus(
            model_type=model.type,
            model_name=model.name,
            failed_reason=model.failed_reason,
            waiting=content.waiting,
            running=content.running,
            oldest_at=content.oldest_at,
            last_queued_at=last(pk, EventType.REQUEST_QUEUED),
            last_dequeued_at=last(pk, EventType.REQUEST_DEQUEUED),
            period=period,
            queued=queued,
            completed=completed,
            failed=failed,
            remaining_seconds=_remaining(content.waiting + content.running, completed + failed, first, now),
        ))

    return sorted(statuses, key=lambda s: (-s.waiting - s.running, -s.queued - s.completed, s.model_type, s.model_name))
