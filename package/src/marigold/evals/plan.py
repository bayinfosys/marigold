"""Plan an evaluation: which data, which models, and what identifies each
combination.

An application is a function of its models and its data. An evaluation
fixes the data and tries every combination of the models, one case for
each. run.py carries the cases out.
"""

import hashlib
import itertools
import json
import sys
import tomllib

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from marigold.core.aliases import Key, EvalsSection, initial, matching, parse
from marigold.core.catalogue import load_catalogue_from_yaml
from marigold.evals.application import SetupError

# Where an answer has the text that is compared, for a model called by
# itself. For any other type a dataset or [evals] names it.
MODEL_OUTPUT = {"instruct": "choices.0.content"}


class Dataset(BaseModel):
    """One entry in a data.toml."""

    model_config = ConfigDict(extra="forbid")

    format: str
    url: str | None = None
    path: str | None = None
    sha256: str | None = Field(None, pattern="^[0-9a-f]{64}$")
    licence: str | None = None
    description: str | None = None
    notes: str | None = None

    expected: str | None = None
    fields: dict[str, str] = {}
    split: str | None = None
    score: list[str] = []
    operation: str | None = None
    output: str | None = None

    @field_validator("url")
    @classmethod
    def _url(cls, value):
        if value is not None and not value.startswith("https://"):
            raise ValueError(f"'{value}' must be https://")
        return value

    @model_validator(mode="after")
    def _one_source(self):
        if bool(self.url) == bool(self.path):
            raise ValueError("give either url or path")
        return self


def read_datasets(path: Path) -> dict[str, tuple[Dataset, Path]]:
    """{name: (dataset, folder)} from a data.toml. A path in it is
    relative to the folder it is in."""
    try:
        entries = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise SetupError(f"cannot parse {path}: {e}") from None

    datasets = {}

    for name, entry in entries.items():
        if not isinstance(entry, dict):
            raise SetupError(f"{path}: '{name}' is outside a dataset. Each begins with its [name]")
        try:
            datasets[name] = (Dataset.model_validate(entry), path.parent)
        except ValidationError as e:
            problems = "; ".join(
                f"{'.'.join(str(p) for p in error['loc']) or 'entry'}: {error['msg']}" for error in e.errors()
            )
            raise SetupError(f"{path} [{name}]: {problems}") from None

    return datasets


def all_datasets(own: Path, added: list[Path], only: list[str]) -> dict[str, tuple[Dataset, Path]]:
    """The application's datasets and those added, which replace any of
    the same name."""
    datasets = read_datasets(own) if own.exists() else {}

    for path in added:
        extra = read_datasets(path)
        for name in sorted(extra.keys() & datasets.keys()):
            print(f"marigold: dataset {name} is taken from the added {path.name}", file=sys.stderr)
        datasets.update(extra)

    if unknown := [name for name in only if name not in datasets]:
        raise SetupError(f"no dataset {', '.join(unknown)}; there are: {', '.join(datasets) or 'none'}")

    return {name: datasets[name] for name in only or datasets}


def identify(name: str, dataset: Dataset, folder: Path) -> tuple[Path | None, str]:
    """(where the data is, its sha256). A dataset with a url is known by
    the sha256 it declares, and is not fetched for this."""
    if dataset.url:
        if not dataset.sha256:
            raise SetupError(
                f"dataset {name} has a url and no sha256, so a change in it would go unseen. "
                "Download it once, and write what sha256sum says of it"
            )
        return None, dataset.sha256

    path = folder / dataset.path

    if not path.exists():
        raise SetupError(f"dataset {name}: no {dataset.path} beside the file that declares it")

    sha256 = sha256_of(path)

    if dataset.sha256 and sha256 != dataset.sha256:
        raise SetupError(f"dataset {name}: {dataset.path} has sha256 {sha256}, not {dataset.sha256}")
    return path, sha256


