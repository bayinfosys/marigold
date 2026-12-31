"""Model cache on disk: names, sizes and revisions.

Reads the Hugging Face cache layout. Standard library only.

    models--<org>--<name>/
        blobs/                  model files
        snapshots/<revision>/   links to blobs/
        refs/main               current revision
    blobs/<xx>/<sha256>         shared store of recent huggingface_hub
                                versions, linked from a model's blobs/

Sizes follow links and count each file once. GB is 1e9 bytes.
"""
import os
import stat as _stat

from pathlib import Path

GB = 1e9

_PREFIX = "models--"


def model_dir_name(model_name: str) -> str:
    """'org/name' -> 'models--org--name'."""
    return _PREFIX + model_name.replace("/", "--")


def model_name_from_dir(dirname: str) -> str | None:
    """'models--org--name' -> 'org/name'; None for anything else."""
    if not dirname.startswith(_PREFIX):
        return None

    name = dirname[len(_PREFIX):].replace("--", "/")
    return name if "/" in name else None


def cached_models(models_dir: Path) -> dict[str, Path]:
    """Return {model name: directory} for every cached model."""
    if not models_dir.is_dir():
        return {}

    found = {}

    for entry in sorted(models_dir.iterdir()):
        name = model_name_from_dir(entry.name)
        if name and entry.is_dir():
            found[name] = entry

    return found


def files_bytes(path: Path, seen: set | None = None) -> int:
    """Return the size in bytes of the files under path, following links.

    Each file is counted once, by (st_dev, st_ino). Pass the same seen set to
    several calls to count shared files once.
    """
    seen = set() if seen is None else seen
    total = 0

    for dirpath, _, filenames in os.walk(path):
        for filename in filenames:
            try:
                st = os.stat(Path(dirpath) / filename)
            except OSError:
                continue  # a dangling link

            if not _stat.S_ISREG(st.st_mode):
                continue

            key = (st.st_dev, st.st_ino)
            if key in seen:
                continue

            seen.add(key)
            total += st.st_size

    return total


def model_bytes(model_name: str, models_dir: Path, seen: set | None = None) -> int:
    """Return the size of a model in bytes. 0 if not cached."""
    path = models_dir / model_dir_name(model_name)
    return files_bytes(path, seen) if path.is_dir() else 0


def model_revision(model_name: str, models_dir: Path) -> str | None:
    """Return the revision in refs/main, or None."""
    ref = models_dir / model_dir_name(model_name) / "refs" / "main"

    try:
        return ref.read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def model_files(model_name: str, models_dir: Path) -> int:
    """Return the files of the current snapshot."""
    revision = model_revision(model_name, models_dir)

    if revision is None:
        return 0

    snapshot = models_dir / model_dir_name(model_name) / "snapshots" / revision
    return sum(len(files) for _, _, files in os.walk(snapshot))
