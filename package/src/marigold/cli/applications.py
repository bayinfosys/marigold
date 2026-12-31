"""Application identity, installation and resolution.

An application is a directory, or an archive of one, containing
marigold.toml, models.yaml files and code. resolve_target() maps a name,
directory or archive to a local root.

The cache container reads installed applications only. The executor
mounts the resolved root, so a directory can be edited in place.

TODO: move the installed index to the cache container.
"""

import json
import re
import shutil

from datetime import datetime, timezone
from pathlib import Path

from marigold.cli import archives, manifest
from marigold.cli.config import APPLICATION_CONFIG_NAME, load_application_toml, setting
from marigold.cli.paths import (
    cache_dir_from_system_config,
    ensure_cache_layout,
    installed_index_path as _installed_index_path,
)
from marigold.cli.application_config import NAME_RE

_NAME_SEPARATORS = re.compile(r"[^a-z0-9]+")

# ---------------------------------------------------------------------------
# identity
# ---------------------------------------------------------------------------

LOCAL_VERSION = "local"


def declared_name(
    application_dir: Path,
    config: dict,
    require_declared: bool = False,
) -> str:
    """Return [application].name.

    Falls back to the directory name, unless require_declared is set, as it
    is for archives. Applications have no version of their own; the
    version is the registry tag, or LOCAL_VERSION.
    """
    name = config.get("application", {}).get("name")

    if require_declared and not name:
        raise ValueError(
            f"{application_dir / APPLICATION_CONFIG_NAME}: [application] "
            "needs name to build or install an archive"
        )

    name = str(name or application_dir.name).lower()

    if not NAME_RE.match(name):
        raise ValueError(
            f"invalid application name '{name}': lowercase letters, digits "
            f"and hyphens only. Set [application].name in "
            f"{APPLICATION_CONFIG_NAME}."
        )

    return name


def application_name(application_dir: Path, config: dict) -> str:
    """Return the name used for the application's containers.

    Precedence: [execution].name, [application].name, directory name. A
    directory name is normalised for compose. An invalid declared name is an
    error.
    """
    declared = (
        config.get("execution", {}).get("name")
        or config.get("application", {}).get("name")
    )

    if declared:
        name = str(declared).lower()
        if not NAME_RE.match(name):
            raise ValueError(
                f"invalid application name '{declared}': lowercase letters, "
                "digits and hyphens only."
            )
        return name

    name = _NAME_SEPARATORS.sub("-", application_dir.name.lower()).strip("-")

    if not name or not NAME_RE.match(name):
        raise ValueError(
            f"cannot derive an application name from directory "
            f"'{application_dir.name}'. Set [execution].name in "
            f"{APPLICATION_CONFIG_NAME}."
        )

    return name


def models_yaml_paths(application_dir: Path, config: dict) -> list[Path]:
    """Return the application's models.yaml files as host paths."""
    names = setting(config, "application", "models_yaml", ["models.yaml"])
    paths = [application_dir / name for name in names]
    missing = [p for p in paths if not p.exists()]

    if missing:
        raise FileNotFoundError(
            "declared models.yaml not found: " + ", ".join(str(p) for p in missing)
        )

    return paths


def application_models(application_dir: Path, config: dict) -> list:
    """Return the catalogue items an application declares. Parsed in-process."""
    from marigold.core.catalogue import load_catalogue_from_yaml

    return load_catalogue_from_yaml(
        [str(p) for p in models_yaml_paths(application_dir, config)]
    )


# ---------------------------------------------------------------------------
# installed index
# ---------------------------------------------------------------------------

def installed_index_path() -> Path:
    return _installed_index_path(cache_dir_from_system_config())


def load_installed() -> dict:
    """Return the installed application index: {name: record}."""
    path = installed_index_path()

    if not path.exists():
        return {}

    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError as e:
        raise ValueError(f"cannot parse {path}: {e}") from e


def save_installed(index: dict) -> None:
    ensure_cache_layout(cache_dir_from_system_config())
    path = installed_index_path()

    staging = path.with_suffix(".partial")
    staging.write_text(json.dumps(index, indent=2, sort_keys=True) + "\n")
    staging.replace(path)


# ---------------------------------------------------------------------------
# build and install
# ---------------------------------------------------------------------------

