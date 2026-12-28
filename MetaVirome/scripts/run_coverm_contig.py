#!/usr/bin/env python3
"""Calculate validated per-contig abundance from coordinate-sorted BAM files."""

import argparse
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import time


def parse_arguments():
    parser = argparse.ArgumentParser(description="Run CoverM contig on sorted BAM files.")
    parser.add_argument("--bam-files", nargs="+", required=True, type=Path)
    parser.add_argument("--methods", nargs="+", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--output-format", choices=("dense", "sparse"), default="dense")
    parser.add_argument("--min-read-aligned-length", type=int)
    parser.add_argument("--min-mapq", type=int)
    parser.add_argument("--min-read-percent-identity", type=float)
    parser.add_argument("--min-read-aligned-percent", type=float)
    parser.add_argument("--min-read-aligned-length-pair", type=int)
    parser.add_argument("--min-read-percent-identity-pair", type=float)
    parser.add_argument("--min-read-aligned-percent-pair", type=float)
    parser.add_argument("--trim-min", type=float)
    parser.add_argument("--trim-max", type=float)
    parser.add_argument("--proper-pairs-only", action="store_true")
    parser.add_argument("--exclude-supplementary", action="store_true")
    parser.add_argument("--include-secondary", action="store_true")
    parser.add_argument("--min-covered-fraction", type=float)
    parser.add_argument("--contig-end-exclusion", type=int)
    parser.add_argument("--no-zeros", action="store_true")
    return parser.parse_args()


def require_nonempty(path: Path, label: str) -> None:
    if not path.is_file() or path.stat().st_size == 0:
        raise FileNotFoundError(f"{label} is missing or empty: {path}")


def main() -> int:
    args = parse_arguments()
    if args.threads < 1:
        raise ValueError("CoverM threads must be positive")
    for name, value in (
        ("minimum aligned read length", args.min_read_aligned_length),
        ("minimum aligned pair length", args.min_read_aligned_length_pair),
        ("contig-end exclusion", args.contig_end_exclusion),
    ):
        if value is not None and value < 0:
            raise ValueError(f"CoverM {name} cannot be negative")
    if args.min_mapq is not None and not 0 <= args.min_mapq <= 254:
        raise ValueError("CoverM minimum MAPQ must be between 0 and 254")
    if (args.trim_min is not None or args.trim_max is not None) and (
        "trimmed_mean" not in args.methods
    ):
        raise ValueError("CoverM trim options require the trimmed_mean method")
    for name, value in (
        ("minimum read identity", args.min_read_percent_identity),
        ("minimum read aligned percent", args.min_read_aligned_percent),
        ("minimum pair identity", args.min_read_percent_identity_pair),
        ("minimum pair aligned percent", args.min_read_aligned_percent_pair),
        ("trim-min", args.trim_min),
        ("trim-max", args.trim_max),
    ):
        if value is not None and not 0 <= value <= 100:
            raise ValueError(f"CoverM {name} must be between 0 and 100")
    if args.min_covered_fraction is not None and not 0 <= args.min_covered_fraction <= 1:
        raise ValueError("CoverM minimum covered fraction must be between 0 and 1")
    if (
        args.trim_min is not None
        and args.trim_max is not None
        and args.trim_min > args.trim_max
    ):
        raise ValueError("CoverM trim-min cannot exceed trim-max")
    for bam in args.bam_files:
        require_nonempty(bam, "Sorted BAM")
        bai = Path(f"{bam}.bai")
        require_nonempty(bai, "BAM index")
    executable = shutil.which("coverm")
    if executable is None:
        raise RuntimeError("coverm is unavailable in the Virome-mapping environment")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(args.output.suffix + ".tmp")
    if temporary.exists() or temporary.is_symlink():
        temporary.unlink()
    command = [
        "coverm", "contig",
        "--bam-files", *(str(path) for path in args.bam_files),
        "--methods", *args.methods,
        "--threads", str(args.threads),
        "--output-format", args.output_format,
        "--output-file", str(temporary),
    ]
    for option, value in (
        ("--min-read-aligned-length", args.min_read_aligned_length),
        ("--min-mapq", args.min_mapq),
        ("--min-read-percent-identity", args.min_read_percent_identity),
        ("--min-read-aligned-percent", args.min_read_aligned_percent),
        ("--min-read-aligned-length-pair", args.min_read_aligned_length_pair),
        ("--min-read-percent-identity-pair", args.min_read_percent_identity_pair),
        ("--min-read-aligned-percent-pair", args.min_read_aligned_percent_pair),
        ("--trim-min", args.trim_min),
        ("--trim-max", args.trim_max),
        ("--min-covered-fraction", args.min_covered_fraction),
        ("--contig-end-exclusion", args.contig_end_exclusion),
    ):
        if value is not None:
            command.extend((option, str(value)))
    pair_threshold_enabled = any(
        value is not None
        for value in (
            args.min_read_aligned_length_pair,
            args.min_read_percent_identity_pair,
            args.min_read_aligned_percent_pair,
        )
    )
    if args.proper_pairs_only or pair_threshold_enabled:
        command.append("--proper-pairs-only")
    if args.exclude_supplementary:
        command.append("--exclude-supplementary")
    if args.include_secondary:
        command.append("--include-secondary")
    if args.no_zeros:
        command.append("--no-zeros")
    print(f"CoverM executable: {executable}")
    print(f"BAM samples: {len(args.bam_files)}")
    for bam in args.bam_files:
        print(f"Input BAM: {bam} ({bam.stat().st_size} bytes)")
    print(f"Methods: {', '.join(args.methods)}")
    print(f"Output format: {args.output_format}")
    print(f"Threads: {args.threads}")
    print(f"Command: {shlex.join(command)}")
    started = time.monotonic()
    result = subprocess.run(command, check=False)
    elapsed = time.monotonic() - started
    print(f"CoverM exit code: {result.returncode}")
    print(f"CoverM elapsed seconds: {elapsed:.3f}")
    if result.returncode != 0:
        raise RuntimeError(f"CoverM contig failed with exit code {result.returncode}")
    require_nonempty(temporary, "CoverM abundance table")
    with temporary.open(encoding="utf-8") as handle:
        header = handle.readline().rstrip("\r\n")
        data_line = handle.readline()
    if not header or "\t" not in header:
        raise RuntimeError(f"CoverM output has an invalid header: {header!r}")
    if not data_line and not args.no_zeros:
        raise RuntimeError("CoverM abundance table contains a header but no vOTU rows")
    if not data_line and args.no_zeros:
        print(
            "CoverM emitted a header-only table because --no-zeros was enabled "
            "and no vOTU passed the abundance criteria."
        )
    temporary.replace(args.output)
    print(f"Validated CoverM header: {header}")
    print(f"Abundance table: {args.output} ({args.output.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(1)
