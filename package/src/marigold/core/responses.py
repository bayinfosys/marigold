"""API response types, except job results (schemas.py) and evals (evals/results.py).

Read by the CLI. Contains no database or web framework imports.
"""

from typing import Any, Literal

from pydantic import BaseModel, Field

from marigold.core.enums import ModelProvider, ModelType, StatusCode


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class ErrorResponse(BaseModel):
    status: Literal["error"] = "error"
    message: str
    code: StatusCode | None = None


class ApiError(Exception):
    """A request that ends with an HTTP error and an ErrorResponse."""

    def __init__(self, status_code: int, message: str, code: StatusCode | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.response = ErrorResponse(message=message, code=code)

    @property
    def content(self) -> dict[str, Any]:
        """Return the response as JSON data. code is omitted when unset."""
        return self.response.model_dump(mode="json", exclude_none=True)


# ---------------------------------------------------------------------------
# Usage
# ---------------------------------------------------------------------------


class Percentiles(BaseModel):
    p50: int
    p90: int
    p99: int


class UsageSummary(BaseModel):
    """Totals over usage records. Fields other than counts are null without requests."""

    requests: int = 0
    first_at: str | None = Field(None, description="time of the first request, UTC")
    last_at: str | None = Field(None, description="time of the last request, UTC")
    input_tokens: int = 0
    output_tokens: int = 0
    duration_ms: Percentiles | None = Field(None, description="total time per request, nearest-rank percentiles")
    inference_ms: int = Field(0, description="sum of inference time")
    load_time_ms_mean: float | None = None
    vram_bytes_peak: int | None = None
    power_watts_mean: float | None = Field(None, description="mean of the requests' mean GPU power")
    power_watts_peak: float | None = None


class UsageTotals(UsageSummary):
    """Usage of one model by one application."""

    model_type: str
    model_name: str
    application_id: str = Field(description="empty when the request named no application")


class UsageRecord(BaseModel):
    """One request. Field units are those of ModelUsageStats."""

    recorded_at: str = Field(description="time the request ended, UTC")
    message_id: str
    model_type: str
    model_name: str
    application_id: str

    duration: int
    inference: int
    input_tokens: int = 0
    output_tokens: int = 0
    memory_usage: int = 0
    load_time_ms: int = 0
    model_size_bytes: int = 0
    vram_usage_bytes: int = 0
    vram_usage_bytes_peak: int = 0
    power_watts_peak: float = 0.0
    power_watts_mean: float = 0.0
    cpu_offload_bytes: int = 0
    worker_id: str = ""


class UsageDocument(BaseModel):
    """The JSON export. Written as a stream by core/usage.py."""

    schema_: Literal["marigold-usage/1"] = Field(alias="schema")
    exported_at: str
    requests: list[UsageRecord]


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------


class Hardware(BaseModel):
    """Hardware and library versions of a worker."""

    marigold_version: str = ""
    torch_version: str = ""
    diffusers_version: str = ""
    transformers_version: str = ""

    cuda_available: bool = False
    cuda_version: str = ""
    driver_version: str = ""
    device_count: int = 0
    device_names: list[str] = []
    device_memory_bytes: list[int] = []

    cpu: str = ""
    cpu_count: int = 0
    memory_bytes: int = 0


class ServiceStatus(BaseModel):
    status: Literal["ok", "error"]
    version: str
    started_at: str
    database: bool = Field(description="the platform database responds")


class PlatformStatus(BaseModel):
    """Values that affect results. Unchanged by a restart."""

    version: str
    models: dict[str, Any] = Field(description="the host's [models] settings")
    workers: list[Hardware] = Field(description="distinct environments of the running workers")


class LoadedModel(BaseModel):
    type: ModelType
    name: str
    settings: dict[str, Any]
    dtype: str | None = None
    placement: dict[str, int] | None = Field(None, description="bytes on each device")


class WorkerReport(BaseModel):
    worker_id: str
    started_at: str
    seen_at: str
    model: LoadedModel | None
    environment: Hardware | None


class QueueStatus(BaseModel):
    """Requests of one model. Times are ISO 8601."""

    model_type: str
    model_name: str
    failed_reason: str | None = Field(description="error of the last load. The model accepts no requests")

    waiting: int
    running: int = Field(description="claimed by a worker and not ended")
    oldest_at: str | None = Field(description="time at which the oldest waiting request was queued")
    last_queued_at: str | None
    last_dequeued_at: str | None

    period: int = Field(description="seconds over which requests are counted")
    queued: int = Field(description="requests queued in the period")
    completed: int = Field(description="requests completed in the period")
    failed: int = Field(description="requests ended with an error in the period")
    remaining_seconds: float | None = Field(
        description="time to end the waiting and running requests at the rate of the period. Null without a rate"
    )


# ---------------------------------------------------------------------------
# Catalogue
# ---------------------------------------------------------------------------


class ResolvedSetting(BaseModel):
    value: str | int | float | bool
    source: str = Field(description="default, application, host, host type or host name")


class ModelEvent(BaseModel):
    timestamp: str
    event_type: str
    message_id: str | None = None
    payload: dict[str, Any] = Field({}, description="fields depend on event_type")


class ModelSummary(BaseModel):
    """A catalogue entry."""

    name: str
    type: ModelType
    provider: ModelProvider
    input: str
    output: str
    timeout: int
    memory_size: int
    settings: dict[str, Any] = Field(description="settings declared in models.yaml")
    description: str
    source_file: str
    failed_reason: str | None
    updated_at: str | None
    hash: str
    queue_name: str


class ModelDetail(BaseModel):
    """A catalogue entry with its request schema, resolved settings, history and usage."""

    name: str
    type: ModelType
    provider: ModelProvider
    input: str
    output: str
    timeout: int
    memory_size: int
    settings: dict[str, ResolvedSetting]
    description: str
    source_file: str
    failed_reason: str | None
    updated_at: str | None
    hash: str
    queue_name: str
    request: dict[str, Any] | None = Field(description="JSON Schema of the request body, or null")
    last_load: ModelEvent | None
    events: list[ModelEvent]
    usage: UsageSummary


# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------

ApplicationState = Literal["running", "stopped", "unavailable"]


class ApplicationSummary(BaseModel):
    name: str
    version: str
    description: str | None
    status: ApplicationState
    api: str | None = Field(description="address of the application's API, or null")
    tools: list[str] | None = Field(description="operations offered as tools; null: all")
