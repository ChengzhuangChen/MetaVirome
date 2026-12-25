"""Build lightweight, deterministic fingerprints for reproducible resumes."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Dict, Mapping, Optional

from .. import __version__


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_fingerprint(path: Path, *, hash_content: bool = True) -> Dict[str, object]:
    """Fingerprint one file without failing when the path is absent."""
    path = path.resolve()
    record: Dict[str, object] = {"path": str(path), "exists": path.is_file()}
    if not path.is_file():
        return record
    stat = path.stat()
    record.update(
        {
            "size_bytes": stat.st_size,
            "modified_time_ns": stat.st_mtime_ns,
        }
    )
    if hash_content:
        record["sha256"] = _sha256_file(path)
    return record


def directory_fingerprint(
    path: Path,
    *,
    hash_file_contents: bool = False,
) -> Dict[str, object]:
    """Fingerprint a directory tree using stable file metadata.

    Large databases are represented by a digest of relative file paths, sizes,
    and modification times. Small trees such as Conda package metadata and
    bundled model directories may additionally hash every file's contents.
    """
    path = path.resolve()
    record: Dict[str, object] = {"path": str(path), "exists": path.is_dir()}
    if not path.is_dir():
        return record

    digest = hashlib.sha256()
    file_count = 0
    total_bytes = 0
    latest_modified_time_ns = 0
    for item in sorted(
        (candidate for candidate in path.rglob("*") if candidate.is_file()),
        key=lambda candidate: candidate.relative_to(path).as_posix(),
    ):
        relative = item.relative_to(path).as_posix()
        stat = item.stat()
        file_count += 1
        total_bytes += stat.st_size
        latest_modified_time_ns = max(latest_modified_time_ns, stat.st_mtime_ns)
        digest.update(relative.encode("utf-8", errors="surrogateescape"))
        digest.update(b"\0")
        digest.update(str(stat.st_size).encode("ascii"))
        digest.update(b"\0")
        digest.update(str(stat.st_mtime_ns).encode("ascii"))
        digest.update(b"\0")
        if hash_file_contents:
            digest.update(_sha256_file(item).encode("ascii"))
            digest.update(b"\0")

    record.update(
        {
            "file_count": file_count,
            "total_bytes": total_bytes,
            "latest_modified_time_ns": latest_modified_time_ns,
            "inventory_sha256": digest.hexdigest(),
            "content_hashed": hash_file_contents,
        }
    )
    return record


def conda_environment_fingerprint(path: Path) -> Dict[str, object]:
    """Fingerprint exact Conda package records without scanning the whole env."""
    path = path.resolve()
    return {
        "path": str(path),
        "exists": path.is_dir(),
        "conda_meta": directory_fingerprint(
            path / "conda-meta", hash_file_contents=True
        ),
    }


def provenance_record(
    *,
    databases: Optional[Mapping[str, Path]] = None,
    environments: Optional[Mapping[str, Path]] = None,
    model_files: Optional[Mapping[str, Path]] = None,
) -> Dict[str, object]:
    """Return the resource record embedded in a module run configuration."""
    databases = databases or {}
    environments = environments or {}
    model_files = model_files or {}
    return {
        "metavirome_version": __version__,
        "databases": {
            name: directory_fingerprint(path)
            for name, path in sorted(databases.items())
        },
        "conda_environments": {
            name: conda_environment_fingerprint(path)
            for name, path in sorted(environments.items())
        },
        "model_files": {
            name: file_fingerprint(path)
            for name, path in sorted(model_files.items())
        },
    }
