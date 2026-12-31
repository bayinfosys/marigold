"""Application archives: write, digest, extract.

An archive is a .tar.gz of an application directory. It contains exactly
the files in the application's manifest (marigold.cli.manifest).

Archives are copied to the cache and extracted there, because containers
mount the extracted tree.
"""

import hashlib
import shutil
import tarfile
import gzip

from pathlib import Path

from marigold.cli import manifest
from marigold.cli.config import APPLICATION_CONFIG_NAME
from marigold.cli.manifest import ARCHIVE_SUFFIXES
from marigold.cli.paths import (
    archives_dir,
    cache_dir_from_system_config,
    ensure_cache_layout,
    extracted_applications_dir,
)

def is_archive(target: str) -> bool:
    return target.endswith(ARCHIVE_SUFFIXES)


def archive_digest(archive: Path) -> str:
    """Return the sha256 of an archive."""
    digest = hashlib.sha256()

    with open(archive, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)

    return digest.hexdigest()


# Fixed timestamp for members and gzip header. SOURCE_DATE_EPOCH is ignored,
# so that builds are identical in every environment.
ARCHIVE_MTIME = 0


def _member_filter(info: tarfile.TarInfo) -> tarfile.TarInfo:
    """Remove owner, timestamp and non-executable mode bits from archive members."""
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    info.mtime = ARCHIVE_MTIME
    info.mode = 0o755 if info.mode & 0o100 else 0o644
    return info


def write_archive(source: Path, archive: Path) -> int:
    """Write an application directory as a .tar.gz. Return the file count.

    Output is deterministic: members are sorted, with fixed owner and time.
    The file list is read before the archive is opened, so the archive can be
    written inside its source directory.
    """
    if not (source / APPLICATION_CONFIG_NAME).exists():
        raise FileNotFoundError(f"no {APPLICATION_CONFIG_NAME} in {source}")

    archive.parent.mkdir(parents=True, exist_ok=True)
    members = manifest.application_files(source)

    with (
        open(archive, "wb") as raw,
        gzip.GzipFile(
            filename="", mode="wb", fileobj=raw,
            compresslevel=9, mtime=ARCHIVE_MTIME,
        ) as gz,
        tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar,
    ):
        for path in members:
            tar.add(
                path,
                arcname=path.relative_to(source).as_posix(),
                recursive=False,
                filter=_member_filter,
            )

    expected = manifest.manifest_text(source)
    written = archive_manifest(archive)

    if written != expected:
        archive.unlink()
        raise ValueError(
            f"{archive}: the archive's files differ from {source}'s manifest; "
            "the archive was removed"
        )

    return len(members)


def archive_manifest(archive: Path) -> str:
    """Return the manifest of an archive without extracting it.

    Follows the rules of manifest_text(). A single top-level directory is
    treated as the root.
    """
    with tarfile.open(archive) as tar:
        files = [member for member in tar.getmembers() if member.isfile()]
        names = [member.name for member in files]

        prefix = ""
        if APPLICATION_CONFIG_NAME not in names:
            tops = {name.split("/", 1)[0] for name in names}
            if len(tops) == 1:
                prefix = tops.pop() + "/"

        lines = []

        for member in files:
            path = member.name.removeprefix(prefix)
            content = tar.extractfile(member)
            digest = hashlib.sha256()
            for chunk in iter(lambda: content.read(1 << 20), b""):
                digest.update(chunk)
            mode = manifest.file_mode(bool(member.mode & 0o100))
            lines.append((path.encode("utf-8"), manifest.format_line(mode, digest.hexdigest(), path)))

    return "".join(line for _, line in sorted(lines))


def extract_to(archive: Path, target: Path) -> Path:
    """Extract an archive into target. Return the application root."""
    with tarfile.open(archive) as tar:
        tar.extractall(target, filter="data")

    return application_root(target)


def application_root(extracted: Path) -> Path:
    """Return the application root in an extracted archive.

    Accepts files at the top level, or in a single top-level directory.
    """
    if (extracted / APPLICATION_CONFIG_NAME).exists():
        return extracted

    children = [c for c in extracted.iterdir() if not c.name.startswith(".")]

    if len(children) == 1 and children[0].is_dir():
        if (children[0] / APPLICATION_CONFIG_NAME).exists():
            return children[0]

    raise ValueError(
        f"no {APPLICATION_CONFIG_NAME} at the root of the extracted "
        f"application ({extracted})"
    )


def extract_archive(archive: Path) -> tuple[Path, Path, str, Path]:
    """Copy an archive into the cache and extract it.

    Returns (extraction directory, application root, digest, cached
    archive). Paths are content-addressed, so each archive is extracted
    once. The cache location is read from marigold-host.toml.
    """
    cache_dir = cache_dir_from_system_config()
    ensure_cache_layout(cache_dir)

    digest = archive_digest(archive)

    kept = archives_dir(cache_dir) / f"{digest}.tar.gz"
    if not kept.exists():
        shutil.copy2(archive, kept)

    target = extracted_applications_dir(cache_dir) / digest[:16]

    if target.exists():
        return target, application_root(target), digest, kept

    staging = target.with_name(f"{target.name}.partial")
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)

    try:
        with tarfile.open(kept) as tar:
            # filter="data" rejects absolute paths, parent traversal, external
            # links, devices and setuid bits.
            tar.extractall(staging, filter="data")
        staging.rename(target)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise

    return target, application_root(target), digest, kept
