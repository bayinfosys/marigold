"""Usage records: creation, storage, summaries and export."""

import csv
import io
import json
import logging
import math
import os

from collections.abc import Iterator
from datetime import datetime, timezone

from dynawrap.backends.postgres import PostgresBackend

from marigold.core.schemas import ModelUsageStats
from marigold.core.usage_models import UsageItem
from marigold.core.database import get_database_connection

logger = logging.getLogger(__name__)

_dynawrap = None


def _get_backend():
    """Return the database backend. Connects on first use, since this module is imported without a database."""
    global _dynawrap
    if _dynawrap is None:
        conn = get_database_connection()
        _dynawrap = PostgresBackend(conn)
    return _dynawrap


def build_usage(
    user_id: str,
    model_type: str,
    modelname: str,
    duration: float,
    inference: float,
    input_tokens: int = 0,
    output_tokens: int = 0,
    load_time_ms: int = 0,
    model_size_bytes: int = 0,
) -> ModelUsageStats:
    """Return the model-level usage statistics of a request.

    System-level fields are added by PowerSampler.as_usage_fields().
    """
    return ModelUsageStats(
        duration=int(duration * 1000),
        inference=int(inference * 1000),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        load_time_ms=load_time_ms,
        model_size_bytes=model_size_bytes,
    )


def write_usage(item: UsageItem) -> None:
    """Store a usage record."""
    update_metrics(item)


def update_metrics(item: UsageItem):
    table = os.getenv("MARIGOLD_USAGE_TABLE", "usage")
    try:
        _get_backend().save(table, item)
    except Exception as e:
        logger.exception(
            "[%s/%s] failed to write metrics to '%s' [%s]",
            item.user_id, item.operation, table, str(e),
        )


def summarise_usage(stats: list[ModelUsageStats]) -> dict:
    """Return totals, percentiles, means and peaks of usage records.

    Percentiles are nearest-rank, over total request duration. Power is the
    mean of request means, and the highest peak.
    """
    if not stats:
        return {"requests": 0}

    durations = sorted(s.duration for s in stats)

    def percentile(p: int) -> int:
        return durations[max(0, math.ceil(p / 100 * len(durations)) - 1)]

    return {
        "requests": len(stats),
        "input_tokens": sum(s.input_tokens for s in stats),
        "output_tokens": sum(s.output_tokens for s in stats),
        "duration_ms": {"p50": percentile(50), "p90": percentile(90), "p99": percentile(99)},
        "load_time_ms_mean": sum(s.load_time_ms for s in stats) / len(stats),
        "vram_bytes_peak": max(s.vram_usage_bytes_peak for s in stats),
        "power_watts_mean": sum(s.power_watts_mean for s in stats) / len(stats),
        "power_watts_peak": max(s.power_watts_peak for s in stats),
    }


def model_usage_summary(conn, table: str, model_type: str, model_name: str) -> dict:
    """Summarise all usage records of a model.

    Scans the whole usage table: records are keyed by user.
    """
    operation = "%s/%s" % (model_type, model_name)

    with conn.cursor() as cursor:
        cursor.execute(
            f"SELECT data->'model_stats' FROM {table} WHERE data->>'operation' = %s",
            (operation,),
        )
        rows = cursor.fetchall()

    return summarise_usage(
        [ModelUsageStats.model_validate(row[0]) for row in rows if row[0]]
    )


# ---------------------------------------------------------------------------
# All models
# ---------------------------------------------------------------------------

# Version of the export document.
SCHEMA = "marigold-usage/1"

# Exported fields. user_id and hostname are omitted.
STATS_FIELDS = [name for name in ModelUsageStats.model_fields if name not in ("application_id", "hostname")]
EXPORT_FIELDS = ["recorded_at", "message_id", "model_type", "model_name", "application_id", *STATS_FIELDS]

# Records read from the database at a time.
BATCH = 1000

_RECORDS = """
    SELECT data->>'recorded_at' AS recorded_at,
           data->>'message_id' AS message_id,
           split_part(data->>'operation', '/', 1) AS model_type,
           substr(data->>'operation', strpos(data->>'operation', '/') + 1) AS model_name,
           coalesce(data->'model_stats'->>'application_id', '') AS application_id,
           data->'model_stats' AS stats
    FROM {table}
    WHERE jsonb_typeof((data->'model_stats')::jsonb) = 'object'
"""


