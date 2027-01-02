"""PostgreSQL queue backend.

One table per queue. Messages are claimed with SELECT FOR UPDATE SKIP
LOCKED. The caller owns the psycopg2 connection. Each operation commits
immediately.
"""

import hashlib
import json
import logging
import time

import psycopg2
import psycopg2.extensions
import psycopg2.extras

from marigold.core.messaging import QueueBackend, QueueContent

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# ID generation
# ---------------------------------------------------------------------------


def _default_message_id(queue: str, payload: dict) -> str:
    """Return an md5 of queue name, payload and monotonic time."""
    content = (
        queue
        + ":"
        + str(time.monotonic_ns())
        + ":"
        + json.dumps(payload, sort_keys=True)
    )
    return hashlib.md5(content.encode()).hexdigest()


# ---------------------------------------------------------------------------
# Queue
# ---------------------------------------------------------------------------


class PostgresQueueBackend(QueueBackend):
    """Work queue in Postgres tables named queue_{name}.

    A message is available when visible_at is in the past. receive() advances
    visible_at by visibility_seconds. Call delete() after processing;
    otherwise the message is redelivered when the timeout expires.
    extend_visibility() renews the timeout.

    Args:
        conn:         psycopg2 connection, owned by the caller.
        id_generator: Optional callable(queue: str, payload: dict) -> str.
                      Default: _default_message_id.
    """

    def __init__(self, conn, id_generator=None):
        self._conn = conn
        self._id_generator = id_generator or _default_message_id

    def _table(self, queue: str) -> str:
        return f"queue_{queue.replace('-', '_')}"

    def create_queue(self, queue: str) -> None:
        """Create the queue table and indexes. Idempotent."""
        t = self._table(queue)
        with self._conn.cursor() as cur:
            cur.execute(f"""
                CREATE TABLE IF NOT EXISTS {t} (
                    id          BIGSERIAL PRIMARY KEY,
                    message_id  TEXT NOT NULL,
                    payload     JSONB NOT NULL,
                    visible_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
                    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
                );
                CREATE UNIQUE INDEX IF NOT EXISTS idx_{t}_message_id
                    ON {t} (message_id);
                CREATE INDEX IF NOT EXISTS idx_{t}_visible_at
                    ON {t} (visible_at);
            """)
        self._conn.commit()

    def send(self, queue: str, payload: dict, message_id: str = None) -> str:
        """Enqueue a message. Returns the message ID."""
        t = self._table(queue)
        mid = message_id or self._id_generator(queue, payload)
        with self._conn.cursor() as cur:
            cur.execute(
                f"INSERT INTO {t} (message_id, payload) VALUES (%s, %s)",
                (mid, json.dumps(payload)),
            )
        self._conn.commit()
        return mid

    def receive(
        self, queue: str, visibility_seconds: int = 300
    ) -> tuple[dict | None, str | None]:
        """Claim one message.

        Returns (payload, receipt_handle), or (None, None) if the queue is empty.
        receipt_handle is the row ID as a string.
        """
        t = self._table(queue)
        with self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                f"""
                UPDATE {t}
                SET visible_at = now() + interval '{visibility_seconds} seconds'
                WHERE id = (
                    SELECT id FROM {t}
                    WHERE visible_at <= now()
                    ORDER BY id
                    FOR UPDATE SKIP LOCKED
                    LIMIT 1
                )
                RETURNING id, message_id, payload
                """,
            )
            row = cur.fetchone()
        self._conn.commit()

        if row is None:
            return None, None

        payload = (
            row["payload"]
            if isinstance(row["payload"], dict)
            else json.loads(row["payload"])
        )
        return payload, str(row["id"])

    def delete(self, queue: str, receipt_handle: str) -> None:
        t = self._table(queue)
        with self._conn.cursor() as cur:
            cur.execute(f"DELETE FROM {t} WHERE id = %s", (int(receipt_handle),))
        self._conn.commit()

    def extend_visibility(
        self, queue: str, receipt_handle: str, visibility_seconds: int
    ) -> None:
        t = self._table(queue)
        with self._conn.cursor() as cur:
            cur.execute(
                f"""
                UPDATE {t}
                SET visible_at = now() + interval '{visibility_seconds} seconds'
                WHERE id = %s
                """,
                (int(receipt_handle),),
            )
        self._conn.commit()

    def depth(self, queue: str) -> int:
        """Return the number of visible messages."""
        t = self._table(queue)
        with self._conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) FROM {t} WHERE visible_at <= now()")
            return cur.fetchone()[0]

    def content(self, queue: str) -> QueueContent:
        t = self._table(queue)
        with self._conn.cursor() as cur:
            cur.execute(f"""
                SELECT count(*) FILTER (WHERE visible_at <= now()),
                       count(*) FILTER (WHERE visible_at > now()),
                       min(created_at) FILTER (WHERE visible_at <= now())
                FROM {t}
            """)
            waiting, running, oldest = cur.fetchone()
        return QueueContent(waiting, running, oldest.isoformat() if oldest else None)
