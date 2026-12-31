"""Aliases: application parameters that select a model.

Declared in marigold.toml with an initial value:

    [aliases]
    embedding = "sentence-transformers/all-minilm-l6-v2"
    reranker = "text-similarity"

A value is a model name, a model type, or type/name. The same syntax
applies in [evals.aliases] and on the command line.
"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from marigold.core.enums import ModelType

TYPES = frozenset(type.value for type in ModelType)

# A model as the catalogue knows it: (type, name).
Key = tuple[str, str]

# Also the name of a request field, so it is written as one.
Alias = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]


class EvalsSection(BaseModel):
    """The [evals] section of marigold.toml.

    aliases     {alias: values to evaluate}. Default: every model of the type
    operation   API operation that accepts a row
    output      path of the output in the response, for example "items.id"
    image       replacement for the marigold-evals image
    """

    model_config = ConfigDict(extra="forbid")

    aliases: dict[Alias, list[str]] = {}
    operation: str | None = None
    output: str | None = None
    image: str | None = None


def parse(value: str) -> tuple[str | None, str | None]:
    """Return (type, name). Either is None when omitted from the value."""
    value = value.strip().lower()
    first, _, rest = value.partition("/")

    if first in TYPES:
        return first, rest or None
    return None, value


def matching(value: str, own: list[Key], platform: list[Key], wanted: str | None = None) -> list[Key]:
    """Return the models that match a value.

    A type matches the application's models of that type in models.yaml
    order, or the platform's when it declares none. A name matches one
    model. wanted selects the type of a name that has several.
    """
    type, name = parse(value)

    for models in (own, sorted(platform)):
        found = [m for m in models if type in (None, m[0]) and name in (None, m[1])]
        if found:
            break
    else:
        if name is None:
            raise LookupError(f"no {type} model in models.yaml, and none on the platform")
        raise LookupError(f"no model '{value}' in models.yaml, and none on the platform")

    if type is None and len(found) > 1:
        found = [m for m in found if m[0] == wanted] or found

    if type is None and len(found) > 1:
        raise ValueError(
            f"'{name}' is a model of {len(found)} types; write one of: "
            + ", ".join("/".join(m) for m in found)
        )
    return found


def initial(value: str, own: list[Key], platform: list[Key]) -> Key:
    """Return the default model of an alias."""
    return matching(value, own, platform)[0]
