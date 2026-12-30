"""Marigold API -- FastAPI application entry point.

The lifespan hook constructs Postgres backends from MARIGOLD_DATABASE_URL
and wires them into app.state. Route handlers call receiver_logic
functions via app.state for the submission and polling paths.

    uvicorn marigold.api.main:app --port 8000

Environment variables
---------------------
    MARIGOLD_DATABASE_URL           psycopg2 DSN (required)
    MARIGOLD_RESULTS_TABLE          results table name
    MARIGOLD_MODEL_CATALOGUE_TABLE  catalogue table name
    MARIGOLD_USAGE_TABLE            usage table name (default: usage)
    MARIGOLD_EVENTS_TABLE           lifecycle events table (default: events)
    MARIGOLD_WORKERS_TABLE          workers table (default: workers)
    MARIGOLD_MODEL_SETTINGS         the host's [models] as JSON (default: empty)
    MARIGOLD_APPLICATIONS_TABLE     application catalogue (default: applications)
    LIFECYCLE_TOPIC                 notification topic name (default: lifecycle)
"""

import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from marigold.core.database import get_database_connection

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
    """Connect to Postgres and wire backends into app.state.

    The API reads the catalogue; it never loads models.yaml. Catalogue
    rows and their queues are written by the cache container, for the
    models present in the cache.

    The tables are created here as well as in the cache container, so an
    API started by hand against a fresh database serves 503s rather than
    failing. ARCHITECTURE.md records this as a known gap.
    """
    from dynawrap.backends.postgres import PostgresBackend
    from marigold.backend.messaging.postgres import PostgresQueueBackend
    from marigold.backend.messaging.local import LocalNotificationBackend
    from marigold.core.model_settings import load_host_settings
    from marigold.core.results_cache import ResultsCache

    results_table = os.environ["MARIGOLD_RESULTS_TABLE"]
    model_catalogue_table = os.environ["MARIGOLD_MODEL_CATALOGUE_TABLE"]
    events_table = os.getenv("MARIGOLD_EVENTS_TABLE", "events")

    conn = get_database_connection()

    table_backend = PostgresBackend(conn)
    PostgresBackend.create_table(conn, results_table)
    PostgresBackend.create_table(conn, model_catalogue_table)
    usage_table = os.getenv("MARIGOLD_USAGE_TABLE", "usage")
    PostgresBackend.create_table(conn, usage_table)
    PostgresBackend.create_table(conn, events_table)
    applications_table = os.getenv("MARIGOLD_APPLICATIONS_TABLE", "applications")
    PostgresBackend.create_table(conn, applications_table)
    workers_table = os.getenv("MARIGOLD_WORKERS_TABLE", "workers")
    PostgresBackend.create_table(conn, workers_table)

    app.state.queue_backend = PostgresQueueBackend(conn)
    app.state.notification_backend = LocalNotificationBackend(table_backend, events_table)
    app.state.events_table = events_table
    app.state.applications_table = applications_table
    app.state.host_settings = load_host_settings()
    app.state.connection = conn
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


app = FastAPI(
    title="Marigold",
    description="Hosted model inference API.",
    version=os.getenv("MARIGOLD_VERSION", "dev"),
    lifespan=lifespan,
)

app.include_router(router)
app.add_route("/mcp", McpEndpoint(), include_in_schema=False)


@app.exception_handler(Exception)
async def unhandled_exception(request, exc):
    logger.exception("unhandled exception: %s", exc)
    return JSONResponse(status_code=500, content={"status": "error", "message": "internal error"})
