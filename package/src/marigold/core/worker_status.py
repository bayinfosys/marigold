"""Which workers are running, read from what they report."""

from datetime import datetime, timedelta, timezone

from dynawrap.backends.base import DBBackend

from marigold.core.db_models import WorkerEnvironment, WorkerStatus

# Seconds between a worker's reports.
REPORT_INTERVAL = 60

# A worker is running if it reported this recently: two reports may be
# missed, by a busy worker or a slow database.
RUNNING_WITHIN = 3 * REPORT_INTERVAL

# Reports read to find every running worker. A worker writes three in the
# time above, and two more for each model it takes up and puts down.
RECENT_REPORTS = 1000

# What names a worker, one start of it, or the form of its record. The
# rest is what the worker is.
IDENTITY = {"worker_id", "hostname", "started_at", "schema_version"}


def running_workers(
    backend: DBBackend, table: str, now: datetime | None = None
) -> list[tuple[WorkerStatus, WorkerEnvironment | None]]:
    """The newest report of each running worker, with what the worker is."""
    now = now or datetime.now(timezone.utc)
    oldest = (now - timedelta(seconds=RUNNING_WITHIN)).isoformat(timespec="microseconds")
    newest: dict[str, WorkerStatus] = {}

    for status in backend.query(table, WorkerStatus, limit=RECENT_REPORTS, reverse=True):
        if status.seen_at < oldest:
            break
        newest.setdefault(status.worker_id, status)

    return [
        (s, backend.get(table, WorkerEnvironment, worker_id=s.worker_id, started_at=s.started_at))
        for _, s in sorted(newest.items())
    ]


def hardware(environments: list[WorkerEnvironment | None]) -> list[dict]:
    """Each distinct kind of worker once, without what names a worker.

    The same machine gives the same answer after a restart, so it can
    identify the host that a result came from.
    """
    distinct = []

    for environment in environments:
        if environment is None:
            continue
        details = environment.model_dump(mode="json", exclude=IDENTITY)
        if details not in distinct:
            distinct.append(details)

    return sorted(distinct, key=repr)
