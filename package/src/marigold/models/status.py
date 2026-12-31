"""Worker status reporting, for GET /status."""

import logging
import threading

from contextlib import contextmanager
from datetime import datetime, timezone

from marigold.core.db_models import ModelCatalogueItem, WorkerEnvironment, WorkerStatus
from marigold.core.model_settings import resolved_values
from marigold.core.worker_status import REPORT_INTERVAL

logger = logging.getLogger(__name__)


class StatusReporter:
    """Write a WorkerStatus every REPORT_INTERVAL seconds and on model change.

    Runs in a thread with its own database connection, so reports continue
    during inference. Failures are logged and ignored.
    """

    def __init__(self, backend, table: str, environment: WorkerEnvironment):
        self._backend = backend
        self._table = table
        self._environment = environment
        self._model: dict | None = None
        self._changed = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, name="status", daemon=True).start()

    @contextmanager
    def holding(self, entry: ModelCatalogueItem, load: dict):
        """Report a model as loaded for the duration of the block."""
        self._set({
            "type": entry.type.value,
            "name": entry.name,
            "settings": resolved_values(load["settings"]),
            "dtype": load["dtype"],
            "placement": load["placement"],
        })
        try:
            yield
        finally:
            self._set(None)

    def _set(self, model: dict | None) -> None:
        self._model = model
        self._changed.set()

    def _run(self) -> None:
        while True:
            self._changed.clear()
            try:
                self._backend.save(self._table, WorkerStatus(
                    worker_id=self._environment.worker_id,
                    started_at=self._environment.started_at,
                    seen_at=datetime.now(timezone.utc).isoformat(timespec="microseconds"),
                    model=self._model,
                ))
            except Exception as e:
                logger.warning("failed to report status: %s", e)
            self._changed.wait(REPORT_INTERVAL)
