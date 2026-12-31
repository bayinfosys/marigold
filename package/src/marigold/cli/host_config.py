"""marigold-host.toml schema.

The only source of host settings. The CLI reads HostConfig; compose
files receive the variables of HostConfig.compose_env().
docs/configuration.md is generated from the field descriptions.

Search order:

    --host-config PATH          sets MARIGOLD_HOST_CONFIG
    $MARIGOLD_HOST_CONFIG       must exist
    ./marigold-host.toml
    ~/.marigold/marigold-host.toml

Defaults apply when no file exists. Unknown sections and keys are
errors.

Sections:

    [platform]     compose files, image tag, logging, idle timeout
    [storage]      cache directory and output storage
    [database]     platform Postgres, or an external database URL
    [[registry]]   application registries, in search order
    [network]      published ports and bind address
    [resources]    memory, CPU and process limits per service
    [models]       model loader settings: global, by type, by name
    [environment]  variables for platform compose files

Secrets are read from the shell environment: HF_TOKEN,
MARIGOLD_APP_DATABASE, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY,
AWS_DEFAULT_REGION, AZURE_STORAGE_ACCOUNT,
AZURE_STORAGE_CONNECTION_STRING.

This module has no imports from the rest of the CLI.
"""

import ipaddress
import os
import re
import tomllib

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from marigold.core.model_settings import HostModelSettings

HOST_CONFIG_NAME = "marigold-host.toml"
HOST_CONFIG_ENV = "MARIGOLD_HOST_CONFIG"
APP_DATABASE_ENV = "MARIGOLD_APP_DATABASE"
DEFAULT_HOST_CONFIG_PATH = Path.home() / ".marigold" / HOST_CONFIG_NAME
DEFAULT_CACHE_DIR = Path.home() / ".marigold" / "cache"

REGISTRY_SCHEMES = ("http://", "https://")

# Registry names: lowercase letters, digits, single hyphens.
_NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

# Docker size syntax: number and optional unit, for example "512m".
_SIZE_RE = re.compile(r"^\d+(\.\d+)?[bkmg]?$")


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _check_size(value: str | None, field: str) -> str | None:
    if value is None:
        return None

    value = str(value).strip().lower()
    if not _SIZE_RE.match(value):
        raise ValueError(f"{field} '{value}': a number and a unit, such as '512m' or '4g'")

    return value


