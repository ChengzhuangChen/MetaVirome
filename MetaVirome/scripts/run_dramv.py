#!/usr/bin/env python3
"""Run and validate DRAM-v annotate or distill commands."""

import argparse
import csv
from datetime import datetime, timezone
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import traceback


def log_event(message: str) -> None:
    timestamp = datetime.now(timezone.utc).isoformat()
    print(f"[{timestamp}] [MetaVirome][DRAM-v] {message}", file=sys.stderr, flush=True)


def add_common_config(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", required=True, type=Path)


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a validated DRAM-v workflow step.")
    subparsers = parser.add_subparsers(dest="step", required=True)

    annotate = subparsers.add_parser("annotate")
    annotate.add_argument("--input-fasta", required=True, type=Path)
    annotate.add_argument("--affi-table", required=True, type=Path)
    annotate.add_argument("--output-dir", required=True, type=Path)
    annotate.add_argument("--threads", type=int, default=8)
    annotate.add_argument("--min-contig-size", type=int, default=2500)
    annotate.add_argument("--split-contigs", action="store_true")
    annotate.add_argument("--prodigal-mode", choices=("train", "meta", "single"), default="meta")
    annotate.add_argument("--translation-table", type=int, default=11)
    annotate.add_argument("--bit-score-threshold", type=int, default=60)
    annotate.add_argument("--rbh-bit-score-threshold", type=int, default=350)
    annotate.add_argument("--kofam-use-dbcan2-thresholds", action="store_true")
    annotate.add_argument("--use-uniref", action="store_true")
    annotate.add_argument("--low-mem-mode", action="store_true")
    annotate.add_argument("--skip-trnascan", action="store_true")
    annotate.add_argument("--keep-tmp-dir", action="store_true")
    annotate.add_argument("--verbose", action="store_true")
    add_common_config(annotate)

    distill = subparsers.add_parser("distill")
    distill.add_argument("--annotations", required=True, type=Path)
    distill.add_argument("--output-dir", required=True, type=Path)
    distill.add_argument("--groupby-column", default="scaffold")
    distill.add_argument("--max-auxiliary-score", type=int, default=3)
    distill.add_argument("--remove-transposons", action="store_true")
    distill.add_argument("--remove-fs", action="store_true")
    distill.add_argument("--custom-distillate", type=Path)
    add_common_config(distill)
    return parser.parse_args()


def require_file(path: Path, label: str) -> Path:
    resolved = path.resolve()
    if not resolved.is_file() or resolved.stat().st_size == 0:
        raise FileNotFoundError(f"{label} is missing or empty: {resolved}")
    return resolved


def tsv_header(path: Path) -> list:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, delimiter="\t")
        try:
            return next(reader)
        except StopIteration as error:
            raise RuntimeError(f"TSV output has no header: {path}") from error


def run_command(command: list) -> None:
    log_event("Executing tool command: " + shlex.join(command))
    result = subprocess.run(command, check=False)
    log_event(f"DRAM-v process return code: {result.returncode}")
    if result.returncode != 0:
        raise RuntimeError(f"DRAM-v failed with exit code {result.returncode}")


