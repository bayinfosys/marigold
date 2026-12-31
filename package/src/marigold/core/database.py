"""Platform database connections. The only module that opens them."""

import logging
import os
import time

import psycopg2

logger = logging.getLogger(__name__)


class DatabaseUnavailable(Exception):
    """The platform database is unreachable or not configured."""


def get_database_connection(
    dsn: str | None = None,
    retries: int = 0,
    interval: float = 5.0,
):
    """Open an autocommit connection to the platform database.

    dsn        default: MARIGOLD_DATABASE_URL
    retries    retries after a failed attempt, for a database that is starting
    interval   seconds between attempts
    """
    dsn = dsn or os.environ.get("MARIGOLD_DATABASE_URL")

    if not dsn:
        raise DatabaseUnavailable("MARIGOLD_DATABASE_URL is not set")

    attempt = 0

    while True:
        try:
            conn = psycopg2.connect(dsn)
            conn.autocommit = True
            return conn

        except psycopg2.OperationalError as e:
            if attempt >= retries:
                raise DatabaseUnavailable(str(e)) from e

            attempt += 1
            logger.info(
                "database unavailable, retry %d/%d in %.0fs", attempt, retries, interval
            )
            time.sleep(interval)
