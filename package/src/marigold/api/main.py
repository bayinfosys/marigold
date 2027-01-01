"""Marigold API: FastAPI application.

    uvicorn marigold.api.main:app --port 8000

Environment:

    MARIGOLD_DATABASE_URL           psycopg2 DSN (required)
    MARIGOLD_RESULTS_TABLE          results table (required)
    MARIGOLD_MODEL_CATALOGUE_TABLE  model catalogue table (required)
    MARIGOLD_USAGE_TABLE            usage table (default: usage)
    MARIGOLD_EVENTS_TABLE           lifecycle events table (default: events)
    MARIGOLD_WORKERS_TABLE          workers table (default: workers)
    MARIGOLD_APPLICATIONS_TABLE     application catalogue (default: applications)
    MARIGOLD_APPLICATIONS_ROOT      applications directory
                                    (default: /data/applications)
    MARIGOLD_MODEL_SETTINGS         host [models] as JSON (default: empty)
    LIFECYCLE_TOPIC                 notification topic (default: lifecycle)
"""

import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from marigold.core.database import Database, DatabaseUnavailable
from marigold.core.responses import ApiError

from marigold.api.mcp_server import McpEndpoint, create_mcp
from marigold.api.routes import router
from marigold.api.routes.apps import instances_client

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s:%(name)s:%(message)s",
    force=True,
)

logger = logging.getLogger(__name__)


def _build_backends(app: FastAPI) -> None:
    """Connect to Postgres and store the backends in app.state.

    Creates missing tables, so that the API can start on an empty database.
    The catalogue is written by the cache container.
    """
    from dynawrap.backends.postgres import PostgresBackend
    from marigold.backend.messaging.postgres import PostgresQueueBackend
    from marigold.backend.messaging.local import LocalNotificationBackend
    from marigold.core.model_settings import load_host_settings
    from marigold.core.results_cache import ResultsCache

    results_table = os.environ["MARIGOLD_RESULTS_TABLE"]
    model_catalogue_table = os.environ["MARIGOLD_MODEL_CATALOGUE_TABLE"]
    events_table = os.getenv("MARIGOLD_EVENTS_TABLE", "events")

    database = Database()

    table_backend = PostgresBackend(database)
    PostgresBackend.create_table(database, results_table)
    PostgresBackend.create_table(database, model_catalogue_table)
    usage_table = os.getenv("MARIGOLD_USAGE_TABLE", "usage")
    PostgresBackend.create_table(database, usage_table)
    PostgresBackend.create_table(database, events_table)
    applications_table = os.getenv("MARIGOLD_APPLICATIONS_TABLE", "applications")
    PostgresBackend.create_table(database, applications_table)
    workers_table = os.getenv("MARIGOLD_WORKERS_TABLE", "workers")
    PostgresBackend.create_table(database, workers_table)

    app.state.queue_backend = PostgresQueueBackend(database)
    app.state.notification_backend = LocalNotificationBackend(table_backend, events_table)
    app.state.events_table = events_table
    app.state.applications_table = applications_table
    app.state.host_settings = load_host_settings()
    app.state.database = database
    app.state.workers_table = workers_table
    app.state.started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    app.state.usage_table = usage_table
    app.state.results_cache = ResultsCache(table_backend, results_table)
    app.state.table_backend = table_backend
    app.state.topic = os.getenv("LIFECYCLE_TOPIC", "lifecycle")
    app.state.model_catalogue_table = model_catalogue_table

    logger.info(
        "backends configured: models='%s', results='%s'",
        model_catalogue_table,
        results_table,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not os.getenv("MARIGOLD_DATABASE_URL"):
        logger.critical("MARIGOLD_DATABASE_URL is not set")
        raise ValueError("MARIGOLD_DATABASE_URL expected")

    _build_backends(app)

    async with instances_client() as client:
        app.state.instances_client = client
        app.state.mcp = create_mcp(app.state, app.version)

        async with app.state.mcp.run():
            yield

    app.state.database.close()


app = FastAPI(
    title="Marigold",
    description="Hosted model inference API.",
    version=os.getenv("MARIGOLD_VERSION", "dev"),
    lifespan=lifespan,
)

app.include_router(router)
app.add_route("/mcp", McpEndpoint(), include_in_schema=False)


@app.exception_handler(ApiError)
async def api_error(request, exc: ApiError):
    return JSONResponse(status_code=exc.status_code, content=exc.content)


@app.exception_handler(DatabaseUnavailable)
async def database_unavailable(request, exc):
    logger.error("database unavailable: %s", exc)
    return JSONResponse(status_code=503, content=ApiError(503, "database unavailable").content)


@app.exception_handler(Exception)
async def unhandled_exception(request, exc):
    logger.exception("unhandled exception: %s", exc)
    return JSONResponse(status_code=500, content=ApiError(500, "internal error").content)
