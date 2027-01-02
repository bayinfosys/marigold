"""Evaluation planning: datasets, models and run keys.

One run is planned for each dataset and model.
"""

import hashlib
import json
import sys
import tomllib

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from marigold.core.aliases import Aliases, EvalsSection, ModelKey, ModelReference
from marigold.core.catalogue import load_catalogue_from_yaml
from marigold.evals.client import SetupError

# Default output path by model type.
MODEL_OUTPUT = {"instruct": "choices.0.content"}


class Dataset(BaseModel):
    """An entry in data.toml."""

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
    """Return {name: (dataset, folder)} from a data.toml. Paths are relative to folder."""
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
    """Merge the application's datasets with added ones. Added entries take precedence."""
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
    """Return (path, sha256) for a dataset.

    path is None for a dataset with a url. Its declared sha256 is used
    without fetching the file.
    """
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
    """Return the sha256 of a file, or of a folder's file names and hashes."""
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

def declared_models(paths: list[Path]) -> list[ModelKey]:
    """Return the key of each model in models.yaml files, in file order."""
    items = load_catalogue_from_yaml([str(path) for path in paths])
    return list(dict.fromkeys(ModelKey(item.type.value, item.name) for item in items))


def candidates(
    declared: Aliases, listed: dict[str, list[ModelReference]], given: list[tuple[str, ModelReference]],
    own: list[ModelKey], platform: list[ModelKey],
) -> dict[str, list[ModelKey]]:
    """Return {alias: models to evaluate}.

    Precedence: command-line values, [evals.aliases], then every model of
    the type of the alias's initial model.
    """
    if unknown := sorted({alias for alias, _ in given} - declared.keys()):
        raise SetupError(f"no alias {', '.join(unknown)}; the aliases are: {', '.join(declared) or 'none'}")

    result = {}

    for alias, initial in declared.items():
        references = [reference for name, reference in given if name == alias] or listed.get(alias)

        if not references:
            references = [ModelReference(type=initial.find(own, platform)[0].type)]

        result[alias] = list(dict.fromkeys(key for r in references for key in r.find(own, platform)))

    return result


def only_models(own: list[ModelKey]) -> Aliases:
    """Return the implicit alias of an application without [aliases]."""
    types = sorted({key.type for key in own})

    if len(types) != 1:
        raise SetupError(
            f"the application has models of {len(types)} types ({', '.join(types) or 'none'}). "
            '[aliases] in marigold.toml says which to evaluate, such as model = "instruct"'
        )
    return {"model": ModelReference(type=types[0])}


# ---------------------------------------------------------------------------
# Identity
# ---------------------------------------------------------------------------

def digest_of(content: dict) -> str:
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def make_cases(
    *, name: str, section: EvalsSection, datasets: dict, alias: str, models: list[ModelKey],
    platform: dict[ModelKey, dict], host: dict, digest: str, limit: int | None,
) -> list[dict]:
    """Return one case for each dataset and model.

    datasets   {name: (Dataset, path or None, sha256)}
    platform   catalogue entries by (type, name)

    key identifies a run: a hash of host, application, dataset and model.
    nonce is sent with every request: a hash of host and model. Runs with
    the same host and model share stored results.
    """
    cases = []

    for dataset_name, (dataset, path, sha256) in datasets.items():
        entry = {
            **dataset.model_dump(exclude={"url", "path", "licence", "description", "notes"}),
            "name": dataset_name, "sha256": sha256, "limit": limit,
        }

        for model in models:
            details = {field: platform[model].get(field) for field in ("type", "name", "provider", "settings")}
            used = {**entry, "output": dataset.output or section.output or MODEL_OUTPUT.get(model.type)}

            cases.append({
                "key": digest_of({"host": host, "application": digest, "dataset": used, "model": details}),
                "nonce": digest_of({"host": host, "model": details}),
                "name": name,
                "dataset": {
                    **used, "path": path and str(path), "url": dataset.url,
                    "licence": dataset.licence, "description": dataset.description, "notes": dataset.notes,
                },
                "models": {alias: model.name},
                "types": {alias: model.type},
                "host": host,
                "application": digest,
            })

    return cases
