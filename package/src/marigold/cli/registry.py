"""Static registry build.

Output:

    protocol   marigold-applications.json
               applications/<name>-<version>.tar.gz
    catalogue  applications/<name>/index.md and models.md
               _data/marigold.json
               site template: _config.yml, _layouts/, assets/, front
               page, llms.txt and sitemap.xml

Installers read the protocol only. The catalogue is Jekyll source,
rendered to _site/ with copies of the protocol files. Absolute URLs use
Jekyll's site.url and site.baseurl.

The default site template is cli/site. Files in an optional template
directory replace or extend it.

Every <root>/<name>/marigold.toml is published under one version, the
registry's tag. Registry identity is read from marigold-registry.toml.
All other data is derived from the archives, after writing and
extracting each one. Builds are reproducible and independent of previous
output.
"""

import json
import os
import shutil
import tempfile

from importlib.resources import files
from pathlib import Path

from packaging.version import Version

from marigold.cli import applications, archives, manifest
from marigold.cli.application_config import ApplicationConfig
from marigold.cli.config import (
    APPLICATION_CONFIG_NAME,
    load_application_config,
    load_application_toml,
    marigold_version,
)

PROTOCOL = 1
INDEX_NAME = "marigold-applications.json"
APPLICATIONS_SUBDIR = "applications"
README_NAME = "README.md"
HUGGINGFACE_URL = "https://huggingface.co/"
PROJECT_URL = "https://marigold.run"
PROJECT_REPOSITORY = "https://github.com/bayinfosys/marigold"
DATA_PATH = "_data/marigold.json"


# Marks a directory as build output. Only marked directories are cleared.
# Jekyll ignores dotfiles.
MARKER = ".marigold-registry"

# The default site template, shipped as package data.
DEFAULT_SITE = files("marigold.cli").joinpath("site")

# Generated paths. A site template must not contain them. _pages.yml is
# written by the Pages workflow.
GENERATED_PATHS = (INDEX_NAME, APPLICATIONS_SUBDIR, DATA_PATH, MARKER, "_pages.yml")

# Either file in a template replaces the default front page.
FRONT_PAGES = ("index.html", "index.md")

# Commands displayed on pages. Placeholders: %registry%, %name%, %archive%,
# %archive_name%. Braces are avoided because Liquid would parse them.
INSTALL_STEPS = [
    "marigold registry add %registry%",
    "marigold application install %name%",
]

def _source_url(version: str) -> str:
    """Return the marigold source URL: the release tag, or the repository for development builds."""
    parsed = Version(version)

    if parsed.is_devrelease or parsed.local:
        return PROJECT_REPOSITORY

    return f"{PROJECT_REPOSITORY}/tree/v{parsed}"

# ---------------------------------------------------------------------------
# discovery of applications
# ---------------------------------------------------------------------------

def discover(root: Path, out: Path) -> list[Path]:
    """Return the application directories under root, sorted.

    Matches <root>/<name>/marigold.toml. Hidden directories and the output
    directory are skipped. A marigold.toml at another depth is an error.
    """
    root = root.resolve()
    out = out.resolve()

    if not root.is_dir():
        raise FileNotFoundError(f"not a directory: {root}")

    def skipped(directory: Path) -> bool:
        return directory.name.startswith(".") or directory.resolve() == out

    found = sorted(
        path.parent
        for path in root.glob(f"*/{APPLICATION_CONFIG_NAME}")
        if not skipped(path.parent)
    )

    for dirpath, dirnames, filenames in os.walk(root):
        current = Path(dirpath)
        dirnames[:] = [d for d in dirnames if not skipped(current / d)]

        depth = len(current.relative_to(root).parts)
        # Depth 0 is the registry root, which must not be an application.
        if APPLICATION_CONFIG_NAME in filenames and depth != 1:
            raise ValueError(
                f"{current / APPLICATION_CONFIG_NAME}: applications sit one "
                f"level below the registry root, as <root>/<name>/"
                f"{APPLICATION_CONFIG_NAME}; move it or remove it"
            )

    return found


# ---------------------------------------------------------------------------
# build
# ---------------------------------------------------------------------------