def sha256_of(path: Path) -> str:
    """Of a file's bytes; of a folder, of its files' names and hashes."""
    if path.is_file():
        with open(path, "rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()

    lines = [
        f"{sha256_of(file)}  {file.relative_to(path).as_posix()}\n"
        for file in sorted(path.rglob("*")) if file.is_file()
    ]
    return hashlib.sha256("".join(lines).encode()).hexdigest()


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

def declared_models(paths: list[Path]) -> list[Key]:
    """(type, name) of each model in models.yaml files, in their order."""
    items = load_catalogue_from_yaml([str(path) for path in paths])
    return list(dict.fromkeys((item.type.value, item.name) for item in items))


def candidates(
    declared: dict[str, str], listed: dict[str, list[str]], given: list[str],
    own: list[Key], platform: list[Key],
) -> dict[str, list[Key]]:
    """{alias: the models to try as it}.

    declared is the application's [aliases], and says each one's type.
    What is tried is, first of these: the values given on the command
    line as alias=value, those listed under [evals.aliases], and every
    model of the type.
    """
    chosen: dict[str, list[str]] = {}

    for argument in given:
        alias, separator, value = argument.partition("=")

        if not separator or alias not in declared:
            raise SetupError(
                f"--alias {argument}: write alias=model; the aliases are: {', '.join(declared) or 'none'}"
            )
        chosen.setdefault(alias, []).append(value)

    result = {}

    for alias, value in declared.items():
        type = parse(value)[0] or initial(value, own, platform)[0]
        values = chosen.get(alias) or listed.get(alias) or [type]
        found = list(dict.fromkeys(key for v in values for key in matching(v, own, platform, type)))

        if other := [f"{name} ({t})" for t, name in found if t != type]:
            raise SetupError(f"{alias} is a {type} model, and these are not: {', '.join(other)}")
        result[alias] = found

    return result


def only_models(own: list[Key]) -> dict[str, str]:
    """The aliases of an application that has no API and declares none.
    It is its models, so it has one alias, for all of them."""
    types = sorted({type for type, _ in own})

    if len(types) != 1:
        raise SetupError(
            f"the application has models of {len(types)} types ({', '.join(types) or 'none'}). "
            '[aliases] in marigold.toml says which to evaluate, such as model = "instruct"'
        )
    return {"model": types[0]}


def combinations(choice: dict[str, list[Key]]) -> list[dict[str, Key]]:
    """Every combination of one model for each alias. Without aliases
    there is one, of no models."""
    return [dict(zip(choice, names)) for names in itertools.product(*choice.values())]


# ---------------------------------------------------------------------------
# Identity
# ---------------------------------------------------------------------------

def case_key(host: dict, application: str, dataset: dict, models: dict) -> str:
    """The same key means that nothing has changed."""
    content = {"host": host, "application": application, "dataset": dataset, "models": models}
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def make_cases(
    *, section: EvalsSection, datasets: dict, variations: list[dict], platform: dict[Key, dict],
    host: dict, digest: str, limit: int | None,
) -> list[dict]:
    """A case for each dataset with each combination of models.

    datasets is {name: (Dataset, path or None, sha256)}, and
    platform the catalogue's entry for each model, whose settings are the
    ones it runs with.
    """
    cases = []

    for name, (dataset, path, sha256) in datasets.items():
        operation = dataset.operation or section.operation
        output = dataset.output or section.output

        entry = {
            **dataset.model_dump(exclude={"url", "path", "licence", "description", "notes"}),
            "name": name, "sha256": sha256, "limit": limit,
        }

        for variation in variations:
            details = {
                alias: {field: platform[key].get(field) for field in ("type", "name", "provider", "settings")}
                for alias, key in variation.items()
            }
            types = {alias: type for alias, (type, _) in variation.items()}
            part = output

            if part is None and not operation and len(types) == 1:
                part = MODEL_OUTPUT.get(*types.values())

            cases.append({
                "key": case_key(host, digest, {**entry, "operation": operation, "output": part}, details),
                "dataset": {
                    **entry, "path": path and str(path), "url": dataset.url,
                    "licence": dataset.licence, "description": dataset.description, "notes": dataset.notes,
                },
                "models": {alias: name for alias, (_, name) in variation.items()},
                "types": types,
                "operation": operation,
                "output": part,
                "host": host,
                "application": digest,
            })

    return cases
