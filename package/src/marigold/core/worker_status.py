"""Running workers, determined from their reports."""

from datetime import datetime, timedelta, timezone

from dynawrap.backends.base import DBBackend

from marigold.core.db_models import WorkerEnvironment, WorkerStatus
from marigold.core.responses import Hardware

# Seconds between a worker's reports.
REPORT_INTERVAL = 60

# Maximum age of a report from a running worker. Allows two missed reports.
RUNNING_WITHIN = 3 * REPORT_INTERVAL

# Number of recent reports to read. Workers report at intervals and on
# every model change.
RECENT_REPORTS = 1000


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


def hardware_of(environment: WorkerEnvironment) -> Hardware:
    """Return a worker's environment without its identity."""
    return Hardware.model_validate(environment.model_dump(include=set(Hardware.model_fields)))


def distinct_hardware(environments: list[WorkerEnvironment | None]) -> list[Hardware]:
    """Return the distinct worker environments.

    Identical hardware gives an identical result after a restart.
    """
    distinct: list[Hardware] = []

    for environment in environments:
        if environment and (hardware := hardware_of(environment)) not in distinct:
            distinct.append(hardware)

    return sorted(distinct, key=lambda hardware: repr(hardware.model_dump(mode="json")))