def build_archive(source: Path, output: Path, version: str = LOCAL_VERSION) -> tuple[Path, int, str]:
    """Build an archive. Return (path, file count, manifest digest).

    output is a directory or an archive filename. A directory receives
    <name>-<version>.tar.gz.
    """
    config_path = source / APPLICATION_CONFIG_NAME

    if not config_path.exists():
        raise FileNotFoundError(f"no {APPLICATION_CONFIG_NAME} in {source}")

    name = declared_name(source, load_application_toml(config_path), require_declared=True)

    if archives.is_archive(output.name):
        archive = output
    else:
        archive = output / f"{name}-{version}.tar.gz"

    count = archives.write_archive(source, archive)
    _, digest = manifest.application_manifest(source)

    return archive, count, digest


def install(
    archive: Path,
    version: str = LOCAL_VERSION,
    expected_manifest: str | None = None,
    registry: str | None = None,
) -> tuple[str, Path, dict, dict | None]:
    """Install an archive. Return (name, root, record, previous record or None).

    version             registry tag, or LOCAL_VERSION
    expected_manifest   digest the installed files must match
    registry            source registry, recorded for `application list`
    """
    extracted, root, digest, kept = archives.extract_archive(archive)
    _, manifest_digest = manifest.application_manifest(root)

    if expected_manifest is not None and manifest_digest != expected_manifest:
        raise ValueError(
            f"{archive}: files give digest {manifest.short(manifest_digest)}, "
            f"the index records {manifest.short(expected_manifest)}"
        )

    config = load_application_toml(root / APPLICATION_CONFIG_NAME)
    name = declared_name(root, config, require_declared=True)

    index = load_installed()
    previous = index.get(name)

    index[name] = {
        "version": version,
        "registry": registry,
        "manifest": manifest_digest,
        "digest": digest,
        "root": str(root),
        "extracted": str(extracted),
        "archive": str(kept),
        "installed_at": datetime.now(timezone.utc).isoformat(),
    }
    save_installed(index)

    return name, root, index[name], previous


def verify(name: str) -> tuple[dict, str]:
    """Return (installed record, current digest) for an application."""
    record = load_installed().get(name)

    if record is None:
        raise FileNotFoundError(f"'{name}' is not installed")

    _, digest = manifest.application_manifest(Path(record["root"]))
    return record, digest


def uninstall(name: str) -> dict:
    """Remove an application from the installed index. Return its record.

    Deletes the extracted tree unless another application shares its digest.
    The archive is retained.
    """
    index = load_installed()
    record = index.pop(name, None)

    if record is None:
        raise FileNotFoundError(f"'{name}' is not installed")

    save_installed(index)

    if not any(other["digest"] == record["digest"] for other in index.values()):
        shutil.rmtree(record.get("extracted", record["root"]), ignore_errors=True)

    return record


# ---------------------------------------------------------------------------
# resolution
# ---------------------------------------------------------------------------

def resolve_target(target: str) -> Path:
    """Return the local root of a target.

    target is an installed name, a directory or an archive
    (.tar.gz/.tgz/.marigold). Installed names take precedence over
    directories; use './name' to select a directory.

    Namespaced references ('<namespace>.<name>') are not implemented.
    """
    installed = load_installed().get(target)

    if installed is not None:
        root = Path(installed["root"])
        if not (root / APPLICATION_CONFIG_NAME).exists():
            raise FileNotFoundError(
                f"'{target}' is installed but its files are gone ({root}). "
                f"Reinstall it, or run: marigold application uninstall {target}"
            )
        return root

    path = Path(target)

    if path.is_dir():
        return path.resolve()

    if path.is_file():
        if archives.is_archive(target):
            _, root, _, _ = archives.extract_archive(path.resolve())
            return root
        raise ValueError(
            f"'{target}' is not an application archive "
            f"({', '.join(archives.ARCHIVE_SUFFIXES)})"
        )

    if "." in target and not path.suffix:
        raise NotImplementedError(
            f"'{target}' looks like a namespaced application reference "
            "(<namespace>.<name>), but fetching from remotes isn't "
            "implemented yet. Pass a filesystem path instead."
        )

    raise FileNotFoundError(f"application not found: {target}")
