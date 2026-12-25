#!/usr/bin/env python3
"""Build a Bowtie2 reference index and publish a validated file manifest."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import time


def parse_arguments():
    parser = argparse.ArgumentParser(description="Build and validate a Bowtie2 index.")
    parser.add_argument("--reference", required=True, type=Path)
    parser.add_argument("--index-prefix", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--offrate", type=int)
    return parser.parse_args()


def require_nonempty(path: Path, label: str) -> None:
    if not path.is_file() or path.stat().st_size == 0:
        raise FileNotFoundError(f"{label} is missing or empty: {path}")


def index_files(prefix: Path):
    small = tuple(Path(f"{prefix}.{number}.bt2") for number in (1, 2, 3, 4)) + (
        Path(f"{prefix}.rev.1.bt2"),
        Path(f"{prefix}.rev.2.bt2"),
    )
    large = tuple(Path(f"{prefix}.{number}.bt2l") for number in (1, 2, 3, 4)) + (
        Path(f"{prefix}.rev.1.bt2l"),
        Path(f"{prefix}.rev.2.bt2l"),
    )
    for candidates in (small, large):
        if all(path.is_file() and path.stat().st_size > 0 for path in candidates):
            return candidates
    missing_small = [str(path) for path in small if not path.is_file() or path.stat().st_size == 0]
    missing_large = [str(path) for path in large if not path.is_file() or path.stat().st_size == 0]
    raise RuntimeError(
        "Bowtie2 did not create a complete .bt2 or .bt2l index. "
        f"Missing small-index files: {missing_small}; missing large-index files: {missing_large}"
    )


def write_manifest(path: Path, reference: Path, prefix: Path, files, elapsed: float) -> None:
    content = {
        "status": "completed",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "reference": str(reference.resolve()),
        "index_prefix": str(prefix.resolve()),
        "index_format": files[0].suffix.lstrip("."),
        "index_files": [str(item.resolve()) for item in files],
        "index_file_sizes": {str(item.resolve()): item.stat().st_size for item in files},
        "elapsed_seconds": elapsed,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def main() -> int:
    args = parse_arguments()
    require_nonempty(args.reference, "reference FASTA")
    if args.threads < 1:
        raise ValueError("Bowtie2 index threads must be positive")
    executable = shutil.which("bowtie2-build")
    if executable is None:
        raise RuntimeError("bowtie2-build is unavailable in the Virome-mapping environment")
    args.index_prefix.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "bowtie2-build",
        "--threads",
        str(args.threads),
        str(args.reference),
        str(args.index_prefix),
    ]
    if args.offrate is not None:
        if args.offrate < 0:
            raise ValueError("Bowtie2 index offrate cannot be negative")
        command[1:1] = ["--offrate", str(args.offrate)]
    print(f"Bowtie2-build executable: {executable}")
    print(f"Reference FASTA: {args.reference}")
    print(f"Reference bytes: {args.reference.stat().st_size}")
    print(f"Index prefix: {args.index_prefix}")
    print(f"Threads: {args.threads}")
    print(f"Index offrate: {args.offrate if args.offrate is not None else 'tool default'}")
    print(f"Command: {shlex.join(command)}")
    started = time.monotonic()
    result = subprocess.run(command, check=False)
    elapsed = time.monotonic() - started
    print(f"bowtie2-build exit code: {result.returncode}")
    print(f"bowtie2-build elapsed seconds: {elapsed:.3f}")
    if result.returncode != 0:
        raise RuntimeError(f"bowtie2-build failed with exit code {result.returncode}")
    files = index_files(args.index_prefix)
    write_manifest(args.manifest, args.reference, args.index_prefix, files, elapsed)
    print(f"Validated index format: {files[0].suffix.lstrip('.')}")
    for path in files:
        print(f"Validated index file: {path} ({path.stat().st_size} bytes)")
    print(f"Index manifest: {args.manifest}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(1)
