"""Inference worker.

resident_model   context manager: load a model, check that it fits in
                 VRAM, yield it, unload it. Load failures raise
                 ModelLoadError; errors during use propagate.
QueueRunner      process one queue with a loaded model, until the queue
                 has been empty for idle_timeout seconds.
ModelScheduler   read the catalogue on each sweep, select the model to
                 load, and record load failures.

Results are written to the results cache. Lifecycle events are published
for each request and model load.
"""

import json
import logging
import os
import socket
import threading
import time
from contextlib import contextmanager, nullcontext
from typing import Any, Iterator

import torch
from marigold.core.messaging import NotificationBackend, QueueBackend
from dynawrap.backends.base import DBBackend
from pydantic import ValidationError

from marigold.core.catalogue import get_all_models
from marigold.core.database import DatabaseUnavailable
from marigold.core.db_models import ModelCatalogueItem
from marigold.core.enums import StatusCode
from marigold.core.model_settings import (
    HostModelSettings,
    describe_settings,
    resolve_settings,
    resolved_values,
)
from marigold.core.registry import _SPECS
from marigold.core.results_cache import ResultsCache
from marigold.core.schedule_models import EventType, LifecycleEvent, MarigoldMessage
from marigold.core.usage import write_usage
from marigold.core.usage_models import UsageItem
from marigold.models.power_sampler import PowerSampler, check_model_vram, get_vram_state
from marigold.models.status import StatusReporter

logger = logging.getLogger(__name__)

_HEARTBEAT_BUFFER = 5  # seconds before timeout to extend visibility
_POLL_INTERVAL = 1.0  # seconds between polls of an empty queue

IDLE_TIMEOUT = int(os.getenv("IDLE_TIMEOUT", "180"))


class ModelLoadError(Exception):
    """A model could not be loaded.

    The scheduler marks the catalogue row as failed. Errors raised during
    inference do not have this effect.
    """


# ---------------------------------------------------------------------------
# Lifecycle events
# ---------------------------------------------------------------------------


class LifecyclePublisher:
    """Publish lifecycle events for one model. Never raises."""

    def __init__(
        self,
        notification_backend: NotificationBackend,
        topic: str,
        model_name: str,
        model_type: str,
        model_hash: str,
        worker_id: str,
        hostname: str,
    ):
        self.notification_backend = notification_backend
        self.topic = topic
        self.model_name = model_name
        self.model_hash = model_hash

        self._base_payload = {
            "model_name": model_name,
            "model_type": model_type,
            "model_hash": model_hash,
            "worker_id": worker_id,
            "hostname": hostname,
        }

    def publish(
        self, event_type: str, message_id: str = None, payload: dict = None
    ) -> None:
        event = LifecycleEvent(
            event_type=event_type,
            model_name=self.model_name,
            model_hash=self.model_hash,
            message_id=message_id,
            payload={**self._base_payload, **(payload or {})},
        )

        try:
            self.notification_backend.publish(self.topic, event.model_dump())
        except Exception as e:
            logger.warning("failed to publish %s: %s", event_type, e)


# ---------------------------------------------------------------------------
# Residency
# ---------------------------------------------------------------------------


@contextmanager
def resident_model(
    entry: ModelCatalogueItem,
    publisher: LifecyclePublisher,
    host_settings: HostModelSettings,
) -> Iterator[Any]:
    """Load a model for the duration of the block.

    Steps: resolve settings from loader defaults, the catalogue entry and
    host_settings; construct the handler; verify that the weights are in
    VRAM. Allocated memory is released on failure and on exit.

    Publishes one event:

    MODEL_LOADED        settings with sources, footprint, dtype, bytes per
                        device, bytes off the GPU
    MODEL_LOAD_FAILED   state reached, error

    Yields (model, MODEL_LOADED payload). Raises ModelLoadError.
    """
    publisher.publish(EventType.MODEL_LOADING)

    if entry.type not in _SPECS:
        publisher.publish(
            EventType.MODEL_LOAD_FAILED, payload={"error": "unknown model_type"}
        )
        raise ModelLoadError(
            "unknown model_type '%s'; registered types: %s"
            % (entry.type, sorted(_SPECS))
        )

    spec = _SPECS[entry.type]
    logger.info(
        "loading '%s' (%s) via %s",
        entry.name, entry.type, spec.handler_class.__name__,
    )

    model = None
    load: dict = {}

    try:
        try:
            settings = resolve_settings(entry.type, entry.name, entry.settings, host_settings)
            load["settings"] = settings
            logger.info("settings for '%s': %s", entry.name, describe_settings(settings))
            model = spec.handler_class(entry.name, resolved_values(settings))
            load["footprint_bytes"] = model.model_size_bytes
            load["dtype"] = str(getattr(model.model, "dtype", ""))

            if torch.cuda.is_available():
                load["placement"] = check_model_vram(entry.name, model)
            else:
                load["placement"] = {"cpu": model.model_size_bytes}

            load["cpu_offload_bytes"] = sum(
                n for device, n in load["placement"].items() if not device.startswith("cuda")
            )

            publisher.publish(EventType.MODEL_LOADED, payload={**load, **get_vram_state()})
        except Exception as e:
            publisher.publish(EventType.MODEL_LOAD_FAILED, payload={**load, "error": str(e)})
            raise ModelLoadError(str(e)) from e

        yield model, load

    finally:
        if model is not None:
            model.unload()