class PlatformSection(_Section):
    compose_files: list[str] = Field(
        default=["core", "cpu"],
        description='Platform compose files. Add "gpu" for an NVIDIA worker: ["core", "cpu", "gpu"].',
    )
    tag: str | None = Field(
        default=None,
        description="Tag of the platform images. Default: the version of the CLI.",
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(
        default="INFO",
        description="Log level for the worker and application instances.",
    )
    idle_timeout: int = Field(
        default=120,
        ge=0,
        description="Seconds the worker keeps a model loaded with an empty queue. 0 unloads it immediately.",
    )

    @field_validator("compose_files")
    @classmethod
    def _gpu_overlay(cls, value):
        """Require cpu before gpu. gpu is an overlay on cpu."""
        if "gpu" in value and ("cpu" not in value or value.index("cpu") > value.index("gpu")):
            raise ValueError(
                f'{value}: "gpu" is an overlay on "cpu" and needs "cpu" before it: '
                '["core", "cpu", "gpu"]'
            )
        return value


class StorageSection(_Section):
    location: Path = Field(
        default=DEFAULT_CACHE_DIR,
        description="Cache directory: models, databases, outputs and installed applications.",
    )
    outputs: Literal["fs", "s3", "azure"] = Field(
        default="fs",
        description="Store for images, audio and video: cache directory, S3 or Azure Blob Storage.",
    )
    bucket: str | None = Field(
        default=None,
        description="s3: existing bucket.",
    )
    endpoint: str | None = Field(
        default=None,
        description="s3: endpoint of an S3-compatible service. Default: AWS S3.",
    )
    region: str | None = Field(
        default=None,
        description="s3: region. Default: AWS_DEFAULT_REGION from the shell.",
    )
    container: str | None = Field(
        default=None,
        description="azure: existing blob container.",
    )

    @field_validator("location", mode="before")
    @classmethod
    def _location(cls, value):
        return Path(str(value)).expanduser()

    @model_validator(mode="after")
    def _backend(self):
        if self.outputs == "s3" and not self.bucket:
            raise ValueError('outputs = "s3" needs bucket')

        if self.outputs == "azure" and not self.container:
            raise ValueError('outputs = "azure" needs container')

        if self.outputs != "s3" and (self.bucket or self.endpoint or self.region):
            raise ValueError('bucket, endpoint and region apply only to outputs = "s3"')

        if self.outputs != "azure" and self.container:
            raise ValueError('container applies only to outputs = "azure"')

        return self


class DatabaseSection(_Section):
    url: str | None = Field(
        default=None,
        description="Connection string of an external Postgres. Default: the platform's own Postgres.",
    )
    name: str = Field(default="marigold", description="Platform Postgres: database name.")
    user: str = Field(default="marigold", description="Platform Postgres: user.")
    password: str = Field(default="marigold", description="Platform Postgres: password.")

    @property
    def resolved_url(self) -> str:
        return self.url or f"postgresql://{self.user}:{self.password}@postgres:5432/{self.name}"


class RegistryEntry(_Section):
    """A [[registry]] entry. Entries are searched in file order."""

    url: str = Field(description="Registry address: http:// or https://.")
    name: str | None = Field(
        default=None,
        description="Label for the registry.",
    )

    @field_validator("url")
    @classmethod
    def _url(cls, value):
        if not value.startswith(REGISTRY_SCHEMES):
            raise ValueError(f"registry '{value}' must be http:// or https://")
        return value if value.endswith("/") else value + "/"

    @field_validator("name")
    @classmethod
    def _name(cls, value):
        if value is not None and not _NAME_RE.match(value):
            raise ValueError(f"registry name '{value}': lowercase letters, digits and single hyphens")
        return value


class NetworkSection(_Section):
    bind: str = Field(
        default="127.0.0.1",
        description='Host address for the API and Open WebUI. "0.0.0.0" accepts connections from other hosts.',
    )
    api_port: int = Field(default=8000, ge=1, le=65535, description="Host port for the API.")
    webui_port: int = Field(default=3000, ge=1, le=65535, description="Host port for Open WebUI.")

    @field_validator("bind")
    @classmethod
    def _bind(cls, value):
        try:
            ipaddress.ip_address(value)
        except ValueError:
            raise ValueError(f"bind '{value}': an IP address, such as '127.0.0.1' or '0.0.0.0'") from None
        return value


class ServiceLimits(_Section):
    memory: str | None = Field(default=None, description="Memory limit, such as '4g'. Default: none.")
    cpus: float | None = Field(default=None, gt=0, description="CPU limit, in cores. Default: none.")
    pids: int | None = Field(default=None, gt=0, description="Process and thread limit. Default: none.")

    @field_validator("memory", mode="before")
    @classmethod
    def _memory(cls, value):
        return _check_size(value, "memory")


class WorkerLimits(ServiceLimits):
    shm: str = Field(default="2g", description="Shared memory (/dev/shm).")

    @field_validator("shm", mode="before")
    @classmethod
    def _shm(cls, value):
        return _check_size(value, "shm")


class ResourcesSection(_Section):
    executor: ServiceLimits = Field(
        default_factory=lambda: ServiceLimits(memory="4g", cpus=2.0, pids=512),
        description="Application instances.",
    )
    worker: WorkerLimits = Field(
        default_factory=WorkerLimits,
        description="Inference worker. Set memory below the host's total.",
    )
    api: ServiceLimits = Field(
        default_factory=lambda: ServiceLimits(memory="1g"),
        description="API.",
    )
    postgres: ServiceLimits = Field(
        default_factory=lambda: ServiceLimits(memory="1g"),
        description="Platform Postgres.",
    )
    databases: ServiceLimits = Field(
        default_factory=lambda: ServiceLimits(memory="1g"),
        description="Postgres server for applications.",
    )
    webui: ServiceLimits = Field(
        default_factory=lambda: ServiceLimits(memory="2g"),
        description="Open WebUI.",
    )


RegistryList = list[RegistryEntry]


class HostConfig(_Section):
    platform: PlatformSection = Field(default_factory=PlatformSection)
    storage: StorageSection = Field(default_factory=StorageSection)
    database: DatabaseSection = Field(default_factory=DatabaseSection)
    registry: RegistryList = Field(
        default=[],
        description="Registries, in search order. The first that lists a name supplies it.",
    )
    network: NetworkSection = Field(default_factory=NetworkSection)
    resources: ResourcesSection = Field(default_factory=ResourcesSection)
    models: HostModelSettings = Field(default_factory=HostModelSettings)
    environment: dict[str, str | int | float | bool] = Field(
        default={},
        description="Variables for the platform's compose files. Not passed to application containers. Variables set by another section are not permitted.",
    )

    @field_validator("registry")
    @classmethod
    def _unique_registries(cls, value):
        urls = [entry.url for entry in value]
        names = [entry.name for entry in value if entry.name]
        for kind, items in (("url", urls), ("name", names)):
            repeated = sorted({item for item in items if items.count(item) > 1})
            if repeated:
                raise ValueError(f"registry {kind} listed more than once: {', '.join(repeated)}")
        return value

    def registry_urls(self) -> list[str]:
        """Return registry addresses in search order."""
        return [entry.url for entry in self.registry]

    def api_url(self) -> str:
        """Return the API address. Uses loopback when bound to every interface."""
        address = ipaddress.ip_address(self.network.bind)

        if address.is_unspecified:
            address = ipaddress.ip_address("::1" if address.version == 6 else "127.0.0.1")

        host = f"[{address}]" if address.version == 6 else str(address)
        return f"http://{host}:{self.network.api_port}"

    def compose_env(self, tag: str) -> dict[str, str]:
        """Return the variables for the platform's compose files.

        tag is the resolved image tag. Compose files declare the same defaults,
        so they also run without the CLI.
        """
        env = {
            "TAG": tag,
            "MARIGOLD_LOG_LEVEL": self.platform.log_level,
            "MARIGOLD_IDLE_TIMEOUT": str(self.platform.idle_timeout),
            "MARIGOLD_CACHE_DIR": str(self.storage.location),
            "MARIGOLD_STORAGE": self.storage.outputs,
            "MARIGOLD_STORAGE_BUCKET": self.storage.bucket or "",
            "MARIGOLD_STORAGE_ENDPOINT": self.storage.endpoint or "",
            "MARIGOLD_STORAGE_CONTAINER": self.storage.container or "",
            "MARIGOLD_DATABASE_URL": self.database.resolved_url,
            "POSTGRES_DB": self.database.name,
            "POSTGRES_USER": self.database.user,
            "POSTGRES_PASSWORD": self.database.password,
            "MARIGOLD_BIND": self.network.bind,
            "MARIGOLD_API_PORT": str(self.network.api_port),
            "MARIGOLD_WEBUI_PORT": str(self.network.webui_port),
            "MARIGOLD_WORKER_SHM": self.resources.worker.shm,
            "MARIGOLD_MODEL_SETTINGS": self.models.model_dump_json(exclude_defaults=True),
        }

        if self.storage.region:
            env["AWS_DEFAULT_REGION"] = self.storage.region

        for service in ("executor", "worker", "api", "postgres", "databases", "webui"):
            limits: ServiceLimits = getattr(self.resources, service)
            prefix = f"MARIGOLD_{service.upper()}"
            # No limit: 0 for memory and CPUs, -1 for pids.
            env[f"{prefix}_MEMORY"] = limits.memory or "0"
            env[f"{prefix}_CPUS"] = str(limits.cpus or 0)
            env[f"{prefix}_PIDS"] = str(limits.pids or -1)

        for key, value in self.environment.items():
            env[str(key)] = str(value)

        return env


def host_config_path() -> Path | None:
    """Return the host config file in use, or None. See the module search order."""
    override = os.environ.get(HOST_CONFIG_ENV)

    if override:
        path = Path(override).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"{HOST_CONFIG_ENV} is set to '{path}', which does not exist")
        return path

    for path in (Path.cwd() / HOST_CONFIG_NAME, DEFAULT_HOST_CONFIG_PATH):
        if path.is_file():
            return path

    return None