def _time(value: datetime) -> str:
    """Return a time as stored in recorded_at. Times without a zone are UTC."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _iso(recorded_at: str) -> str:
    return datetime.strptime(recorded_at, "%Y%m%dT%H%M%SZ").strftime("%Y-%m-%dT%H:%M:%SZ")


def _select(
    table: str, model: str | None, application: str | None, since: datetime | None, until: datetime | None,
) -> tuple[str, dict]:
    """Return the statement for the matching records, and its values."""
    conditions = {
        "model_name = %(model)s": model and model.lower(),
        "application_id = %(application)s": application,
        "recorded_at >= %(since)s": since and _time(since),
        "recorded_at < %(until)s": until and _time(until),
    }
    used = [condition for condition, value in conditions.items() if value is not None]
    values = dict(zip(("model", "application", "since", "until"), conditions.values()))
    where = f" WHERE {' AND '.join(used)}" if used else ""

    return f"SELECT * FROM ({_RECORDS.format(table=table)}) AS records{where}", values


def usage_totals(conn, table: str, **filters) -> list[dict]:
    """Return totals for each model and application, most requests first.

    Percentiles are nearest-rank, over total request duration.

    Args:
        filters:    model, application, since, until. None matches all.
    """
    select, values = _select(table, **filters)

    with conn.cursor() as cursor:
        cursor.execute(
            f"""
            SELECT model_type, model_name, application_id, count(*), min(recorded_at), max(recorded_at),
                   sum((stats->>'input_tokens')::bigint), sum((stats->>'output_tokens')::bigint),
                   percentile_disc(ARRAY[0.5, 0.9, 0.99]) WITHIN GROUP (ORDER BY (stats->>'duration')::bigint),
                   sum((stats->>'inference')::bigint),
                   max((stats->>'vram_usage_bytes_peak')::bigint),
                   avg((stats->>'power_watts_mean')::float), max((stats->>'power_watts_peak')::float)
            FROM ({select}) AS selected
            GROUP BY model_type, model_name, application_id
            ORDER BY count(*) DESC, model_type, model_name, application_id
            """,
            values,
        )
        rows = cursor.fetchall()

    return [
        {
            "model_type": type, "model_name": name, "application_id": application,
            "requests": requests, "first_at": _iso(first), "last_at": _iso(last),
            "input_tokens": int(tokens_in or 0), "output_tokens": int(tokens_out or 0),
            "duration_ms": dict(zip(("p50", "p90", "p99"), durations)),
            "inference_ms": int(inference or 0),
            "vram_bytes_peak": vram, "power_watts_mean": power, "power_watts_peak": power_peak,
        }
        for type, name, application, requests, first, last, tokens_in, tokens_out,
            durations, inference, vram, power, power_peak in rows
    ]


def usage_records(conn, table: str, **filters) -> Iterator[dict]:
    """Yield the matching records in order of time. Closes the connection.

    Reads BATCH records at a time, in a transaction of its own.
    """
    select, values = _select(table, **filters)

    try:
        conn.autocommit = False
        with conn.cursor(name="usage_export") as cursor:
            cursor.itersize = BATCH
            cursor.execute(f"{select} ORDER BY recorded_at, message_id", values)

            for recorded_at, message_id, type, name, application, stats in cursor:
                yield {
                    "recorded_at": _iso(recorded_at), "message_id": message_id,
                    "model_type": type, "model_name": name, "application_id": application,
                    **{field: stats.get(field) for field in STATS_FIELDS},
                }
    finally:
        conn.close()


def as_csv(records: Iterator[dict]) -> Iterator[str]:
    file = io.StringIO()
    writer = csv.DictWriter(file, EXPORT_FIELDS, lineterminator="\n")
    writer.writeheader()

    for number, record in enumerate(records, 1):
        writer.writerow(record)
        if number % BATCH == 0:
            yield file.getvalue()
            file.seek(0)
            file.truncate()
    yield file.getvalue()


def as_json(records: Iterator[dict]) -> Iterator[str]:
    """Yield the export document. SCHEMA changes with its structure."""
    head = {"schema": SCHEMA, "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    yield json.dumps(head)[:-1] + ', "requests": ['

    for number, record in enumerate(records):
        yield (",\n" if number else "\n") + json.dumps(record)
    yield "\n]}\n"