def build(
    root: Path,
    out: Path,
    *,
    version: str,
    title: str,
    description: str,
    urls: dict[str, str] | None = None,
    front_page: Path | None = None,
    site: Path | None = None,
) -> tuple[dict, list[str]]:
    """Build the registry under root into out. Return (index, warnings).

    version       registry tag, applied to every application
    title, description, urls
                  registry identity, from marigold-registry.toml
    front_page    Markdown shown above the usage section
    site          template directory laid over the default

    The index is written last, so a failed build is not a usable registry.
    """
    out = out.resolve()
    sources = discover(root, out)

    if not sources:
        raise FileNotFoundError(f"no {APPLICATION_CONFIG_NAME} found under {root.resolve()}")

    identities = _identities(sources)
    Version(version)  # raises InvalidVersion for a tag that is not a version

    _prepare_output(out)
    _write_template(out, site)

    index: dict = {"protocol": PROTOCOL, "applications": {}}
    model_counts: dict[str, int] = {}
    links: dict[str, dict[str, str]] = {}
    warnings: list[str] = []

    for name, source in sorted(identities.items()):
        archive, _, _ = applications.build_archive(source, out / APPLICATIONS_SUBDIR, version)
        contents = _read_archive(archive)
        entry = _entry(archive, out=out, config=contents["config"], digest=contents["digest"])

        index["applications"][name] = {"versions": {version: entry}}
        model_counts[name] = len(contents["models"])
        links[name] = contents["config"].application.urls

        if contents["readme"] is None:
            warnings.append(f"{name}: no {README_NAME}; its catalogue page shows the description only")
        if not entry["description"]:
            warnings.append(f"{name}: no [application].description")

        _write_application_pages(
            out,
            name=name,
            version=version,
            entry=entry,
            contents=contents,
        )

    front_text = front_page.read_text(encoding="utf-8") if front_page else None

    _check_consistency(out, index)
    _write_data(
        out,
        index=index,
        model_counts=model_counts,
        links=links,
        title=title,
        description=description,
        urls=urls or {},
        front_page=front_text,
    )
    _write_index(out, index)

    return index, warnings


def _identities(sources: list[Path]) -> dict[str, Path]:
    """Return {name: source}. Raise on a missing or duplicate name."""
    found: dict[str, Path] = {}

    for source in sources:
        config = load_application_toml(source / APPLICATION_CONFIG_NAME)
        name = applications.declared_name(source, config, require_declared=True)

        if name in found:
            raise ValueError(f"'{name}' is declared by both {found[name]} and {source}")

        found[name] = source

    return found