# ---------------------------------------------------------------------------
# Heartbeat
# ---------------------------------------------------------------------------


def _heartbeat(
    queue_backend: QueueBackend,
    queue: str,
    receipt_handle: str,
    visibility_timeout: int,
    stop: threading.Event,
) -> None:
    """Extend the message visibility timeout periodically until stop is set."""
    interval = max(1, visibility_timeout - _HEARTBEAT_BUFFER)

    while not stop.wait(timeout=interval):
        try:
            queue_backend.extend_visibility(queue, receipt_handle, visibility_timeout)
            logger.debug("visibility timeout extended")
        except Exception as e:
            logger.warning("failed to extend visibility timeout: %s", e)


# ---------------------------------------------------------------------------
# Drainage
# ---------------------------------------------------------------------------


class QueueRunner:
    """Process one queue with a loaded model.

    Returns when the queue has been empty for idle_timeout seconds. Does not
    load or unload the model.

    Args:
        model:                Loaded model handler.
        entry:                Catalogue row of the model.
        queue_backend:        QueueBackend implementation.
        publisher:            LifecyclePublisher of the model.
        results_cache:        ResultsCache for results.
        power_sampler:        Shared PowerSampler, owned by the caller.
        visibility_timeout:   Seconds a dequeued message stays hidden.
        worker_id:            Worker identifier.
        hostname:             Host name of the process.
        idle_timeout:         Seconds to wait on an empty queue. -1 waits
                              indefinitely.
        cpu_offload_bytes:    Model bytes off the GPU at load, recorded with
                              usage.
    """

    def __init__(
        self,
        model: Any,
        entry: ModelCatalogueItem,
        queue_backend: QueueBackend,
        publisher: LifecyclePublisher,
        results_cache: ResultsCache,
        power_sampler: PowerSampler,
        visibility_timeout: int,
        worker_id: str,
        hostname: str,
        idle_timeout: int = None,
        cpu_offload_bytes: int = 0,
    ):
        self.model = model
        self.cpu_offload_bytes = cpu_offload_bytes
        self.queue = entry.queue_name
        self.model_name = entry.name
        self.model_type = entry.type
        self.queue_backend = queue_backend
        self.publisher = publisher
        self.results_cache = results_cache
        self.power_sampler = power_sampler
        self.visibility_timeout = visibility_timeout
        self.worker_id = worker_id
        self.hostname = hostname
        self.idle_timeout = idle_timeout if idle_timeout is not None else IDLE_TIMEOUT

        logger.info(
            "runner ready: version='%s' queue='%s' model='%s' idle_timeout=%is",
            os.getenv("BUILD_VERSION", "unknown"),
            self.queue,
            self.model_name,
            self.idle_timeout,
        )

    # -----------------------------------------------------------------------
    # Heartbeat
    # -----------------------------------------------------------------------

    @contextmanager
    def _heartbeat_context(self, receipt_handle: str):
        stop = threading.Event()
        thread = threading.Thread(
            target=_heartbeat,
            args=(
                self.queue_backend,
                self.queue,
                receipt_handle,
                self.visibility_timeout,
                stop,
            ),
            daemon=True,
        )
        thread.start()

        try:
            yield
        finally:
            stop.set()
            thread.join(timeout=2)

    # -----------------------------------------------------------------------
    # Message handling
    # -----------------------------------------------------------------------

    def _get_message(self) -> tuple[MarigoldMessage | None, str | None]:
        """Dequeue and parse one message.

        Deletes malformed messages and returns (None, None).
        """
        payload, receipt_handle = self.queue_backend.receive(
            self.queue, self.visibility_timeout
        )

        if payload is None:
            return None, None

        try:
            msg = MarigoldMessage.model_validate(payload)
        except ValidationError as e:
            logger.error("malformed message, discarding: %s", e)
            self.queue_backend.delete(self.queue, receipt_handle)
            return None, None

        logger.info("[%s/%s] dequeued", msg.user_id, msg.message_id)
        self.publisher.publish(
            EventType.REQUEST_DEQUEUED,
            message_id=msg.message_id,
            payload={"user_id": msg.user_id},
        )

        return msg, receipt_handle

    def _report_error(
        self, msg: MarigoldMessage, error: str,
        code: StatusCode = StatusCode.INFERENCE_FAILED,
    ) -> None:
        """Store an error result and publish the event."""
        self.results_cache.write_error(msg.user_id, msg.message_id, error, code)
        self.publisher.publish(
            EventType.REQUEST_ERROR,
            message_id=msg.message_id,
            payload={"user_id": msg.user_id, "error": error},
        )

    def _process_message(self, msg: MarigoldMessage) -> None:
        """Run inference for one message and store the result.

        Routing, validation and inference errors are reported as REQUEST_ERROR.
        The caller deletes the message. Raises DatabaseUnavailable when the
        result is not stored.
        """
        self.publisher.publish(
            EventType.REQUEST_PROCESSING,
            message_id=msg.message_id,
            payload={"user_id": msg.user_id},
        )

        if msg.model_type != self.model_type:
            logger.critical(
                "[%s/%s] routing error: expected model_type '%s', got '%s'",
                msg.user_id, msg.message_id, self.model_type, msg.model_type,
            )
            self.publisher.publish(
                EventType.REQUEST_ERROR,
                message_id=msg.message_id,
                payload={
                    "user_id": msg.user_id,
                    "error": "model_type_mismatch",
                    "expected": self.model_type,
                    "got": msg.model_type,
                },
            )
            return

        try:
            spec = _SPECS[msg.model_type]
            request = spec.request_model.model_validate(
                {**msg.model_inputs, "model": msg.model_name}
            )

            logger.info(
                "[%s/%s] processing %s",
                msg.user_id, msg.message_id, json.dumps(request.model_dump()),
            )

            with self.power_sampler.sample() as sampler:
                result = self.model.process(msg.user_id, msg.message_id, request)

            usage_update = sampler.as_usage_fields()
            usage_update["cpu_offload_bytes"] = self.cpu_offload_bytes
            usage_update["worker_id"] = self.worker_id
            usage_update["hostname"] = self.hostname
            usage_update["application_id"] = msg.model_inputs.get("application_id") or ""

            result = result.model_copy(
                update={"usage": result.usage.model_copy(update=usage_update)}
            )

            write_usage(
                UsageItem.from_model_stats(
                    stats=result.usage,
                    user_id=msg.user_id,
                    model_type=self.model_type,
                    model_name=self.model_name,
                    message_id=msg.message_id,
                )
            )

            self.results_cache.write_result(
                msg.user_id, msg.message_id, result.model_dump()
            )

            self.publisher.publish(
                EventType.REQUEST_COMPLETE,
                message_id=msg.message_id,
                payload={"user_id": msg.user_id},
            )
            logger.info("[%s/%s] complete", msg.user_id, msg.message_id)

        except DatabaseUnavailable:
            raise

        except ValidationError as e:
            logger.exception(
                "[%s/%s] malformed request: %s", msg.user_id, msg.message_id, e
            )
            self._report_error(msg, str(e))

        except Exception as e:
            logger.exception(
                "[%s/%s] inference failed: %s", msg.user_id, msg.message_id, e
            )
            self._report_error(
                msg, str(e), getattr(e, "status_code", StatusCode.INFERENCE_FAILED)
            )

    # -----------------------------------------------------------------------
    # Run loop
    # -----------------------------------------------------------------------

    def run(self) -> None:
        """Process messages until idle_timeout elapses.

        Publishes WORKER_IDLE once per idle period. Sleeps _POLL_INTERVAL after
        an empty poll, because receive() does not block.
        """
        self.publisher.publish(EventType.WORKER_STARTED)
        last_message_at = time.monotonic()
        idle = False

        while True:
            msg, receipt_handle = self._get_message()

            if msg is None:
                idle_s = time.monotonic() - last_message_at

                if self.idle_timeout >= 0 and (
                    self.idle_timeout == 0 or idle_s >= self.idle_timeout
                ):
                    logger.info("idle for %.0fs, exiting", idle_s)
                    self.publisher.publish(EventType.WORKER_EXITING)
                    break

                if not idle:
                    self.publisher.publish(EventType.WORKER_IDLE)
                    idle = True

                time.sleep(_POLL_INTERVAL)
                continue

            idle = False

            try:
                with self._heartbeat_context(receipt_handle):
                    self._process_message(msg)
            except DatabaseUnavailable as e:
                # Not deleted: delivered again after the visibility timeout.
                logger.warning("[%s/%s] result not stored, to be repeated: %s", msg.user_id, msg.message_id, e)
                last_message_at = time.monotonic()
                continue
            except Exception as e:
                logger.exception("unhandled error processing message: %s", e)

            self.queue_backend.delete(self.queue, receipt_handle)
            last_message_at = time.monotonic()


