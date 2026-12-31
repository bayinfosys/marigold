"""Running workers, determined from their reports."""

from datetime import datetime, timedelta, timezone

from dynawrap.backends.base import DBBackend

from marigold.core.db_models import WorkerEnvironment, WorkerStatus

# Seconds between a worker's reports.
REPORT_INTERVAL = 60

# Maximum age of a report from a running worker. Allows two missed reports.
RUNNING_WITHIN = 3 * REPORT_INTERVAL

# Number of recent reports to read. Workers report at intervals and on
# every model change.
RECENT_REPORTS = 1000

# Fields that identify a worker, a start or a record version.
IDENTITY = {"worker_id", "hostname", "started_at", "schema_version"}


def running_workers(
    backend: DBBackend, table: str, now: datetime | None = None
) -> list[tuple[WorkerStatus, WorkerEnvironment | None]]:
    """Return (latest report, environment) for each running worker."""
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
    """Return the distinct worker environments, without worker identity.

    Identical hardware gives an identical result after a restart.
    """
    distinct = []

    for environment in environments:
        if environment is None:
            continue
        details = environment.model_dump(mode="json", exclude=IDENTITY)
        if details not in distinct:
            distinct.append(details)

    return sorted(distinct, key=repr)
