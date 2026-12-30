"""
core/db_models.py -- item definitions for the platform's tables.

PK/SK patterns are the authoritative source for all key construction.
Values are sourced from CONTRACTS.md. No key strings are constructed
anywhere outside this module.

Items are persisted through a dynawrap backend: Postgres on the platform.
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
    """One inference result record in the results cache.

    job_id is an opaque unique identifier for the inference job.
    The caller is responsible for constructing job_id before creating
    this record. ResultsItem has no knowledge of how job_id is derived.
    """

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
    """What a worker node is and what it is running on.

    Written once at worker startup, append-only: a restart writes a new
    record rather than updating, so an inference resolves to the
    environment that actually ran it. started_at is the sort key, so
    records for one worker come back in chronological order.

    started_at is an ISO-8601 UTC string rather than a datetime because
    sort keys compare lexicographically, and a fixed-width ISO string is
    the only format where that ordering is also chronological. Matches
    WorkerEvent.timestamp and InstanceEvent.timestamp.

    No TTL. A usage row from six months ago resolving to a deleted
    environment record loses the provenance this table exists to
    provide.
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
    """A worker saying that it is running, and which model it holds.

    Written on an interval and when the model changes, append-only. All
    workers share one partition, so the newest rows name every worker
    that is running. What a worker is stays in its WorkerEnvironment,
    found by worker_id and started_at, which keeps these rows small.
    """

    pk_pattern: ClassVar[str] = "WORKERSTATUS"
    sk_pattern: ClassVar[str] = "SEEN#{seen_at}#{worker_id}"

    worker_id:  str
    started_at: str = Field(..., description="of this run of the worker, as in its WorkerEnvironment")
    seen_at:    str = Field(..., description="ISO-8601 UTC, sortable")
    model:      Optional[dict] = Field(None, description="the model held, and how it was loaded")


class WorkerEvent(DBItem, BaseModel):
    """One lifecycle event for one model: a request, a load, the worker.

    Keyed by model, sorted by timestamp then event type, so a query on
    one model returns its history in time order, and reversed, newest
    first. timestamp is ISO-8601 UTC for the same reason as
    WorkerEnvironment.started_at.

    No TTL: rows accumulate, so a model's history survives restarts and
    log rotation.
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
    """instance events show cpu/gpu machines starting and stopping"""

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
    """One entry in the model catalogue.

    Sourced from models-*.yaml at init time; hash and queue_name are
    derived, not stored input -- never set them directly, they are
    fixed by model_name and model_type.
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
        """md5(model_name#model_type) -- the compound key, replacing md5(name)."""
        return _md5(f"{self.name}#{self.type.value}".encode()).hexdigest()

    @computed_field
    @property
    def queue_name(self) -> str:
        return f"mdl_{self.hash}_queue"

    @property
    def failed(self) -> bool:
        """A worker has attempted this model and the load failed.

        Runtime state, written by the worker. Absent from models.yaml and
        carried across a reconcile unchanged.
        """
        return self.failed_reason is not None


class ApplicationCatalogueItem(DBItem, BaseModel):
    """One installed application, as its manifest declares it.

    Written by the cache container, from the installed index and each
    application's marigold.toml. It holds what the application is, and
    nothing about whether it runs: the platform keeps no record of
    applications starting and stopping.
    """

    pk_pattern: ClassVar[str] = "APPLICATION"
    sk_pattern: ClassVar[str] = "{name}"

    name: str = Field(..., description="the name its containers run under")
    version: str
    description: Optional[str] = None
    endpoint: Optional[Endpoint] = None
