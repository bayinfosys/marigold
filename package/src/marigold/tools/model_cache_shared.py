"""Cache providers.

A provider downloads, inspects and removes the cached files of one model.
Cache layout is defined in marigold.core.model_cache.

    get_provider(item)                        provider of a catalogue item
    is_model_complete(cache_path, name)       download state of a model
    inspect_to_dict(catalogue, cache_path)    cache state as a dictionary
    run_inspect(state)                        print cache state
    print_build_summary_from_dict(result)     print a build result
"""

import logging
import os
import shutil

from datetime import datetime, timezone
from pathlib import Path

from marigold.core.db_models import ModelCatalogueItem
from marigold.core.enums import ModelProvider
from marigold.core.model_settings import (
    describe_settings,
    load_host_settings,
    resolve_settings,
    resolved_values,
)
from marigold.core.model_cache import GB, cached_models, model_bytes, model_dir_name
from marigold.core.registry import _SPECS

log = logging.getLogger("marigold.model-cache")


def is_model_complete(cache_path: Path, model_name: str) -> bool:
    """Return True if the model has a snapshot.

    TODO: detect interrupted downloads by their .incomplete blobs.
    """
    snapshots = cache_path / model_dir_name(model_name) / "snapshots"

    if not snapshots.exists():
        return False

    return any(snapshots.iterdir())


# ---------------------------------------------------------------------------
# Provider interface
# ---------------------------------------------------------------------------


class Provider:
    """Base class of cache providers.

    Registered in _PROVIDERS and selected by the provider field in
    models.yaml.
    """

    def build(self, model: ModelCatalogueItem, cache_path: Path, hf_token: str) -> bool:
        """Download the model. Return True on success."""
        raise NotImplementedError

    def inspect(self, model: ModelCatalogueItem, cache_path: Path) -> tuple:
        """Return (status, size_gb). Status: ok, MISSING or INCOMPLETE."""
        raise NotImplementedError

    def prune(self, name: str, path: Path) -> bool:
        """Remove the model. Return True on success."""
        raise NotImplementedError


class HuggingFaceProvider(Provider):
    """Models from the Hugging Face hub."""

    def build(self, model: ModelCatalogueItem, cache_path: Path, hf_token: str) -> bool:
        name = model.name
        model_type = model.type

        if model_type not in _SPECS:
            log.error("%s: unknown model type '%s'", name, model_type)
            return False

        if is_model_complete(cache_path, name):
            log.info("skip %s (complete)", name)
            return True

        if hf_token:
            os.environ["HF_TOKEN"] = hf_token
        else:
            log.warning("HF_TOKEN not provided")

        # FIXME: duplicates values defined in the container.
        os.environ["HF_HUB_CACHE"] = str(cache_path)
        os.environ["HF_HUB_OFFLINE"] = "0"
        os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "0"

        # Worker settings, so that the same files are downloaded and loaded.
        # 4-bit is disabled: it requires a GPU and does not affect download.
        settings = resolve_settings(model_type, name, model.settings, load_host_settings())
        settings["load_in_4bit"] = {"value": False, "source": "cache-init"}
        log.info("settings for '%s': %s", name, describe_settings(settings))
        try:
            _SPECS[model_type].loader(
                name,
                cache_dir=str(cache_path),
                local_files_only=False,
                settings=resolved_values(settings),
            )
            return True
        except Exception as e:
            log.error("%s: loader failed [%s]", name, str(e))
            return False

    def inspect(self, model: ModelCatalogueItem, cache_path: Path) -> tuple:
        name = model.name

        if name not in cached_models(cache_path):
            return ("MISSING", 0.0)

        size = model_bytes(name, cache_path) / GB

        if not is_model_complete(cache_path, name):
            return ("INCOMPLETE", size)

        return ("ok", size)

    def prune(self, name: str, path: Path) -> bool:
        try:
            shutil.rmtree(path)
            log.info("pruned %s", name)
            return True
        except OSError as e:
            log.error("failed to prune %s: %s", name, e)
            return False


class ToolsProvider(Provider):
    """Built-in compute steps without weights."""

    def build(self, model: ModelCatalogueItem, cache_path: Path, hf_token: str) -> bool:
        return True

    def inspect(self, model: ModelCatalogueItem, cache_path: Path) -> tuple:
        return ("ok", 0.0)

    def prune(self, name: str, path: Path) -> bool:
        return True


_PROVIDERS = {
    ModelProvider.HUGGINGFACE: HuggingFaceProvider(),
    ModelProvider.TOOLS: ToolsProvider(),
}


def get_provider(model: ModelCatalogueItem) -> tuple:
    """Return (provider key, provider). provider is None if the key is not registered."""
    return model.provider, _PROVIDERS.get(model.provider)


# ---------------------------------------------------------------------------
# Inspect
# ---------------------------------------------------------------------------


def inspect_to_dict(catalogue: list[ModelCatalogueItem], cache_path: Path) -> dict:
    """Return the cache state as a dictionary.

    {
        "inspected_at": "2026-04-25T10:00:00Z",
        "declared":     5,
        "found":        4,
        "total_gb":     12.3,
        "models": {
            "stable-diffusion-v1-5": {"status": "ok",          "size_gb": 4.12},
            "clip-ViT-B-32":         {"status": "MISSING",     "size_gb": 0.0},
            "old-model":             {"status": "UNDECLARED",  "size_gb": 1.5},
        },
        "anomalies": ["clip-ViT-B-32", "old-model"]
    }

    Status: ok, MISSING, INCOMPLETE, UNDECLARED or ERROR.
    """
    declared = {m.name for m in catalogue}
    existing = cached_models(cache_path)
    model_states = {}
    anomalies = []
    total_gb = 0.0

    for model in catalogue:
        name = model.name
        provider_key, provider = get_provider(model)

        if provider is None:
            log.error("%s: unknown provider '%s'", name, provider_key)
            model_states[name] = {"status": "ERROR", "size_gb": 0.0}
            anomalies.append(name)
            continue

        status, gb = provider.inspect(model, cache_path)
        model_states[name] = {"status": status, "size_gb": round(gb, 3)}
        total_gb += gb

        if status in ("MISSING", "INCOMPLETE"):
            anomalies.append(name)

    for name, path in existing.items():
        if name in declared:
            continue

        gb = model_bytes(name, cache_path) / GB
        model_states[name] = {"status": "UNDECLARED", "size_gb": round(gb, 3)}
        total_gb += gb
        anomalies.append(name)

    return {
        "inspected_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "declared": len(declared),
        "found": len(existing),
        "total_gb": round(total_gb, 3),
        "models": model_states,
        "anomalies": anomalies,
    }


def run_inspect(state: dict) -> None:
    print("\n--- cache inspection ---")
    print("  declared in config: %i" % state["declared"])
    print("  found on disk:      %i\n" % state["found"])

    for name, entry in state["models"].items():
        print("  %-12s %-55s %.2f GB" % (entry["status"], name, entry["size_gb"]))

    print("\n  total cache size: %.2f GB" % state["total_gb"])

    if state["anomalies"]:
        print("  anomalies: %i" % len(state["anomalies"]))

    print()


def print_build_summary_from_dict(result: dict) -> None:
    print("\n--- build summary ---")

    for name in result.get("cached", []):
        print("  cached:  %s" % name)

    for name in result.get("pruned", []):
        print("  pruned:  %s" % name)

    for name in result.get("errors", []):
        print("  error:   %s" % name)

    print("\n  total cache size: %.2f GB" % result.get("total_gb", 0.0))

    if result.get("errors"):
        print("  errors: %i" % len(result["errors"]))

    print()
