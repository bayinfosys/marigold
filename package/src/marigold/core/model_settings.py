"""Model settings and their resolution.

Setting names are lowercase letters, digits and underscores, starting
with a letter. Loader settings are typed fields. Handler settings such as
num_steps are extra keys with string, number or boolean values.

Settings are declared under `settings:` in models.yaml and in the host's
[models], globally, by type or by name. resolve_settings() determines the
effective values.

Imports only pydantic and marigold.core.enums.
"""

import json
import os
import re

from pydantic import BaseModel, ConfigDict, Field, model_validator

from marigold.core.enums import ModelType

# Set by the CLI: [models] as JSON.
HOST_SETTINGS_ENV = "MARIGOLD_MODEL_SETTINGS"

# Lower-case letters, digits and underscores, starting with a letter.
_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")


class ModelSettings(BaseModel):
    """Settings for loading and running a model. All fields are optional."""

    model_config = ConfigDict(extra="allow")

    __pydantic_extra__: dict[str, str | int | float | bool]

    load_in_4bit: bool | None = Field(
        default=None,
        description="Quantise the weights to 4-bit as they load (bitsandbytes). Needs a GPU.",
    )
    use_fast: bool | None = Field(
        default=None,
        description="Load the fast tokenizer.",
    )
    trust_remote_code: bool | None = Field(
        default=None,
        description="Run Python code from the model's repository during the load.",
    )
    low_cpu_mem_usage: bool | None = Field(
        default=None,
        description="Load the weights without a full copy in host memory.",
    )

    def get(self, name: str, default=None):
        """Return a typed or extra setting, or default when unset."""
        if name in type(self).model_fields:
            value = getattr(self, name)
        else:
            value = (self.model_extra or {}).get(name)
        return default if value is None else value

    @model_validator(mode="after")
    def _names(self):
        for name in self.__pydantic_extra__ or {}:
            if not _NAME_RE.match(name):
                raise ValueError(
                    f"setting '{name}': a setting's name is lower-case letters, "
                    "digits and underscores, such as num_steps"
                )
        return self


class HostModelSettings(ModelSettings):
    """The [models] section of marigold-host.toml: global, by type, by name."""

    types: dict[ModelType, ModelSettings] = Field(
        default={},
        description="Settings for every model of one type, as [models.types.<type>].",
    )
    names: dict[str, ModelSettings] = Field(
        default={},
        description='Settings for one model, as [models.names."<name>"], the name as models.yaml writes it.',
    )


# Loader defaults.
LOADER_DEFAULTS = ModelSettings(
    load_in_4bit=False,
    use_fast=False,
    trust_remote_code=False,
    low_cpu_mem_usage=True,
)


def _set_values(settings: ModelSettings) -> dict:
    return settings.model_dump(exclude_none=True, exclude={"types", "names"})


def resolve_settings(
    model_type: str,
    model_name: str,
    application: ModelSettings,
    host: HostModelSettings,
) -> dict[str, dict]:
    """Resolve settings. Return {name: {"value": ..., "source": ...}}.

    Precedence, lowest first: loader defaults, models.yaml, [models], its
    entry for the model type, its entry for the model name.
    """
    levels = (
        ("default", LOADER_DEFAULTS),
        ("application", application),
        ("host", host),
        ("host type", host.types.get(model_type, ModelSettings())),
        ("host name", host.names.get(model_name, ModelSettings())),
    )

    resolved = {}

    for source, settings in levels:
        for name, value in _set_values(settings).items():
            resolved[name] = {"value": value, "source": source}

    return resolved


def resolved_values(resolved: dict[str, dict]) -> ModelSettings:
    """Return {name: value} from resolved settings."""
    return ModelSettings(**{name: setting["value"] for name, setting in resolved.items()})


def describe_settings(resolved: dict[str, dict]) -> str:
    """Return resolved settings and their sources as one line of text."""
    return " ".join(
        "%s=%s (%s)" % (name, json.dumps(setting["value"]), setting["source"])
        for name, setting in sorted(resolved.items())
    )


def load_host_settings() -> HostModelSettings:
    """Return the host's [models] from MARIGOLD_MODEL_SETTINGS. Empty when unset."""
    return HostModelSettings.model_validate_json(os.getenv(HOST_SETTINGS_ENV) or "{}")
