"""Item definitions of the platform's tables.

Partition and sort keys are defined here only. Items are stored through a
dynawrap backend.
"""
import time
from hashlib import md5 as _md5
from typing import ClassVar, Optional

from dynawrap import DBItem
from pydantic import BaseModel, Field, computed_field

from .instances import Endpoint
from .schedule_models import LifecycleEvent
from .enums import ModelType, ModelProvider, StatusCode
from .model_settings import ModelSettings


_DEFAULT_TTL_OFFSET = 86400 * 30  # 30 days


class ResultsItem(DBItem, BaseModel):
    """An inference result. job_id is an opaque identifier supplied by the caller."""

    pk_pattern: ClassVar[str] = "USER#{user_id}"
    sk_pattern: ClassVar[str] = "{job_id}"

    default_ttl_offset: ClassVar[int] = _DEFAULT_TTL_OFFSET

    user_id: str
    job_id: str
    status: str
    code: StatusCode = StatusCode.OK
    response: Optional[str] = None
    ttl: Optional[int] = None

    @classmethod
    def make_ttl(cls, offset_seconds: int = None) -> int:
        offset = (
            offset_seconds if offset_seconds is not None else cls.default_ttl_offset
        )
        return int(time.time()) + offset


class WorkerEnvironment(DBItem, BaseModel):
    """Hardware and software of a worker.

    Written at worker startup. Append-only, without expiry, so that usage
    records can be resolved to the environment that produced them.
    started_at is an ISO-8601 UTC string, which sorts chronologically.
    """

    pk_pattern: ClassVar[str] = "WORKERENV#{worker_id}"
    sk_pattern: ClassVar[str] = "ENVIRONMENT#{started_at}"

    worker_id:  str = Field(..., description="stable node name: MARIGOLD_WORKER_ID, or hostname")
    hostname:   str = Field(..., description="what the process reports; a container id unless compose sets it")
    started_at: str = Field(..., description="ISO-8601 UTC, sortable")

    marigold_version:     str = ""
    torch_version:        str = ""
    diffusers_version:    str = ""
    transformers_version: str = ""

    cuda_available:      bool = False
    cuda_version:        str = ""
    driver_version:      str = ""
    device_count:        int = 0
    device_names:        list[str] = Field(default_factory=list)
    device_memory_bytes: list[int] = Field(default_factory=list)

    cpu:          str = ""
    cpu_count:    int = 0
    memory_bytes: int = 0


class WorkerStatus(DBItem, BaseModel):
    """Periodic worker report: liveness and loaded model.

    Written at intervals and on model change. Append-only. All workers share
    one partition. Resolved to a WorkerEnvironment by worker_id and
    started_at.
    """

    pk_pattern: ClassVar[str] = "WORKERSTATUS"
    sk_pattern: ClassVar[str] = "SEEN#{seen_at}#{worker_id}"

    worker_id:  str
    started_at: str = Field(..., description="of this run of the worker, as in its WorkerEnvironment")
    seen_at:    str = Field(..., description="ISO-8601 UTC, sortable")
    model:      Optional[dict] = Field(None, description="the model held, and how it was loaded")


class WorkerEvent(DBItem, BaseModel):
    """A lifecycle event of a model.

    Partitioned by model and sorted by timestamp. No expiry.
    """

    pk_pattern: ClassVar[str] = "WORKER#{model_hash}"
    sk_pattern: ClassVar[str] = "EVENT#{timestamp}#{event_type}"

    model_hash: str
    model_name: str
    model_type: str
    event_type: str
    timestamp: str
    message_id: Optional[str] = None
    payload: dict = {}

    @classmethod
    def from_lifecycle_event(cls, evt: LifecycleEvent) -> "WorkerEvent":
        return cls(
            model_hash=evt.model_hash,
            model_name=evt.model_name,
            model_type=str(evt.payload.get("model_type", "")),
            event_type=evt.event_type,
            timestamp=evt.timestamp,
            message_id=evt.message_id,
            payload=evt.payload,
        )


class InstanceEvent(DBItem, BaseModel):
    """Start or stop of a CPU or GPU machine."""

    pk_pattern: ClassVar[str] = "INSTANCE#{instance_id}"
    sk_pattern: ClassVar[str] = "EVENT#{event_type}#{timestamp}"

    instance_id: str
    instance_type: str
    event_type: str
    timestamp: str
    spot: bool = False
    payload: dict = {}
    ttl: Optional[int] = None

    @classmethod
    def from_lifecycle_event(cls, evt: LifecycleEvent) -> "InstanceEvent":
        return cls(
            instance_id=evt.payload.get("instance_id", ""),
            instance_type=evt.payload.get("instance_type", ""),
            event_type=evt.event_type,
            timestamp=evt.timestamp,
            spot=evt.payload.get("spot", False),
            payload=evt.payload,
            ttl=ResultsItem.make_ttl(),
        )


class ModelCatalogueItem(DBItem, BaseModel):
    """A model catalogue entry.

    Created from models.yaml. hash and queue_name are derived from name and
    type.
    """

    pk_pattern: ClassVar[str] = "MODEL#{type}"
    sk_pattern: ClassVar[str] = "MODELNAME#{name}"

    name: str
    type: ModelType
    provider: ModelProvider
    input: str
    output: str
    timeout: int = 180
    memory_size: int = 2048
    settings: ModelSettings = Field(default_factory=ModelSettings)
    description: str = ""
    source_file: str = ""
    failed_reason: Optional[str] = None
    updated_at: Optional[str] = None  # set by the init step, not by the loader

    @computed_field
    @property
    def hash(self) -> str:
        """md5 of model_name#model_type."""
        return _md5(f"{self.name}#{self.type.value}".encode()).hexdigest()

    @computed_field
    @property
    def queue_name(self) -> str:
        return f"mdl_{self.hash}_queue"

    @property
    def failed(self) -> bool:
        """True if a worker failed to load this model. Set by the worker."""
        return self.failed_reason is not None


class ApplicationCatalogueItem(DBItem, BaseModel):
    """An installed application, from its marigold.toml.

    Written by the cache container. Contains no runtime state.
    """

    pk_pattern: ClassVar[str] = "APPLICATION"
    sk_pattern: ClassVar[str] = "{name}"

    name: str = Field(..., description="the name its containers run under")
    version: str
    description: Optional[str] = None
    endpoint: Optional[Endpoint] = None
