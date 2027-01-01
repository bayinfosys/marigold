"""Worker entry point.

Environment:

    MARIGOLD_DATABASE_URL           psycopg2 DSN
    MARIGOLD_MODEL_CATALOGUE_TABLE  catalogue table (default: model_catalogue)
    MARIGOLD_RESULTS_TABLE          results table (default: results)
    MARIGOLD_WORKERS_TABLE          workers table (default: workers)
    MARIGOLD_EVENTS_TABLE           lifecycle events table (default: events)
    MARIGOLD_VISIBILITY_TIMEOUT     seconds a claimed message stays hidden
                                    (default: 300)
    MARIGOLD_QUEUE_IDLE_TIMEOUT     seconds a model stays loaded with an
                                    empty queue (default: 0)
    MARIGOLD_MODEL_SETTINGS         host [models] as JSON (default: empty)
    LIFECYCLE_TOPIC                 lifecycle topic name (default: lifecycle)
"""

import logging
import os

from marigold.models import load_all as load_all_model_handlers

logger = logging.getLogger(__name__)


def local_handler():
    """Run the model scheduler with Postgres backends.

    Creates the results, workers, events and catalogue tables if absent.
    Waits while the catalogue is empty.

    MARIGOLD_QUEUE_IDLE_TIMEOUT: 0 unloads a model as soon as its queue is
    empty; a positive value keeps it loaded for that many seconds; -1 keeps
    it loaded indefinitely and blocks other models.
    """
    from marigold.backend.messaging.local import LocalNotificationBackend
    from marigold.backend.messaging.postgres import PostgresQueueBackend
    from dynawrap.backends.postgres import PostgresBackend
    from marigold.models.worker import ModelScheduler
    from marigold.core.database import Database
    from marigold.core.model_settings import load_host_settings
    from marigold.core.results_cache import ResultsCache
    from marigold.models.environment import collect_environment
    from marigold.models.status import StatusReporter

    load_all_model_handlers()

    visibility_timeout = int(os.getenv("MARIGOLD_VISIBILITY_TIMEOUT", "300"))
    topic = os.getenv("LIFECYCLE_TOPIC", "lifecycle")
    results_table = os.getenv("MARIGOLD_RESULTS_TABLE", "results")
    models_table = os.getenv("MARIGOLD_MODEL_CATALOGUE_TABLE", "model_catalogue")
    workers_table = os.getenv("MARIGOLD_WORKERS_TABLE", "workers")
    events_table = os.getenv("MARIGOLD_EVENTS_TABLE", "events")

    # One connection for the scheduler, one for the heartbeat. An outage of
    # the database pauses the worker, and the loaded model is kept.
    database = Database(size=2, wait=5)

    queue_backend = PostgresQueueBackend(database)

    db_backend = PostgresBackend(database)

    PostgresBackend.create_table(database, events_table)
    notification_backend = LocalNotificationBackend(db_backend, events_table)

    PostgresBackend.create_table(database, results_table)
    results_cache = ResultsCache(db_backend, results_table)

    # Normally created by the cache container. Required when the worker is
    # started separately.
    PostgresBackend.create_table(database, models_table)

    host_settings = load_host_settings()
    logger.info("host model settings: %s", host_settings.model_dump_json(exclude_defaults=True))

    environment = collect_environment()
    PostgresBackend.create_table(database, workers_table)
    db_backend.save(workers_table, environment)

    logger.info(
        "worker environment: id='%s' host='%s' cuda=%s devices=%s",
        environment.worker_id, environment.hostname,
        environment.cuda_available, environment.device_names,
    )

    reporter = StatusReporter(
        PostgresBackend(Database(size=1)), workers_table, environment
    )
    reporter.start()

    scheduler = ModelScheduler(
        catalogue_backend=db_backend,
        catalogue_table=models_table,
        queue_backend=queue_backend,
        notification_backend=notification_backend,
        visibility_timeout=visibility_timeout,
        topic=topic,
        results_cache=results_cache,
        idle_timeout=int(os.getenv("MARIGOLD_QUEUE_IDLE_TIMEOUT", "0")),
        worker_id=environment.worker_id,
        host_settings=host_settings,
        reporter=reporter,
    )

    scheduler.run()
