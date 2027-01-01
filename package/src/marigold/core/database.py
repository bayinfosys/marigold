"""Platform database connections. The only module that opens them."""

import logging
import os
import select
import threading
import time

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg2

from psycopg2.pool import ThreadedConnectionPool

logger = logging.getLogger(__name__)

# Connections of a Database, and the limit for opening one, in seconds.
POOL_SIZE = 10
CONNECT_TIMEOUT = 5


class DatabaseUnavailable(Exception):
    """The platform database is unreachable or not configured."""


def _dsn(dsn: str | None) -> str:
    dsn = dsn or os.environ.get("MARIGOLD_DATABASE_URL")

    if not dsn:
        raise DatabaseUnavailable("MARIGOLD_DATABASE_URL is not set")
    return dsn


class Database:
    """Pool of autocommit connections, for use from several threads.

    Accepted by PostgresBackend and PostgresQueueBackend as a connection.
    Each cursor has a connection of its own. Waits when every connection is
    in use. Connections closed by the server are replaced.

    dsn     default: MARIGOLD_DATABASE_URL
    size    number of connections, opened at once
    wait    seconds between attempts to open a connection, without a limit
            of attempts. Default: one attempt
    """

    def __init__(self, dsn: str | None = None, size: int = POOL_SIZE, wait: float | None = None):
        try:
            self._pool = ThreadedConnectionPool(size, size, _dsn(dsn), connect_timeout=CONNECT_TIMEOUT)
        except psycopg2.OperationalError as e:
            raise DatabaseUnavailable(str(e)) from e

        self._size = size
        self._wait = wait
        self._free = threading.BoundedSemaphore(size)

    def _connection(self):
        """Return an open connection from the pool. Waits for the database if wait is set."""
        while True:
            try:
                return self._open_connection()
            except psycopg2.OperationalError as e:
                if self._wait is None:
                    raise DatabaseUnavailable(str(e)) from e
                logger.warning("database unavailable, next attempt in %g s: %s", self._wait, e)
                time.sleep(self._wait)

    def _open_connection(self):
        for _ in range(self._size):
            connection = self._pool.getconn()

            if not _closed_by_server(connection):
                break
            self._pool.putconn(connection, close=True)
        else:
            connection = self._pool.getconn()

        connection.autocommit = True
        return connection

    @contextmanager
    def cursor(self, **options) -> Iterator:
        """Yield a cursor. options are those of psycopg2's connection.cursor().

        Raises DatabaseUnavailable when no connection can be opened, unless
        wait is set, and when the connection is lost during use. A statement is not repeated: it may have been
        executed.
        """
        with self._free:
            connection = self._connection()

            try:
                with connection.cursor(**options) as cursor:
                    yield cursor
            except (psycopg2.OperationalError, psycopg2.InterfaceError) as e:
                if connection.closed:
                    raise DatabaseUnavailable(str(e)) from e
                raise
            finally:
                self._pool.putconn(connection)

    def commit(self) -> None:
        """Do nothing. Each statement is committed when executed."""

    def close(self) -> None:
        self._pool.closeall()


def _closed_by_server(connection) -> bool:
    """Return whether an idle connection has ended. Sends nothing.

    The socket of an idle connection is readable only after a message from
    the server, such as the notice of a shutdown.
    """
    poll = select.poll()
    poll.register(connection, select.POLLIN)
    return bool(poll.poll(0))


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
    dsn = _dsn(dsn)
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
