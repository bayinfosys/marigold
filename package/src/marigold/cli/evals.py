"""Plan an evaluation: which data, which models, and what identifies each
combination.

An application is a function of its models and its data. An evaluation
fixes the data and tries every combination of the models, one case for
each. marigold.evals carries the plan out, in the application's
container.
"""

import hashlib
import itertools
import json
import os
import platform
import subprocess
import tomllib

from pathlib import Path

import httpx

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from marigold.cli import manifest
from marigold.cli.aliases import Key, initial, matching, parse
from marigold.cli.application_config import EvalsSection

DATA_TOML = "data.toml"
EVALS_FOLDER = "evals"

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
        raise ValueError(f"cannot parse {path}: {e}") from None

    datasets = {}

    for name, entry in entries.items():
        if not isinstance(entry, dict):
            raise ValueError(f"{path}: '{name}' is outside a dataset. Each begins with its [name]")
        try:
            datasets[name] = (Dataset.model_validate(entry), path.parent)
        except ValidationError as e:
            problems = "; ".join(
                f"{'.'.join(str(p) for p in error['loc']) or 'entry'}: {error['msg']}" for error in e.errors()
            )
            raise ValueError(f"{path} [{name}]: {problems}") from None

    return datasets


def fetch(name: str, dataset: Dataset, folder: Path, store: Path) -> tuple[Path, str]:
    """(where the data is, its sha256). A download is kept by its hash."""
    if dataset.path:
        found = (folder / dataset.path).resolve()
        if not found.exists():
            raise FileNotFoundError(f"dataset {name}: no {found}")
        # A folder is known by its manifest, as an application is.
        sha256 = (
            manifest.text_digest(manifest.manifest_text(found)) if found.is_dir()
            else manifest.file_sha256(found)
        )
        if dataset.sha256 and sha256 != dataset.sha256:
            raise ValueError(f"dataset {name}: {found} has sha256 {sha256}, not {dataset.sha256}")
        return found, sha256

    if dataset.sha256 and (kept := store / dataset.sha256).exists():
        return kept, dataset.sha256

    print(f"marigold: downloading {name} from {dataset.url}")
    store.mkdir(parents=True, exist_ok=True)
    part = store / f"{os.getpid()}.part"

    try:
        with httpx.stream("GET", dataset.url, follow_redirects=True, timeout=60) as response:
            response.raise_for_status()
            with open(part, "wb") as f:
                for chunk in response.iter_bytes():
                    f.write(chunk)

        sha256 = manifest.file_sha256(part)

        if dataset.sha256 is None:
            raise ValueError(
                f"dataset {name} has a url and no sha256, so a change in it would go unseen. "
                f'What is there now has: sha256 = "{sha256}"'
            )
        if sha256 != dataset.sha256:
            raise ValueError(f"dataset {name}: the download has sha256 {sha256}, not {dataset.sha256}")

        part.rename(store / sha256)
    finally:
        part.unlink(missing_ok=True)

    return store / sha256, sha256


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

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
            raise ValueError(
                f"--alias {argument}: write alias=model; the aliases are: {', '.join(declared) or 'none'}"
            )
        chosen.setdefault(alias, []).append(value)

    result = {}

    for alias, value in declared.items():
        type = parse(value)[0] or initial(value, own, platform)[0]
        values = chosen.get(alias) or listed.get(alias) or [type]
        found = list(dict.fromkeys(key for v in values for key in matching(v, own, platform, type)))

        if other := [f"{name} ({t})" for t, name in found if t != type]:
            raise ValueError(f"{alias} is a {type} model, and these are not: {', '.join(other)}")
        result[alias] = found

    return result


def only_models(own: list[Key]) -> dict[str, str]:
    """The aliases of an application that has no API and declares none.
    It is its models, so it has one alias, for all of them."""
    types = sorted({type for type, _ in own})

    if len(types) != 1:
        raise ValueError(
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

def _gpus() -> list[str]:
    """Name, memory and driver of each GPU, as nvidia-smi gives them."""
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    return result.stdout.strip().splitlines() if result.returncode == 0 else []


def _first_value(path: str, key: str) -> str | None:
    try:
        for line in Path(path).read_text().splitlines():
            name, _, value = line.partition(":")
            if name.strip() == key:
                return value.strip()
    except OSError:
        pass
    return None


def host_details(version: str, model_settings: dict) -> dict:
    """What a result depends on here, and nothing that varies by itself.

    The machine is the one the CLI runs on, which on a deployment with
    workers elsewhere is not theirs.
    """
    return {
        "gpus": _gpus(),
        "cpu": _first_value("/proc/cpuinfo", "model name") or platform.machine(),
        "cpus": os.cpu_count(),
        "memory": _first_value("/proc/meminfo", "MemTotal"),
        "marigold": version,
        "models": model_settings,
    }


def case_key(host: dict, application: str, dataset: dict, models: dict) -> str:
    """The same key means that nothing has changed."""
    content = {"host": host, "application": application, "dataset": dataset, "models": models}
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def make_cases(
    *, section: EvalsSection, datasets: dict, variations: list[dict], platform: dict[Key, dict],
    host: dict, digest: str, limit: int | None,
) -> list[dict]:
    """A case for each dataset with each combination of models.

    datasets is {name: (Dataset, sha256, path in the container)}, and
    platform the catalogue's entry for each model, whose settings are the
    ones it runs with.
    """
    cases = []

    for name, (dataset, sha256, path) in datasets.items():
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
                "dataset": {**entry, "path": path, "licence": dataset.licence, "url": dataset.url},
                "models": {alias: name for alias, (_, name) in variation.items()},
                "types": types,
                "operation": operation,
                "output": part,
                "host": host,
                "application": digest,
            })

    return cases
