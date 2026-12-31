"""Aliases: application parameters that select a model.

Declared in marigold.toml with an initial value:

    [aliases]
    embedding = "sentence-transformers/all-minilm-l6-v2"
    reranker = "text-similarity"

Values are ModelReferences. The same syntax applies in [evals.aliases]
and on the command line. An alias has no type of its own.
"""

from typing import Annotated, Any, NamedTuple

from pydantic import BaseModel, ConfigDict, StringConstraints, TypeAdapter, model_serializer, model_validator

from marigold.core.enums import ModelType

# Also the name of a request field, so it is written as one.
Alias = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]

Name = Annotated[str, StringConstraints(min_length=1, strip_whitespace=True, to_lower=True)]


class ModelKey(NamedTuple):
    """A model as the catalogue identifies it."""

    type: str
    name: str


class ModelReference(BaseModel):
    """Selects models by type, name, or both.

    Written as a string: a model type, a model name, or type/name.
    """

    model_config = ConfigDict(frozen=True)

    type: ModelType | None = None
    name: Name | None = None

    @model_validator(mode="before")
    @classmethod
    def _from_string(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value

        first, _, rest = value.strip().lower().partition("/")
        if first in ModelType:
            return {"type": first, "name": rest or None}
        return {"name": value}

    @model_serializer
    def _as_string(self) -> str:
        return str(self)

    def __str__(self) -> str:
        return "/".join(part for part in (self.type and self.type.value, self.name) if part)

    def matches(self, key: ModelKey) -> bool:
        return self.type in (None, key.type) and self.name in (None, key.name)

    def find(self, own: list[ModelKey], platform: list[ModelKey]) -> list[ModelKey]:
        """Return every model that matches.

        Searches the application's models, in models.yaml order, then the
        platform's, by name. Raises LookupError when none matches.
        """
        for models in (own, sorted(platform)):
            if found := [key for key in models if self.matches(key)]:
                return found
        raise LookupError(f"no model matches '{self}' in models.yaml or on the platform")


# The [aliases] section: the initial value of each alias.
Aliases = dict[Alias, ModelReference]
read_aliases = TypeAdapter(Aliases).validate_python


class EvalsSection(BaseModel):
    """The [evals] section of marigold.toml.

    aliases     {alias: models to evaluate}. Default: every model of the type
                of the alias's initial model
    operation   API operation that accepts a row
    output      path of the output in the response, for example "items.id"
    image       replacement for the marigold-evals image
    """

    model_config = ConfigDict(extra="forbid")

    aliases: dict[Alias, list[ModelReference]] = {}
    operation: str | None = None
    output: str | None = None
    image: str | None = None