def reserved_variables() -> frozenset[str]:
    """Return the variable names [environment] must not set.

    Includes variables set from other sections, AWS_DEFAULT_REGION, and
    APP_DATABASE_ENV, which is read from the shell only.
    """
    return frozenset(HostConfig().compose_env("")) | {"AWS_DEFAULT_REGION", APP_DATABASE_ENV}


def check_environment(environment: dict, source) -> None:
    """Raise if [environment] sets a reserved variable. source names the file."""
    reserved = sorted(set(environment) & reserved_variables())

    if reserved:
        raise ValueError(
            f"{source}: [environment] cannot set {', '.join(reserved)}: "
            "the platform sets them from marigold-host.toml or the shell"
        )


def parse_host_config(text: str, source) -> HostConfig:
    """Parse and validate host config content. source names it in errors."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f"cannot parse {source}: {e}") from e

    try:
        host = HostConfig.model_validate(data)
    except ValidationError as e:
        lines = [
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in e.errors()
        ]
        raise ValueError(f"{source}:\n  " + "\n  ".join(lines)) from None

    check_environment(host.environment, source)
    return host


def load_host_config(path: Path | None = None) -> HostConfig:
    """Return the host config, or defaults when no file exists."""
    path = path or host_config_path()

    if path is None:
        return HostConfig()

    return parse_host_config(path.read_text(encoding="utf-8"), path)
