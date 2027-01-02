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
from marigold.evals.client import Platform, RequestFailed, SetupError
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

    # -- the data --

    datasets = plan.all_datasets(evals / "data.toml", options.add_data, options.dataset)

    if not datasets:
        say(f"warning: '{name}' has no evals")
        return 0

    # -- the models --

    platform = Platform(base)

    try:
        entries = platform.request("GET", "/models", reconnect=0).json()
    except httpx.HTTPError as e:
        raise SetupError(f"the platform does not answer at {base} ({e}); run: marigold platform start") from None

    catalogue = {ModelKey(model["type"], model["name"]): model for model in entries if not model["failed_reason"]}

    own_files = [APPLICATION / file for file in declared.get("models_yaml", ["models.yaml"])]
    own = plan.declared_models([*filter(Path.exists, own_files), *options.add_models])
    aliases = read_aliases(config.get("aliases", {})) or plan.only_models(own)

    if len(aliases) != 1:
        raise SetupError(f"an evaluation has one alias, and marigold.toml declares {', '.join(aliases)}")

    choice = plan.candidates(aliases, section.aliases, options.alias, own, list(catalogue))
    ((alias, keys),) = choice.items()
    absent = sorted({key.name for key in keys if key not in catalogue})

    if absent:
        say(f"skipped, not on the platform or failed to load: {', '.join(absent)}. "
            f"marigold cache populate {name} downloads an application's models")

    models = [key for key in keys if key in catalogue]

    if not models:
        raise SetupError(f"no model is ready for {alias}")

    # -- the host --

    host = platform.request("GET", "/status/platform").json()

    if not host["workers"]:
        raise SetupError("no worker is running, so nothing would answer: marigold status platform")

    # -- the evaluation --

    cases = plan.make_cases(
        name=name, section=section,
        datasets={
            dataset: (entry, *plan.identify(dataset, entry, folder))
            for dataset, (entry, folder) in datasets.items()
        },
        alias=alias, models=models,
        platform=catalogue,
        host=host,
        digest=os.environ["MARIGOLD_APPLICATION_DIGEST"],
        limit=options.limit,
    )

    say(f"'{name}': {len(datasets)} dataset(s) x {len(models)} model(s) = {len(cases)} evaluation(s)")

    return run(cases, name, platform, evals, RESULTS)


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
