"""Aliases: the models an application takes as parameters.

marigold.toml declares each with an initial value:

    [aliases]
    embedding = "sentence-transformers/all-minilm-l6-v2"
    reranker = "text-similarity"

A value names a model, a model type, or both as type/name, which is how
the API addresses a model. The same rules hold wherever a value is given:
in marigold.toml, in the application's evals, and on the command line.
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
    """[evals] in marigold.toml: what an evaluation calls, the values it
    tries, and the image it runs in.

    aliases    {alias: values to try}. One left out is tried with every
               model of its type
    operation  the operation of the application's API that takes a row
    output     where the output is in the answer, such as "items.id"
    image      an image to run in place of marigold-evals. It is given the
               same files, environment and arguments
    """

    model_config = ConfigDict(extra="forbid")

    aliases: dict[Alias, list[str]] = {}
    operation: str | None = None
    output: str | None = None
    image: str | None = None


def parse(value: str) -> tuple[str | None, str | None]:
    """(type, name), either of them None when the value leaves it out."""
    value = value.strip().lower()
    first, _, rest = value.partition("/")

    if first in TYPES:
        return first, rest or None
    return None, value


def matching(value: str, own: list[Key], platform: list[Key], wanted: str | None = None) -> list[Key]:
    """The models a value stands for, in order.

    A type stands for every model of that type: the application's own as
    models.yaml lists them, or, when it lists none, the platform's by
    name. A name stands for one model, the application's own or another
    on the platform. wanted is the type to take for a name that has
    several.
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
    """The model an alias has when nothing else is given."""
    return matching(value, own, platform)[0]