def run_annotate(args: argparse.Namespace, executable: str) -> None:
    input_fasta = require_file(args.input_fasta, "DRAM-v input FASTA")
    affi_table = require_file(args.affi_table, "VirSorter2 affi-contigs table")
    config = require_file(args.config, "DRAM-v configuration file")
    if args.threads < 1 or args.min_contig_size < 1:
        raise ValueError("threads and min-contig-size must be positive")
    if not 1 <= args.translation_table <= 25:
        raise ValueError("translation-table must be between 1 and 25")
    if args.use_uniref and args.low_mem_mode:
        raise ValueError("use-uniref and low-mem-mode are mutually exclusive")
    if args.output_dir.exists():
        raise FileExistsError(f"DRAM-v annotate output already exists: {args.output_dir}")

    command = [
        executable,
        "annotate",
        "-i",
        str(input_fasta),
        "-v",
        str(affi_table),
        "-o",
        str(args.output_dir.resolve()),
        "--threads",
        str(args.threads),
        "--min_contig_size",
        str(args.min_contig_size),
        "--prodigal_mode",
        args.prodigal_mode,
        "--trans_table",
        str(args.translation_table),
        "--bit_score_threshold",
        str(args.bit_score_threshold),
        "--rbh_bit_score_threshold",
        str(args.rbh_bit_score_threshold),
        "--config_loc",
        str(config),
    ]
    for enabled, flag in (
        (args.kofam_use_dbcan2_thresholds, "--kofam_use_dbcan2_thresholds"),
        (args.split_contigs, "--split_contigs"),
        (args.use_uniref, "--use_uniref"),
        (args.low_mem_mode, "--low_mem_mode"),
        (args.skip_trnascan, "--skip_trnascan"),
        (args.keep_tmp_dir, "--keep_tmp_dir"),
        (args.verbose, "--verbose"),
    ):
        if enabled:
            command.append(flag)
    run_command(command)

    annotations = require_file(args.output_dir / "annotations.tsv", "DRAM-v annotations")
    header = set(tsv_header(annotations))
    if "auxiliary_score" not in header:
        raise RuntimeError(
            "DRAM-v annotations do not contain auxiliary_score; verify that the "
            "VirSorter2 --prep-for-dramv FASTA and affi table are a matching pair"
        )
    log_event(f"Validated DRAM-v annotations: {annotations}")


def run_distill(args: argparse.Namespace, executable: str) -> None:
    annotations = require_file(args.annotations, "DRAM-v annotations")
    config = require_file(args.config, "DRAM-v configuration file")
    annotation_header = set(tsv_header(annotations))
    missing = {"auxiliary_score", args.groupby_column} - annotation_header
    if missing:
        raise RuntimeError(
            "DRAM-v annotations are missing columns required for distillation: "
            + ", ".join(sorted(missing))
        )
    if args.max_auxiliary_score < 1:
        raise ValueError("max-auxiliary-score must be positive")
    if args.custom_distillate is not None:
        custom_distillate = require_file(args.custom_distillate, "custom distillate")
    else:
        custom_distillate = None
    if args.output_dir.exists():
        raise FileExistsError(f"DRAM-v distill output already exists: {args.output_dir}")

    command = [
        executable,
        "distill",
        "-i",
        str(annotations),
        "-o",
        str(args.output_dir.resolve()),
        "--groupby_column",
        args.groupby_column,
        "--max_auxiliary_score",
        str(args.max_auxiliary_score),
        "--config_loc",
        str(config),
    ]
    if args.remove_transposons:
        command.append("--remove_transposons")
    if args.remove_fs:
        command.append("--remove_fs")
    if custom_distillate is not None:
        command.extend(("--custom_distillate", str(custom_distillate)))
    run_command(command)

    amg_summary = require_file(args.output_dir / "amg_summary.tsv", "DRAM-v AMG summary")
    tsv_header(amg_summary)
    log_event(f"Validated DRAM-v AMG summary: {amg_summary}")
    for optional_name in ("vMAG_stats.tsv", "product.html"):
        optional = args.output_dir / optional_name
        log_event(
            f"Optional DRAM-v output {optional_name}: "
            + (f"present ({optional.stat().st_size} bytes)" if optional.is_file() else "not produced")
        )


def main() -> int:
    args = parse_arguments()
    executable = shutil.which("DRAM-v.py")
    if executable is None:
        raise FileNotFoundError(
            "DRAM-v.py was not found in the Virome-DRAM-v Conda environment"
        )
    log_event(f"Wrapper started for step: {args.step}")
    if args.step == "annotate":
        run_annotate(args, executable)
    else:
        run_distill(args, executable)
    log_event(f"Wrapper completed successfully for step: {args.step}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        log_event(f"ERROR {type(error).__name__}: {error}")
        traceback.print_exc(file=sys.stderr)
        raise SystemExit(1)
