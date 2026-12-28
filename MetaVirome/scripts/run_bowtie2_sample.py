#!/usr/bin/env python3
"""Map one paired-end sample and create sorted, indexed BAM outputs."""

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import time


def parse_arguments():
    parser = argparse.ArgumentParser(description="Map one paired-end sample to vOTUs.")
    parser.add_argument("--sample-id", required=True)
    parser.add_argument("--read1", required=True, type=Path)
    parser.add_argument("--read2", required=True, type=Path)
    parser.add_argument("--index-prefix", required=True, type=Path)
    parser.add_argument("--index-manifest", required=True, type=Path)
    parser.add_argument("--output-bam", required=True, type=Path)
    parser.add_argument("--output-bai", required=True, type=Path)
    parser.add_argument("--flagstat", required=True, type=Path)
    parser.add_argument("--bowtie2-log", required=True, type=Path)
    parser.add_argument("--bowtie2-threads", type=int, default=6)
    parser.add_argument("--samtools-threads", type=int, default=2)
    parser.add_argument("--sort-memory", default="4G")
    parser.add_argument("--sort-compression-level", type=int)
    parser.add_argument(
        "--preset",
        choices=("very-fast", "fast", "sensitive", "very-sensitive"),
        default="very-sensitive",
    )
    parser.add_argument("--local", action="store_true")
    parser.add_argument("--orientation", choices=("fr", "rf", "ff"), default="fr")
    parser.add_argument("--dovetail", action="store_true")
    parser.add_argument("--no-contain", action="store_true")
    parser.add_argument("--no-overlap", action="store_true")
    parser.add_argument("--no-mixed", action="store_true")
    parser.add_argument("--no-discordant", action="store_true")
    parser.add_argument("--min-insert", type=int)
    parser.add_argument("--max-insert", type=int)
    parser.add_argument("--report-k", type=int)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--score-min")
    parser.add_argument("--trim5", type=int, default=0)
    parser.add_argument("--trim3", type=int, default=0)
    parser.add_argument("--no-unal", action="store_true")
    return parser.parse_args()


def require_nonempty(path: Path, label: str) -> None:
    if not path.is_file() or path.stat().st_size == 0:
        raise FileNotFoundError(f"{label} is missing or empty: {path}")


def validate_index_manifest(path: Path, expected_prefix: Path) -> None:
    require_nonempty(path, "Bowtie2 index manifest")
    record = json.loads(path.read_text(encoding="utf-8"))
    if Path(record.get("index_prefix", "")).resolve() != expected_prefix.resolve():
        raise RuntimeError("Bowtie2 index manifest does not match the requested prefix")
    files = record.get("index_files")
    if not isinstance(files, list) or len(files) != 6:
        raise RuntimeError("Bowtie2 index manifest does not list six index files")
    for item in files:
        require_nonempty(Path(item), "Bowtie2 index file")


def replace_file(temporary: Path, final: Path) -> None:
    require_nonempty(temporary, "Temporary output")
    final.parent.mkdir(parents=True, exist_ok=True)
    temporary.replace(final)


def publish_diagnostic_log(temporary: Path, final: Path) -> None:
    if not temporary.is_file():
        raise FileNotFoundError(f"Bowtie2 diagnostic log was not created: {temporary}")
    final.parent.mkdir(parents=True, exist_ok=True)
    temporary.replace(final)


