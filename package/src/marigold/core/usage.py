"""Usage records: creation, storage, summaries and export."""

import csv
import io
import json
import logging
import os

from collections.abc import Iterator
from datetime import datetime, timezone

from dynawrap.backends.postgres import PostgresBackend

from marigold.core.responses import Percentiles, UsageRecord, UsageSummary, UsageTotals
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


# ---------------------------------------------------------------------------
# Summaries and export
# ---------------------------------------------------------------------------

# Version of the export document.
SCHEMA = "marigold-usage/1"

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
    table: str, model: str | None = None, application: str | None = None,
    since: datetime | None = None, until: datetime | None = None,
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


_SUMMARY = """
    count(*), min(recorded_at), max(recorded_at),
    sum((stats->>'input_tokens')::bigint), sum((stats->>'output_tokens')::bigint),
    percentile_disc(ARRAY[0.5, 0.9, 0.99]) WITHIN GROUP (ORDER BY (stats->>'duration')::bigint),
    sum((stats->>'inference')::bigint), avg((stats->>'load_time_ms')::float),
    max((stats->>'vram_usage_bytes_peak')::bigint),
    avg((stats->>'power_watts_mean')::float), max((stats->>'power_watts_peak')::float)
"""


def _summary(row: tuple) -> UsageSummary:
    """Return a summary from the columns of _SUMMARY."""
    (requests, first, last, input_tokens, output_tokens, durations, inference, load_time,
     vram, power_mean, power_peak) = row

    if not requests:
        return UsageSummary()

    return UsageSummary(
        requests=requests, first_at=_iso(first), last_at=_iso(last),
        input_tokens=input_tokens or 0, output_tokens=output_tokens or 0,
        duration_ms=Percentiles(p50=durations[0], p90=durations[1], p99=durations[2]),
        inference_ms=inference or 0, load_time_ms_mean=load_time,
        vram_bytes_peak=vram, power_watts_mean=power_mean, power_watts_peak=power_peak,
    )


def usage_totals(conn, table: str, **filters) -> list[UsageTotals]:
    """Return totals for each model and application, most requests first.

    Args:
        filters:    model, application, since, until. None matches all.
    """
    select, values = _select(table, **filters)

    with conn.cursor() as cursor:
        cursor.execute(
            f"""
            SELECT model_type, model_name, application_id, {_SUMMARY}
            FROM ({select}) AS selected
            GROUP BY model_type, model_name, application_id
            ORDER BY count(*) DESC, model_type, model_name, application_id
            """,
            values,
        )
        return [
            UsageTotals(model_type=type, model_name=name, application_id=application, **dict(_summary(rest)))
            for type, name, application, *rest in cursor.fetchall()
        ]


def model_usage_summary(conn, table: str, model_type: str, model_name: str) -> UsageSummary:
    """Summarise all usage records of a model, from every application."""
    select, values = _select(table, model=model_name)

    with conn.cursor() as cursor:
        cursor.execute(
            f"SELECT {_SUMMARY} FROM ({select}) AS selected WHERE model_type = %(type)s",
            {**values, "type": model_type},
        )
        return _summary(cursor.fetchone())


def usage_records(conn, table: str, **filters) -> Iterator[UsageRecord]:
    """Yield the matching records in order of time. Closes the connection.

    Reads BATCH records at a time, in a transaction of its own. user_id and
    hostname are omitted.
    """
    select, values = _select(table, **filters)

    try:
        conn.autocommit = False
        with conn.cursor(name="usage_export") as cursor:
            cursor.itersize = BATCH
            cursor.execute(f"{select} ORDER BY recorded_at, message_id", values)

            for recorded_at, message_id, type, name, application, stats in cursor:
                yield UsageRecord.model_validate({
                    **stats,
                    "recorded_at": _iso(recorded_at), "message_id": message_id,
                    "model_type": type, "model_name": name, "application_id": application,
                })
    finally:
        conn.close()


def as_csv(records: Iterator[UsageRecord]) -> Iterator[str]:
    file = io.StringIO()
    writer = csv.DictWriter(file, list(UsageRecord.model_fields), lineterminator="\n")
    writer.writeheader()

    for number, record in enumerate(records, 1):
        writer.writerow(record.model_dump())
        if number % BATCH == 0:
            yield file.getvalue()
            file.seek(0)
            file.truncate()
    yield file.getvalue()


def as_json(records: Iterator[UsageRecord]) -> Iterator[str]:
    """Yield a UsageDocument. SCHEMA changes with its structure."""
    head = {"schema": SCHEMA, "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    yield json.dumps(head)[:-1] + ', "requests": ['

    for number, record in enumerate(records):
        yield (",\n" if number else "\n") + record.model_dump_json()
    yield "\n]}\n"
