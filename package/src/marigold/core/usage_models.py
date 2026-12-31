"""Usage record schema. ModelUsageStats is defined in marigold.core.schemas."""

from datetime import datetime, timezone
from typing import ClassVar, Optional

from dynawrap import DBItem
from pydantic import BaseModel

from marigold.core.schemas import ModelUsageStats


class UsageItem(DBItem, BaseModel):
    """A usage record. Written once, never updated.

    model_stats is set for inference requests. The sort key ends with the
    message ID, because recorded_at has one-second resolution.
    """

    pk_pattern: ClassVar[str] = "METRIC#RAW#USER#{user_id}"
    sk_pattern: ClassVar[str] = "DATE#{recorded_at}#OP#{operation}#MSG#{message_id}"

    user_id:      str
    recorded_at:  str              # UTC, YYYYmmddTHHMMSSZ
    operation:    str              # event type, e.g. "instruct/qwen2-0.5b"
    message_id:   str = ""         # the request this records; empty for non-request events
    model_stats:  Optional[ModelUsageStats] = None

    @classmethod
    def make_recorded_at(cls) -> str:
        return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    @classmethod
    def from_model_stats(
        cls,
        stats: ModelUsageStats,
        user_id: str,
        model_type: str,
        model_name: str,
        message_id: str,
    ) -> "UsageItem":
        return cls(
            user_id=user_id,
            recorded_at=cls.make_recorded_at(),
            operation="%s/%s" % (model_type, model_name),
            message_id=message_id,
            model_stats=stats,
        )
