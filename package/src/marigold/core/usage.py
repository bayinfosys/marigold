"""Usage records: creation, storage and per-model summaries."""

import logging
import math
import os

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
