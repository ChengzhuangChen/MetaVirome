#!/usr/bin/env python3
"""Small, dependency-free helpers for database installation and provenance."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
import zipfile


def checksum(path: Path, algorithm: str = "sha256") -> str:
    digest = hashlib.new(algorithm)
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def file_digests(path: Path, *, md5: bool = False, blob: bool = False) -> dict:
    """Compute requested hashes in one pass, including very large archives."""
    hashes = {"sha256": hashlib.sha256()}
    if md5:
        hashes["md5"] = hashlib.md5()
    if blob:
        hashes["git_blob"] = hashlib.sha1(f"blob {path.stat().st_size}\0".encode())
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            for digest in hashes.values():
                digest.update(block)
    return {name: digest.hexdigest() for name, digest in hashes.items()}


def git_blob_hash(path: Path) -> str:
    return file_digests(path, blob=True)["git_blob"]


def download_file(url: str, path: Path, *, blob: str = "", md5: str = "", sha256: str = "") -> dict:
    """Download once, resume partials and validate complete cache before reuse."""
    for name, expected, length in (("Git blob", blob, 40), ("MD5", md5, 32), ("SHA256", sha256, 64)):
        if expected and not re.fullmatch(rf"[0-9a-fA-F]{{{length}}}", expected):
            raise ValueError(f"Malformed expected {name} checksum")
    expected_hashes = {name: value.lower() for name, value in (("git_blob", blob), ("md5", md5), ("sha256", sha256)) if value}
    recovered_hashes = None
    path.parent.mkdir(parents=True, exist_ok=True)
    sidecar = path.with_name(path.name + ".download.json")
    previous = None
    cached = path.exists()
    if cached:
        if sidecar.is_file():
            previous = json.loads(sidecar.read_text(encoding="utf-8"))
            if previous.get("url") != url:
                raise ValueError(f"Cached URL or checksum changed: {path}")
        else:
            legacy = path.with_name(path.name + ".source")
            if not legacy.is_file() or legacy.read_text(encoding="utf-8").strip() != url:
                raise ValueError(f"Untracked cached file; retain or move it before retrying: {path}")
            print(f"[WARNING] Adopting legacy URL-only cache after checksum validation: {path}", flush=True)
        candidate = path
    else:
        candidate = path.with_name(path.name + ".part")
        origins = [candidate.with_name(candidate.name + suffix) for suffix in (".source", ".url")]
        known_origins = [item for item in origins if item.is_file()]
        if any(item.read_text(encoding="utf-8").strip() != url for item in known_origins):
            raise ValueError(f"Partial download belongs to another URL: {candidate}")
        if candidate.exists() and not known_origins:
            raise ValueError(f"Partial download has no source record: {candidate}")
        origins[0].write_text(url + "\n", encoding="utf-8")
        if shutil.which("curl"):
            command = ["curl", "--fail", "--location", "--retry", "5", "--connect-timeout", "30",
                       "--continue-at", "-", "--output", str(candidate), url]
        elif shutil.which("wget"):
            command = ["wget", "--continue", "--tries=5", "--timeout=60", "--output-document", str(candidate), url]
        else:
            raise FileNotFoundError("curl or wget is required")
        print(f"[DOWNLOAD] {url}", flush=True)
        try:
            subprocess.run(command, check=True)
        except subprocess.CalledProcessError as error:
            # A complete .part may receive HTTP 416 when a server rejects resuming at EOF.
            resumable_error = error.returncode in ((22, 33) if command[0] == "curl" else (8,))
            if not resumable_error or not expected_hashes or not candidate.is_file() or not candidate.stat().st_size:
                raise
            recovered_hashes = file_digests(candidate, md5=bool(md5), blob=bool(blob))
            if any(recovered_hashes[name] != expected for name, expected in expected_hashes.items()):
                raise
            print(f"[RECOVERED] Transfer failed, but the complete partial file matches every trusted checksum: {candidate}", flush=True)
    if not candidate.is_file() or not candidate.stat().st_size:
        raise ValueError(f"Empty download: {url}")
    if recovered_hashes is None:
        print(f"[CHECKSUM] Reading {candidate.stat().st_size} bytes: {candidate}", flush=True)
    hashes = recovered_hashes if recovered_hashes is not None else file_digests(candidate, md5=bool(md5), blob=bool(blob))
    if previous and previous.get("sha256") != hashes["sha256"]:
        raise ValueError(f"Cached URL or checksum changed: {path}")
    for name, expected in (("git_blob", blob), ("md5", md5), ("sha256", sha256)):
        if expected and hashes[name] != expected.lower():
            label = "Pinned Git blob" if name == "git_blob" else name.upper()
            raise ValueError(f"{label} checksum mismatch: {candidate}")
    if cached and previous:
        print(f"[CACHE] Validated {path}", flush=True)
        return previous
    record = {"url": url, **hashes, "bytes": candidate.stat().st_size,
              "downloaded_at": datetime.now(timezone.utc).isoformat(),
              "trusted_checksum_supplied": bool(blob or md5 or sha256)}
    temporary = sidecar.with_name(sidecar.name + ".tmp")
    temporary.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    temporary.replace(sidecar)
    if not cached:
        candidate.replace(path)
    print(f"[DOWNLOAD_VALIDATED] {path}; sha256={hashes['sha256']}", flush=True)
    return record


def safe_destination(root: Path, name: str) -> Path:
    relative = PurePosixPath(name)
    if "\\" in name or relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"Unsafe archive member: {name}")
    target = root.joinpath(*relative.parts)
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Archive member leaves extraction directory: {name}")
    return target


def extract_archive(archive: Path, destination: Path) -> None:
    """Stream regular files; reject traversal and devices, defer internal TAR links."""
    destination.mkdir(parents=True, exist_ok=True)
    if any(destination.iterdir()):
        raise ValueError(f"Extraction directory must be empty: {destination}")
    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as handle:
            for item in handle.infolist():
                target = safe_destination(destination, item.filename)
                mode = (item.external_attr >> 16) & 0o170000
                if mode not in (0, 0o100000, 0o040000):
                    raise ValueError(f"Unsupported ZIP member: {item.filename}")
                if item.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with handle.open(item) as source, target.open("xb") as output:
                        shutil.copyfileobj(source, output, 8 * 1024 * 1024)
    else:
        links = []
        with tarfile.open(archive, mode="r|*") as handle:
            for item in handle:
                target = safe_destination(destination, item.name)
                if item.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                elif item.isfile():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with handle.extractfile(item) as source, target.open("xb") as output:
                        shutil.copyfileobj(source, output, 8 * 1024 * 1024)
                elif item.issym() or item.islnk():
                    links.append((target, item.linkname, item.issym()))
                else:
                    raise ValueError(f"Unsupported TAR member: {item.name}")
        for target, name, symbolic in links:
            if not target.resolve().is_relative_to(destination.resolve()):
                raise ValueError(f"Archive link destination leaves extraction directory: {target}")
            if PurePosixPath(name).is_absolute() or "\\" in name:
                raise ValueError(f"Unsafe archive link: {name}")
            link_target = (target.parent if symbolic else destination).joinpath(name)
            if not link_target.resolve().is_relative_to(destination.resolve()):
                raise ValueError(f"Archive link leaves extraction directory: {name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            if symbolic:
                target.symlink_to(name)
            else:
                if not link_target.is_file():
                    raise ValueError(f"Unresolved archive hard link: {name}")
                os.link(link_target, target)


def write_state(path: Path, key: str, status: str, log: str) -> None:
    previous = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    if status == "running":
        previous = {"started_at": datetime.now(timezone.utc).isoformat()}
    previous.update(database=key, status=status, log=log,
                    updated_at=datetime.now(timezone.utc).isoformat())
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(previous, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    extract = commands.add_parser("extract")
    extract.add_argument("archive", type=Path)
    extract.add_argument("destination", type=Path)
    verify = commands.add_parser("checksum")
    verify.add_argument("archive", type=Path)
    verify.add_argument("expected")
    verify.add_argument("--algorithm", choices=("sha256", "md5"), default="sha256")
    state = commands.add_parser("state")
    state.add_argument("path", type=Path)
    state.add_argument("key")
    state.add_argument("status")
    state.add_argument("log")
    download = commands.add_parser("download")
    download.add_argument("url")
    download.add_argument("path", type=Path)
    download.add_argument("--md5", default="")
    download.add_argument("--sha256", default="")
    args = parser.parse_args()
    if args.command == "extract":
        extract_archive(args.archive, args.destination)
    elif args.command == "checksum":
        length = 64 if args.algorithm == "sha256" else 32
        if not re.fullmatch(rf"[0-9a-fA-F]{{{length}}}", args.expected):
            raise ValueError("Malformed expected checksum")
        actual = checksum(args.archive, args.algorithm)
        if actual != args.expected.lower():
            raise ValueError(f"{args.algorithm} mismatch for {args.archive}: {actual}")
        print(f"Verified {args.algorithm}: {actual}  {args.archive}")
    elif args.command == "download":
        download_file(args.url, args.path, md5=args.md5, sha256=args.sha256)
    else:
        write_state(args.path, args.key, args.status, args.log)


if __name__ == "__main__":
    main()