def main() -> int:
    args = parse_arguments()
    require_nonempty(args.read1, "R1 read file")
    require_nonempty(args.read2, "R2 read file")
    if args.read1.resolve() == args.read2.resolve():
        raise ValueError("R1 and R2 must be different files")
    if args.bowtie2_threads < 1 or args.samtools_threads < 0:
        raise ValueError("Bowtie2 threads must be positive and samtools threads non-negative")
    if args.sort_compression_level is not None and not (
        0 <= args.sort_compression_level <= 9
    ):
        raise ValueError("samtools sort compression level must be between 0 and 9")
    if args.trim5 < 0 or args.trim3 < 0:
        raise ValueError("Bowtie2 trim values cannot be negative")
    if args.min_insert is not None and args.min_insert < 0:
        raise ValueError("Minimum insert length cannot be negative")
    if args.max_insert is not None and args.max_insert < 1:
        raise ValueError("Maximum insert length must be positive")
    if (
        args.min_insert is not None
        and args.max_insert is not None
        and args.min_insert > args.max_insert
    ):
        raise ValueError("Minimum insert length cannot exceed maximum insert length")
    if args.report_k is not None and args.report_k < 1:
        raise ValueError("Bowtie2 -k must be positive")
    if args.score_min is not None and re.fullmatch(
        r"[CLSG],-?(?:\d+(?:\.\d*)?|\.\d+),-?(?:\d+(?:\.\d*)?|\.\d+)",
        args.score_min,
        re.IGNORECASE,
    ) is None:
        raise ValueError("Bowtie2 --score-min must use F,B,A syntax")
    validate_index_manifest(args.index_manifest, args.index_prefix)
    bowtie2_executable = shutil.which("bowtie2")
    samtools_executable = shutil.which("samtools")
    if bowtie2_executable is None:
        raise RuntimeError("bowtie2 is unavailable in the Virome-mapping environment")
    if samtools_executable is None:
        raise RuntimeError("samtools is unavailable in the Virome-mapping environment")

    args.output_bam.parent.mkdir(parents=True, exist_ok=True)
    args.output_bai.parent.mkdir(parents=True, exist_ok=True)
    args.flagstat.parent.mkdir(parents=True, exist_ok=True)
    args.bowtie2_log.parent.mkdir(parents=True, exist_ok=True)
    temporary_bam = args.output_bam.with_suffix(args.output_bam.suffix + ".tmp")
    temporary_bai = args.output_bai.with_suffix(args.output_bai.suffix + ".tmp")
    temporary_flagstat = args.flagstat.with_suffix(args.flagstat.suffix + ".tmp")
    temporary_bowtie_log = args.bowtie2_log.with_suffix(args.bowtie2_log.suffix + ".tmp")
    for temporary in (temporary_bam, temporary_bai, temporary_flagstat, temporary_bowtie_log):
        if temporary.exists() or temporary.is_symlink():
            temporary.unlink()
    for old_sort_file in args.output_bam.parent.glob(
        f".{args.sample_id}.sorttmp.*.bam"
    ):
        if old_sort_file.is_file() or old_sort_file.is_symlink():
            old_sort_file.unlink()

    preset = f"--{args.preset}-local" if args.local else f"--{args.preset}"
    bowtie2_command = [
        "bowtie2",
        preset,
        "-x", str(args.index_prefix),
        "-1", str(args.read1),
        "-2", str(args.read2),
        "-p", str(args.bowtie2_threads),
        f"--{args.orientation}",
        "--rg-id", args.sample_id,
        "--rg", f"SM:{args.sample_id}",
    ]
    if args.no_mixed:
        bowtie2_command.append("--no-mixed")
    if args.no_discordant:
        bowtie2_command.append("--no-discordant")
    for option, value in (
        ("-I", args.min_insert),
        ("-X", args.max_insert),
        ("-k", args.report_k),
        ("--seed", args.seed),
    ):
        if value is not None:
            bowtie2_command.extend((option, str(value)))
    if args.no_unal:
        bowtie2_command.append("--no-unal")
    if args.dovetail:
        bowtie2_command.append("--dovetail")
    if args.no_contain:
        bowtie2_command.append("--no-contain")
    if args.no_overlap:
        bowtie2_command.append("--no-overlap")
    if args.score_min is not None:
        bowtie2_command.extend(("--score-min", args.score_min))
    if args.trim5:
        bowtie2_command.extend(("--trim5", str(args.trim5)))
    if args.trim3:
        bowtie2_command.extend(("--trim3", str(args.trim3)))
    sort_command = [
        "samtools", "sort",
        "-@", str(args.samtools_threads),
        "-m", args.sort_memory,
        "-T", str(
            args.output_bam.parent
            / f".{args.sample_id}.sorttmp.{os.getpid()}"
        ),
        "-o", str(temporary_bam),
        "-",
    ]
    if args.sort_compression_level is not None:
        sort_command[2:2] = ["-l", str(args.sort_compression_level)]
    print(f"Sample: {args.sample_id}")
    print(f"Bowtie2 executable: {bowtie2_executable}")
    print(f"samtools executable: {samtools_executable}")
    print(f"R1: {args.read1} ({args.read1.stat().st_size} bytes)")
    print(f"R2: {args.read2} ({args.read2.stat().st_size} bytes)")
    print(f"Bowtie2 command: {shlex.join(bowtie2_command)}")
    print(f"samtools sort command: {shlex.join(sort_command)}")
    started = time.monotonic()
    with temporary_bowtie_log.open("wb") as bowtie_log_handle:
        bowtie_process = subprocess.Popen(
            bowtie2_command,
            stdout=subprocess.PIPE,
            stderr=bowtie_log_handle,
        )
        try:
            sort_process = subprocess.Popen(
                sort_command,
                stdin=bowtie_process.stdout,
                stdout=subprocess.DEVNULL,
                stderr=None,
            )
        except Exception:
            bowtie_process.kill()
            bowtie_process.wait()
            raise
        if bowtie_process.stdout is not None:
            bowtie_process.stdout.close()
        sort_return_code = sort_process.wait()
        bowtie_return_code = bowtie_process.wait()
    elapsed_mapping = time.monotonic() - started
    print(f"Bowtie2 exit code: {bowtie_return_code}")
    print(f"samtools sort exit code: {sort_return_code}")
    print(f"Mapping and sorting elapsed seconds: {elapsed_mapping:.3f}")
    publish_diagnostic_log(temporary_bowtie_log, args.bowtie2_log)
    if bowtie_return_code != 0 or sort_return_code != 0:
        raise RuntimeError(
            "Bowtie2/samtools pipeline failed: "
            f"bowtie2={bowtie_return_code}, samtools_sort={sort_return_code}; "
            f"inspect {args.bowtie2_log} and the MetaVirome step log"
        )
    replace_file(temporary_bam, args.output_bam)

    quickcheck = subprocess.run(
        ["samtools", "quickcheck", "-v", str(args.output_bam)],
        check=False,
    )
    if quickcheck.returncode != 0:
        raise RuntimeError(f"samtools quickcheck rejected the sorted BAM: {args.output_bam}")
    index_command = [
        "samtools", "index", "-@", str(args.samtools_threads),
        str(args.output_bam), str(temporary_bai),
    ]
    print(f"samtools index command: {shlex.join(index_command)}")
    index_result = subprocess.run(index_command, check=False)
    if index_result.returncode != 0:
        raise RuntimeError(f"samtools index failed with exit code {index_result.returncode}")
    replace_file(temporary_bai, args.output_bai)

    flagstat_command = [
        "samtools", "flagstat", "-@", str(args.samtools_threads), str(args.output_bam)
    ]
    print(f"samtools flagstat command: {shlex.join(flagstat_command)}")
    with temporary_flagstat.open("wb") as handle:
        flagstat_result = subprocess.run(flagstat_command, stdout=handle, check=False)
    if flagstat_result.returncode != 0:
        raise RuntimeError(f"samtools flagstat failed with exit code {flagstat_result.returncode}")
    replace_file(temporary_flagstat, args.flagstat)
    print(f"Sorted BAM: {args.output_bam} ({args.output_bam.stat().st_size} bytes)")
    print(f"BAM index: {args.output_bai} ({args.output_bai.stat().st_size} bytes)")
    print(f"Flagstat report: {args.flagstat}")
    print(f"Bowtie2 diagnostic log: {args.bowtie2_log}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(1)