# ---------------------------------------------------------------------------
# Scheduling
# ---------------------------------------------------------------------------


class ModelScheduler:
    """Select, load and run models.

    Each sweep reads the catalogue, creates missing queues, fails the queued
    requests of failed models, and runs the model with the deepest queue.
    Catalogue changes take effect on the next sweep.

    Args:
        catalogue_backend:    DBBackend holding the model catalogue.
        catalogue_table:      Catalogue table name.
        queue_backend:        Shared QueueBackend.
        notification_backend: Shared NotificationBackend.
        visibility_timeout:   Passed to QueueRunner.
        topic:                Notification topic name.
        results_cache:        ResultsCache for results.
        idle_timeout:         Passed to QueueRunner. Default 0: return as
                              soon as the queue is empty.
        sweep_interval:       Seconds to sleep when every queue is empty.
        worker_id:            Overrides MARIGOLD_WORKER_ID and hostname.
        host_settings:        [models] from the host config.
        reporter:             StatusReporter for the loaded model, or None.
    """

    def __init__(
        self,
        catalogue_backend: DBBackend,
        catalogue_table: str,
        queue_backend: QueueBackend,
        notification_backend: NotificationBackend,
        visibility_timeout: int,
        topic: str,
        results_cache: ResultsCache,
        idle_timeout: int = 0,
        sweep_interval: int = 10,
        worker_id: str = None,
        host_settings: HostModelSettings = None,
        reporter: StatusReporter | None = None,
    ):
        self.catalogue_backend = catalogue_backend
        self.catalogue_table = catalogue_table
        self.queue_backend = queue_backend
        self.notification_backend = notification_backend
        self.visibility_timeout = visibility_timeout
        self.topic = topic
        self.results_cache = results_cache
        self.idle_timeout = idle_timeout
        self.sweep_interval = sweep_interval
        self.host_settings = host_settings or HostModelSettings()
        self.reporter = reporter

        self.hostname = socket.gethostname()
        self.worker_id = (
            worker_id or os.getenv("MARIGOLD_WORKER_ID") or self.hostname
        )

        self._known_queues: set[str] = set()
        self._serving: set[str] = set()
        self._power_sampler = PowerSampler()

        if self.results_cache is None:
            raise NotImplementedError("results_cache is now always required")

        logger.info("[%s] scheduler started on %s", self.worker_id, self.hostname)

    # -----------------------------------------------------------------------
    # Catalogue
    # -----------------------------------------------------------------------

    def _catalogue(self) -> list[ModelCatalogueItem]:
        """Return the catalogue entries, including failed ones."""
        return get_all_models(self.catalogue_backend, self.catalogue_table)

    def _publisher_for(self, entry: ModelCatalogueItem) -> LifecyclePublisher:
        return LifecyclePublisher(
            notification_backend=self.notification_backend,
            topic=self.topic,
            model_name=entry.name,
            model_type=entry.type,
            model_hash=entry.hash,
            worker_id=self.worker_id,
            hostname=self.hostname,
        )

    def _ensure_queues(self, catalogue: list[ModelCatalogueItem]) -> None:
        """Create missing queues.

        Normally created with the catalogue row. Runs once per queue and
        process.
        """
        for entry in catalogue:
            if entry.queue_name in self._known_queues:
                continue

            self.queue_backend.create_queue(entry.queue_name)
            self._known_queues.add(entry.queue_name)

    def _mark_failed(self, entry: ModelCatalogueItem, reason: str) -> None:
        """Store a load failure in the catalogue row.

        The API then rejects submissions with 409.
        """
        self.catalogue_backend.save(
            self.catalogue_table,
            entry.model_copy(update={"failed_reason": reason}),
        )
        logger.warning("marked '%s/%s' failed: %s", entry.type.value, entry.name, reason)

    # -----------------------------------------------------------------------
    # Queues of failed models
    # -----------------------------------------------------------------------

    def _fail_queue(self, entry: ModelCatalogueItem, error: str) -> None:
        """Store an error result for every queued request of a failed model."""
        publisher = self._publisher_for(entry)
        drained = 0

        while True:
            payload, receipt_handle = self.queue_backend.receive(
                entry.queue_name, self.visibility_timeout
            )

            if payload is None:
                break

            try:
                msg = MarigoldMessage.model_validate(payload)
                self.results_cache.write_error(
                    msg.user_id, msg.message_id, error, StatusCode.MODEL_LOAD_FAILED
                )
                publisher.publish(
                    EventType.REQUEST_ERROR,
                    message_id=msg.message_id,
                    payload={"user_id": msg.user_id, "error": error},
                )
            except Exception:
                logger.exception(
                    "failed to write error result while draining '%s'", entry.queue_name
                )
            finally:
                self.queue_backend.delete(entry.queue_name, receipt_handle)

            drained += 1

        if drained:
            logger.warning(
                "drained and failed %d message(s) from '%s' after load failure",
                drained, entry.queue_name,
            )

    # -----------------------------------------------------------------------
    # Selection
    # -----------------------------------------------------------------------

    def _pick_entry(
        self, entries: list[ModelCatalogueItem]
    ) -> ModelCatalogueItem | None:
        """Return the entry with the deepest queue, or None if all are empty."""
        if not entries:
            return None

        depths = [(m, self.queue_backend.depth(m.queue_name)) for m in entries]
        best_entry, best_depth = max(depths, key=lambda t: t[1])

        return best_entry if best_depth > 0 else None

    # -----------------------------------------------------------------------
    # Run loop
    # -----------------------------------------------------------------------

    def run(self) -> None:
        """Run the scheduling loop. Does not return."""
        logger.info("ModelScheduler starting")

        try:
            while True:
                try:
                    self._sweep()
                except DatabaseUnavailable as e:
                    logger.warning("sweep interrupted: %s", e)

        finally:
            self._power_sampler.shutdown()

    def _sweep(self) -> None:
        """Run the model with the deepest queue. Sleeps when every queue is empty."""
        catalogue = self._catalogue()
        self._ensure_queues(catalogue)

        healthy = [m for m in catalogue if m.failed_reason is None]
        failed = [m for m in catalogue if m.failed_reason is not None]

        current = {m.hash for m in healthy}
        if current != self._serving:
            logger.info(
                "serving %d model(s): %s",
                len(healthy), sorted(m.name for m in healthy),
            )
            self._serving = current

        for entry in failed:
            if self.queue_backend.depth(entry.queue_name) > 0:
                self._fail_queue(entry, entry.failed_reason)

        entry = self._pick_entry(healthy)

        if entry is None:
            logger.debug("all queues empty, sleeping")
            time.sleep(self.sweep_interval)
            return

        logger.info(
            "selected model '%s' (%s) from queue '%s'",
            entry.name, entry.type, entry.queue_name,
        )

        publisher = self._publisher_for(entry)

        try:
            with (
                resident_model(entry, publisher, self.host_settings) as (model, load),
                self.reporter.holding(entry, load) if self.reporter else nullcontext(),
            ):
                QueueRunner(
                    model=model,
                    entry=entry,
                    queue_backend=self.queue_backend,
                    publisher=publisher,
                    results_cache=self.results_cache,
                    power_sampler=self._power_sampler,
                    visibility_timeout=self.visibility_timeout,
                    worker_id=self.worker_id,
                    hostname=self.hostname,
                    idle_timeout=self.idle_timeout,
                    cpu_offload_bytes=load["cpu_offload_bytes"],
                ).run()

        except ModelLoadError as e:
            logger.exception("failed to load '%s': %s", entry.name, e)
            self._fail_queue(entry, str(e))
            self._mark_failed(entry, str(e))

        except Exception as e:
            # Do not mark the model as failed: the cause may be
            # external, such as the loss of the queue backend.
            logger.exception("runner for '%s' died: %s", entry.name, e)
