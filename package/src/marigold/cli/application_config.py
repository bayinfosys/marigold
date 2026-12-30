"""marigold.toml as a validated object.

An application config has five sections:

    [application]  identity and contents: name, description,
                   marigold_version, models_yaml, compose_files, requires, database,
                   and the endpoint its code serves
    [execution]    the application's containers: name, image, command
    [environment]  compose variables, received by a service whose
                   compose file names them
    [aliases]      the models the application takes as parameters, each
                   with its initial value (marigold.cli.aliases)
    [evals]        for `application evaluate`: the operation that is
                   called, and where the output is in its answer

Unknown sections and unknown keys are errors, so a misspelt key fails
when the config is read. Host sections and earlier section names are
rejected before validation by marigold.cli.config, with messages naming the
change.

Names are in PEP 503 normal form: lowercase letters and digits with
single hyphens between them. A declared name must already be in that
form. canonical_name() is for lookups, where a user typing
'platform_model_test' means 'platform-model-test'.
"""

import re

from typing import Annotated

from packaging.requirements import InvalidRequirement, Requirement
from packaging.version import InvalidVersion, Version
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)

from marigold.core.instances import Endpoint

from .databases import SCHEMES
from .host_config import APP_DATABASE_ENV, check_environment

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_SEPARATORS = re.compile(r"[-_.]+")

REGISTRY_SCHEMES = ("http://", "https://")

# An instance answers on the network as app-<name>, and a host name's
# parts are at most 63 characters.
MAX_NAME_LENGTH = 59


def canonical_name(name: str) -> str:
    """PEP 503 normal form: lowercase; runs of '-', '_', '.' become one '-'."""
    return _SEPARATORS.sub("-", str(name)).lower().strip("-")


def check_name(name: str) -> str:
    """A declared name, unchanged, or an error giving its normal form."""
    name = str(name)

    if len(name) > MAX_NAME_LENGTH:
        raise ValueError(
            f"name '{name}' has {len(name)} characters; the most is {MAX_NAME_LENGTH}"
        )

    if NAME_RE.match(name):
        return name

    normal = canonical_name(name)
    hint = f"; write it as '{normal}'" if NAME_RE.match(normal) else ""

    raise ValueError(
        f"invalid name '{name}': lowercase letters and digits separated "
        f"by single hyphens{hint}"
    )


def parse_requirement(text: str) -> tuple[str | None, Requirement]:
    """Split a requires entry into (registry base URL or None, requirement).

    'platform-model-test>=0.1' resolves through the configured
    registries. 'https://host/path/summariser==0.2.0' names the registry
    at 'https://host/path/'. Names contain no '/', so splitting at the
    last '/' is unambiguous.
    """
    text = str(text).strip()
    base = None

    if "://" in text:
        base, _, text = text.rpartition("/")
        base += "/"
        if not base.startswith(REGISTRY_SCHEMES):
            raise ValueError(f"registry URL '{base}' must be http:// or https://")

    try:
        requirement = Requirement(text)
    except InvalidRequirement as e:
        raise ValueError(f"invalid requirement '{text}': {e}") from None

    if requirement.url or requirement.extras or requirement.marker:
        raise ValueError(
            f"invalid requirement '{text}': a name and version specifiers "
            "only, with no extras, markers or direct URLs"
        )

    check_name(requirement.name)
    return base, requirement


# Also the name of a request field, so it is written as one.
Alias = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EndpointSection(Endpoint):
    """[application.endpoint]: an Endpoint in which unknown keys are errors."""

    model_config = ConfigDict(extra="forbid")


class ApplicationSection(_Section):
    name: str | None = None
    description: str | None = None
    marigold_version: str | None = None
    models_yaml: list[str] = ["models.yaml"]
    compose_files: list[str] = []
    requires: list[str] = []
    urls: dict[str, str] = {}
    endpoint: EndpointSection | None = None
    database: bool = False

    @field_validator("name", mode="before")
    @classmethod
    def _name(cls, value):
        return None if value is None else check_name(value)

    @field_validator("marigold_version")
    @classmethod
    def _marigold_version(cls, value):
        try:
            Version(value or "0")
        except InvalidVersion:
            raise ValueError(f"'{value}' is not a version, such as 0.9.0") from None
        return value

    @field_validator("database", mode="before")
    @classmethod
    def _database(cls, value):
        """A connection string holds a password and names one host's
        server, and marigold.toml is published with the application."""
        if isinstance(value, str) and value.startswith(SCHEMES):
            raise ValueError(
                "write database = true here, and give the connection string "
                f"to `application start` in the shell, as {APP_DATABASE_ENV}"
            )
        return value

    @model_validator(mode="after")
    def _database_name(self):
        """The database is named after the application, so its data is
        found again wherever the application's folder is."""
        if self.database and not self.name:
            raise ValueError("database = true needs name")
        return self

    @field_validator("requires")
    @classmethod
    def _requires(cls, value):
        for entry in value:
            parse_requirement(entry)
        return [entry.strip() for entry in value]

    @field_validator("urls")
    @classmethod
    def _urls(cls, value):
        for key, url in value.items():
            if not url.startswith(REGISTRY_SCHEMES):
                raise ValueError(f"urls.{key}: '{url}' must be http:// or https://")
        return value


def version_note(written_for: str | None, installed: str) -> str | None:
    """What to tell someone installing an application written for another
    minor version of marigold, or None when there is nothing to say."""
    if written_for is None or Version(written_for).release[:2] == Version(installed).release[:2]:
        return None

    return f"written for marigold {written_for}; this is {installed}"


class ExecutionSection(_Section):
    name: str | None = None
    image: str | None = None
    command: list[str] | str | None = None

    @field_validator("name", mode="before")
    @classmethod
    def _name(cls, value):
        return None if value is None else check_name(value)


class EvalsSection(_Section):
    """What an evaluation calls, and the values it tries.

    aliases    {alias: values to try}. One left out is tried with every
               model of its type
    operation  the operation of the application's API that takes a row
    output     where the output is in the answer, such as "items.id"
    """

    aliases: dict[Alias, list[str]] = {}
    operation: str | None = None
    output: str | None = None


class ApplicationConfig(_Section):
    application: ApplicationSection = Field(default_factory=ApplicationSection)
    execution: ExecutionSection = Field(default_factory=ExecutionSection)
    environment: dict[str, str | int | float | bool] = {}
    aliases: dict[Alias, str] = {}
    evals: EvalsSection = Field(default_factory=EvalsSection)

    @model_validator(mode="after")
    def _evals_aliases(self):
        if unknown := sorted(self.evals.aliases.keys() - self.aliases.keys()):
            raise ValueError(f"evals.aliases: not under [aliases]: {', '.join(unknown)}")
        return self


def validate_application_config(data: dict, source) -> ApplicationConfig:
    """Validate a parsed marigold.toml; errors name the file and the key."""
    try:
        config = ApplicationConfig.model_validate(data)
    except ValidationError as e:
        lines = [
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in e.errors()
        ]
        raise ValueError(f"{source}:\n  " + "\n  ".join(lines)) from None

    check_environment(config.environment, source)
    return config
