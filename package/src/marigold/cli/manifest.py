r"""Application manifests.

A manifest lists every file of an application, one line each, sorted by
the bytes of the path:

    <mode> <sha256>  <path>

    100644 91de...4c  marigold.toml
    100755 a07b...12  run.sh

mode     git mode: 100755 if executable by the owner, otherwise 100644
sha256   checksum of the file, without line-ending conversion
path     relative to the application root, '/'-separated, UTF-8

Each line ends with a newline. The application digest is the sha256 of
the manifest text. The digest is stored in the registry index; the
manifest is always computed from the files.

Includes every regular file, hidden files included, except the names and
suffixes below. Symbolic links, and paths containing a newline or tab,
are errors.

Equivalent shell commands, run in the application root
(docs/manifests.md lists the exclusions):

    find . <exclusions> -type f -print | sed 's#^\./##' | LC_ALL=C sort |
    while IFS= read -r f; do
        mode=100644; [ -n "$(find "$f" -perm -u=x)" ] && mode=100755
        printf '%s %s  %s\n' "$mode" "$(sha256sum < "$f" | cut -d' ' -f1)" "$f"
    done > ../app.manifest
    sha256sum ../app.manifest                    # the digest
    cut -d' ' -f2- ../app.manifest | sha256sum -c   # check every file
"""

import hashlib
import os

from pathlib import Path

ARCHIVE_SUFFIXES = (".tar.gz", ".tgz", ".marigold")

# Path components excluded from archives and manifests.
EXCLUDED_NAMES = frozenset({
    ".git", ".hg", ".svn", "__pycache__", ".venv", "venv", "node_modules",
    ".mypy_cache", ".pytest_cache", ".ruff_cache", ".DS_Store", "dist", "build",
    ".env",
})
EXCLUDED_SUFFIXES = (".pyc", ".pyo") + ARCHIVE_SUFFIXES

MODE_FILE = "100644"
MODE_EXECUTABLE = "100755"

SHORT = 12


def short(digest: str) -> str:
    """Return the first 12 hex characters of a digest, for display."""
    return digest[:SHORT]


def _excluded(name: str) -> bool:
    return name in EXCLUDED_NAMES or name.endswith(EXCLUDED_SUFFIXES)


def application_files(root: Path) -> list[Path]:
    """Return the application's files, sorted by path bytes."""
    root = root.resolve()
    found: list[tuple[bytes, Path]] = []

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current = Path(dirpath)
        kept = []

        for name in dirnames:
            path = current / name
            if _excluded(name):
                continue
            if path.is_symlink():
                raise ValueError(f"{path}: symbolic links are not allowed in an application")
            kept.append(name)

        dirnames[:] = kept

        for name in filenames:
            path = current / name
            if _excluded(name):
                continue
            if path.is_symlink():
                raise ValueError(f"{path}: symbolic links are not allowed in an application")
            if not path.is_file():
                continue

            relative = path.relative_to(root).as_posix()
            if "\n" in relative or "\t" in relative:
                raise ValueError(f"{relative!r}: a path may not hold a newline or a tab")

            found.append((relative.encode("utf-8"), path))

    return [path for _, path in sorted(found)]


def file_mode(executable: bool) -> str:
    return MODE_EXECUTABLE if executable else MODE_FILE


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()

    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)

    return digest.hexdigest()


def format_line(mode: str, sha256: str, path: str) -> str:
    return f"{mode} {sha256}  {path}\n"


def manifest_text(root: Path) -> str:
    """Return the manifest of an application directory."""
    root = root.resolve()
    lines = []

    for path in application_files(root):
        executable = bool(path.stat().st_mode & 0o100)
        lines.append(format_line(file_mode(executable), file_sha256(path), path.relative_to(root).as_posix()))

    return "".join(lines)


def text_digest(text: str) -> str:
    """Return the sha256 of a manifest's text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def application_manifest(root: Path) -> tuple[str, str]:
    """Return (manifest text, digest) of an application directory."""
    text = manifest_text(root)
    return text, text_digest(text)


def parse(text: str) -> dict[str, tuple[str, str]]:
    """Parse a manifest. Return {path: (mode, sha256)}."""
    entries = {}

    for line in text.splitlines():
        mode, sha256, path = line.split(" ", 2)
        entries[path.removeprefix(" ")] = (mode, sha256)

    return entries


def compare(old: str, new: str) -> dict[str, list[str]]:
    """Return the paths added, removed and changed between two manifests."""
    a, b = parse(old), parse(new)

    return {
        "added": sorted(set(b) - set(a)),
        "removed": sorted(set(a) - set(b)),
        "changed": sorted(path for path in set(a) & set(b) if a[path] != b[path]),
    }