def _prepare_output(out: Path) -> None:
    """Create the output directory, or clear a previous build."""
    if out.exists() and any(out.iterdir()):
        if not (out / MARKER).is_file():
            raise ValueError(
                f"{out} is not empty and was not written by a registry "
                "build; choose an empty directory"
            )

        for child in out.iterdir():
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()

    (out / APPLICATIONS_SUBDIR).mkdir(parents=True)
    (out / MARKER).write_text(
        "Written by marigold registry build. The next build clears this directory.\n",
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# site template
# ---------------------------------------------------------------------------

def _copy_tree(source, target: Path) -> None:
    """Copy a tree from a Path or Traversable. Skips dotfiles and Jekyll output."""
    target.mkdir(parents=True, exist_ok=True)

    for child in sorted(source.iterdir(), key=lambda c: c.name):
        if child.name.startswith(".") or child.name == "_site":
            continue

        destination = target / child.name

        if child.is_dir():
            _copy_tree(child, destination)
        else:
            destination.write_bytes(child.read_bytes())


def _write_template(out: Path, site: Path | None) -> None:
    """Write the default site template, then the overriding template."""
    _copy_tree(DEFAULT_SITE, out)

    if site is None:
        return

    site = site.resolve()

    if not site.is_dir():
        raise FileNotFoundError(f"site template not found: {site}")

    clashes = [path for path in GENERATED_PATHS if (site / path).exists()]

    if clashes:
        raise ValueError(
            f"{site} contains paths the registry build writes: {', '.join(clashes)}"
        )

    if any((site / name).exists() for name in FRONT_PAGES):
        for name in FRONT_PAGES:
            (out / name).unlink(missing_ok=True)

    _copy_tree(site, out)


# ---------------------------------------------------------------------------
# archives and the index
# ---------------------------------------------------------------------------

def _read_archive(archive: Path) -> dict:
    """Read index and catalogue data from an archive.

    Returns config, README, parsed models, models.yaml text and manifest
    digest, from the extracted archive.
    """
    with tempfile.TemporaryDirectory() as tmp:
        root = archives.extract_to(archive, Path(tmp))
        config_path = root / APPLICATION_CONFIG_NAME

        config = load_application_config(config_path)
        models = applications.application_models(root, load_application_toml(config_path))
        model_files = {
            name: (root / name).read_text(encoding="utf-8")
            for name in config.application.models_yaml
        }

        readme_path = root / README_NAME
        readme = readme_path.read_text(encoding="utf-8") if readme_path.is_file() else None

        _, digest = manifest.application_manifest(root)

    return {
        "config": config,
        "models": models,
        "model_files": model_files,
        "readme": readme,
        "digest": digest,
    }


def _entry(archive: Path, *, out: Path, config: ApplicationConfig, digest: str) -> dict:
    """Return the index entry of an archive.

    sha256   checksum of the archive, verified before extraction
    digest   manifest digest of the files, verified after extraction
    """
    return {
        "archive": archive.relative_to(out).as_posix(),
        "sha256": archives.archive_digest(archive),
        "digest": digest,
        "description": config.application.description or "",
        "requires": config.application.requires,
    }


def _versions(application: dict) -> list[tuple[str, dict]]:
    """Return an application's versions in PEP 440 order."""
    return sorted(application["versions"].items(), key=lambda item: Version(item[0]))


def _check_consistency(out: Path, index: dict) -> None:
    """Verify that every indexed archive exists and matches its checksum."""
    for name, application in index["applications"].items():
        for version, entry in application["versions"].items():
            path = out / entry["archive"]

            if not path.is_file():
                raise ValueError(f"{name} {version}: {path} is missing")

            if archives.archive_digest(path) != entry["sha256"]:
                raise ValueError(f"{name} {version}: {path} does not match its digest")


def _write_index(out: Path, index: dict) -> None:
    text = json.dumps(index, indent=2) + "\n"
    (out / INDEX_NAME).write_text(text, encoding="utf-8")


# ---------------------------------------------------------------------------
# catalogue pages and data
# ---------------------------------------------------------------------------

def _front_matter(fields: dict) -> str:
    """Return YAML front matter. Values are encoded as JSON, which is valid YAML."""
    lines = ["---"]
    lines += [f"{key}: {json.dumps(value)}" for key, value in fields.items()]
    lines += ["---", ""]
    return "\n".join(lines)


def _raw(text: str) -> str:
    """Escape content from Liquid evaluation."""
    return "{% raw %}\n" + text + "\n{% endraw %}\n"


def _cell(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _without_title(readme: str) -> str:
    """Remove a leading level-1 heading. The page layout prints the title."""
    lines = readme.splitlines()

    for i, line in enumerate(lines):
        if not line.strip():
            continue
        if line.startswith("# "):
            return "\n".join(lines[:i] + lines[i + 1:])
        break

    return readme


def _value(field) -> str:
    """Return an enum's value, or the field as a string."""
    return str(getattr(field, "value", field) or "")


def _models_markdown(models: list, model_files: dict[str, str]) -> str:
    """Return the models page body: model table and models.yaml text."""
    rows = [
        "| Model | Type | Provider | Input | Output |",
        "|---|---|---|---|---|",
    ]

    for item in models:
        provider = _value(item.provider)
        name = _cell(item.name)

        if provider == "huggingface":
            name = f"[{name}]({HUGGINGFACE_URL}{item.name})"

        rows.append(
            f"| {name} | {_value(item.type)} | {provider} "
            f"| {_value(getattr(item, 'input', ''))} "
            f"| {_value(getattr(item, 'output', ''))} |"
        )

    sections = ["\n".join(rows)]

    for filename, text in model_files.items():
        sections.append(f"## {filename}\n\n```yaml\n{text.rstrip()}\n```")

    return "\n\n".join(sections) + "\n"


def _write_application_pages(
    out: Path,
    *,
    name: str,
    version: str,
    entry: dict,
    contents: dict,
) -> None:
    """Write applications/<name>/index.md and models.md.

    The name is stored as 'application', since 'name' is reserved by Jekyll.
    'root' is the relative path to the registry root.
    """
    directory = out / APPLICATIONS_SUBDIR / name
    directory.mkdir()

    archive_name = Path(entry["archive"]).name

    common = {
        "root": "../../",
        "application": name,
        "version": version,
        "description": entry["description"],
        "archive": f"../{archive_name}",
        "archive_name": archive_name,
        "archive_path": entry["archive"],
        "sha256": entry["sha256"],
        "digest": entry["digest"],
        "requires": entry["requires"],
        "model_count": len(contents["models"]),
        "urls": contents["config"].application.urls,
    }

    readme = contents["readme"]
    body = _without_title(readme) if readme is not None else entry["description"]

    (directory / "index.md").write_text(
        _front_matter({"layout": "application", "title": name, **common}) + _raw(body),
        encoding="utf-8",
    )

    (directory / "models.md").write_text(
        _front_matter({"layout": "models", "title": f"{name} models", **common})
        + _raw(_models_markdown(contents["models"], contents["model_files"])),
        encoding="utf-8",
    )


def _write_data(
    out: Path,
    *,
    index: dict,
    model_counts: dict[str, int],
    links: dict[str, dict[str, str]],
    title: str,
    description: str,
    urls: dict[str, str],
    front_page: str | None,
) -> None:
    """Write _data/marigold.json, available to templates as site.data.marigold."""
    listing = []

    for name, application in sorted(index["applications"].items()):
        for version, entry in _versions(application):
            listing.append({
                "name": name,
                "version": version,
                "description": entry["description"],
                "page": f"{APPLICATIONS_SUBDIR}/{name}/",
                "archive": entry["archive"],
                "sha256": entry["sha256"],
                "digest": entry["digest"],
                "requires": entry["requires"],
                "model_count": model_counts.get(name, 0),
                "urls": links.get(name, {}),
            })

    data = {
        "title": title,
        "description": description,
        "urls": urls,
        "version": marigold_version(),
        "source_url": _source_url(marigold_version()),
        "index": INDEX_NAME,
        "front_page": front_page,
        "install_steps": INSTALL_STEPS,
        "applications": listing,
        "project_url": PROJECT_URL,
    }

    path = out / DATA_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
