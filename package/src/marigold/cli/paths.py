"""Cache directory layout.

Paths are passed to compose as environment variables.
"""

from pathlib import Path

from marigold.cli.host_config import load_host_config

CACHE_SUBDIRS = {
    "models":       "data/models",
    "tmp":          "data/tmp",
    "outputs":      "data/outputs",
    "applications": "data/applications",
}

# Mounted by services with their own users. Must exist before compose runs:
# Docker creates missing bind sources, and their parents, owned by root.
SERVICE_SUBDIRS = ("data/postgres", "data/webui", "data/databases")

# Reserved entries in the applications directory. An underscore or dot
# prevents collision with application names, which are [a-z0-9-].
ARCHIVES_SUBDIR = "_archives"           # archives as installed, by digest
EXTRACTED_SUBDIR = "_src"               # extracted application trees
INSTALLED_INDEX_NAME = "installed.json"

# Mount point of the applications directory in the cache container.
CONTAINER_APPLICATIONS_DIR = "/applications"


class CacheNotWritable(Exception):
    """The cache layout is missing and cannot be created by this user."""


def cache_paths(cache_dir: Path) -> dict[str, Path]:
    """Return absolute host paths of the cache directories.

    models         downloaded weights
    tmp            worker offload space
    outputs        inference outputs
    applications   installed index, archives, extracted trees, and each
                   application's outputs and evals
    """
    return {name: cache_dir / rel for name, rel in CACHE_SUBDIRS.items()}


def archives_dir(cache_dir: Path) -> Path:
    return cache_paths(cache_dir)["applications"] / ARCHIVES_SUBDIR


def extracted_applications_dir(cache_dir: Path) -> Path:
    return cache_paths(cache_dir)["applications"] / EXTRACTED_SUBDIR


def installed_index_path(cache_dir: Path) -> Path:
    return cache_paths(cache_dir)["applications"] / INSTALLED_INDEX_NAME


def cache_dir_from_config(config: dict) -> Path:
    """Return the cache root of a merged config: [storage] location."""
    return Path(config["storage"]["location"])


def cache_dir_from_system_config() -> Path:
    """Return the cache root from the host config."""
    return load_host_config().storage.location


def container_path(path: Path, cache_dir: Path) -> str:
    """Map a host path to its path in the cache container.

    Raises if the path is outside the applications directory.
    """
    applications = cache_paths(cache_dir)["applications"]

    try:
        relative = Path(path).relative_to(applications)
    except ValueError as e:
        raise ValueError(
            f"{path} is not inside the cache ({applications}), so the cache "
            "container cannot read it. Install the application first:\n"
            f"  marigold application create {path} -o /tmp\n"
            "  marigold application install /tmp/<name>-<version>.tar.gz"
        ) from e

    return f"{CONTAINER_APPLICATIONS_DIR}/{relative}"


def ensure_cache_layout(cache_dir: Path) -> dict[str, Path]:
    """Create the cache layout and return its paths. Idempotent."""
    paths = cache_paths(cache_dir)
    extra = [archives_dir(cache_dir), extracted_applications_dir(cache_dir)]
    extra += [cache_dir / relative for relative in SERVICE_SUBDIRS]

    for path in list(paths.values()) + extra:
        if path.exists():
            continue

        try:
            path.mkdir(parents=True, exist_ok=True)
        except PermissionError as e:
            raise CacheNotWritable(
                f"cannot create {path}.\n"
                f"  sudo mkdir -p {path}\n"
                f"  sudo chown -R $(id -u):$(id -g) {path}"
            ) from e

    return paths
