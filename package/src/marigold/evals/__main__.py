"""Command-line entry point for application evaluation."""

import argparse
import os
import sys
import tomllib
import zipfile

from pathlib import Path

import httpx
import yaml

from pydantic import ValidationError

from marigold.core.aliases import EvalsSection, ModelKey, ModelReference, read_aliases
from marigold.evals import plan
from marigold.evals.application import Application, RequestFailed, SetupError
from marigold.evals.run import run

APPLICATION = Path("/application")
RESULTS = Path("/results")


def say(message: str):
    print(f"marigold: {message}", file=sys.stderr, flush=True)


def assignment(text: str) -> tuple[str, ModelReference]:
    """Parse ALIAS=VALUE."""
    alias, _, value = text.partition("=")
    return alias, ModelReference.model_validate(value)


def parse_arguments(arguments: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m marigold.evals", description=__doc__)
    parser.add_argument("--dataset", action="append", default=[], metavar="NAME")
    parser.add_argument("--alias", action="append", default=[], metavar="ALIAS=VALUE", type=assignment)
    parser.add_argument("--limit", type=int, metavar="N")
    parser.add_argument("--add-data", action="append", default=[], metavar="FILE", type=Path)
    parser.add_argument("--add-models", action="append", default=[], metavar="FILE", type=Path)
    options = parser.parse_args(arguments)

    if options.limit is not None and options.limit < 1:
        parser.error("--limit must be 1 or more")
    return options


def evaluate(options: argparse.Namespace) -> int:
    name = os.environ["MARIGOLD_APPLICATION_NAME"]
    base = os.environ["MARIGOLD_API_BASE"]
    evals = APPLICATION / "evals"

    config = tomllib.loads((APPLICATION / "marigold.toml").read_text(encoding="utf-8"))
    section = EvalsSection.model_validate(config.get("evals", {}))
    declared = config.get("application", {})
    has_api = bool(declared.get("endpoint"))

    # -- the data --

    datasets = plan.all_datasets(evals / "data.toml", options.add_data, options.dataset)

    if not datasets:
        say(f"warning: '{name}' has no evals")
        return 0

    if has_api and not (evals / "evaluate.py").exists():
        for dataset, (entry, _) in datasets.items():
            if not (entry.operation or section.operation):
                raise SetupError(
                    f"'{name}' has an API, and nothing says which operation takes the rows of {dataset}. "
                    'Write operation = "..." under [evals] in marigold.toml'
                )

    # -- the models --

    platform = Application(base, name)

    try:
        models = platform.request("GET", "/models", reconnect=0).json()
    except httpx.HTTPError as e:
        raise SetupError(f"the platform does not answer at {base} ({e}); run: marigold platform start") from None

    catalogue = {ModelKey(model["type"], model["name"]): model for model in models if not model["failed_reason"]}

    own_files = [APPLICATION / file for file in declared.get("models_yaml", ["models.yaml"])]
    own = plan.declared_models([*filter(Path.exists, own_files), *options.add_models])
    aliases = read_aliases(config.get("aliases", {})) or ({} if has_api else plan.only_models(own))
    choice = plan.candidates(aliases, section.aliases, options.alias, own, list(catalogue))
    absent = sorted({key.name for keys in choice.values() for key in keys if key not in catalogue})

    if absent:
        say(f"skipped, not on the platform or failed to load: {', '.join(absent)}. "
            f"marigold cache populate {name} downloads an application's models")

    choice = {alias: [key for key in keys if key in catalogue] for alias, keys in choice.items()}

    if empty := [alias for alias, keys in choice.items() if not keys]:
        raise SetupError(f"no model is ready for {', '.join(empty)}")

    # -- the host --

    host = platform.request("GET", "/status/platform").json()

    if not host["workers"]:
        raise SetupError("no worker is running, so nothing would answer: marigold status platform")

    if has_api:
        platform.read_document(reconnect=0)

    # -- the evaluation --

    cases = plan.make_cases(
        section=section,
        datasets={
            dataset: (entry, *plan.identify(dataset, entry, folder))
            for dataset, (entry, folder) in datasets.items()
        },
        variations=plan.combinations(choice),
        platform=catalogue,
        host=host,
        digest=os.environ["MARIGOLD_APPLICATION_DIGEST"],
        limit=options.limit,
    )

    tried = " x ".join(f"{len(keys)} {alias}" for alias, keys in choice.items()) or "no aliases to vary"
    say(f"evaluating '{name}': {len(datasets)} dataset(s), {tried} = {len(cases)} evaluation(s)")

    return run(cases, name, base, evals, RESULTS)


def main(arguments: list[str] | None = None) -> int:
    options = parse_arguments(arguments)

    try:
        return evaluate(options)
    except (
        SetupError, RequestFailed, httpx.HTTPError, zipfile.BadZipFile, ValidationError,
        yaml.YAMLError, LookupError, ValueError, OSError,
    ) as e:
        say(str(e))
        return 1


if __name__ == "__main__":
    sys.exit(main())
