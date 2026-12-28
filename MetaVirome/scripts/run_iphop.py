#!/usr/bin/env python3
"""Run and validate iPHoP custom-database or host-prediction steps."""

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys


def parse_arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="step", required=True)

    add = subparsers.add_parser("add-to-db")
    add.add_argument("--fna-dir", required=True, type=Path)
    add.add_argument("--gtdb-dir", required=True, type=Path)
    add.add_argument("--db-dir", required=True, type=Path)
    add.add_argument("--out-dir", required=True, type=Path)
    add.add_argument("--threads", type=int, default=8)

    predict = subparsers.add_parser("predict")
    predict.add_argument("--input", required=True, type=Path)
    predict.add_argument("--db-dir", required=True, type=Path)
    predict.add_argument("--out-dir", required=True, type=Path)
    predict.add_argument("--threads", type=int, default=8)
    predict.add_argument("--min-score", type=int, default=90)
    predict.add_argument("--no-qc", action="store_true")
    predict.add_argument("--debug", action="store_true")
    predict.add_argument("--add-tsv-output", action="store_true")
    predict.add_argument("--max-thread-wish", type=int)
    predict.add_argument("--single-thread-wish", action="store_true")
    return parser.parse_args()


def require_path(path: Path, label: str, directory: bool) -> Path:
    resolved = path.resolve()
    valid = resolved.is_dir() if directory else resolved.is_file()
    if not valid:
        raise FileNotFoundError(f"{label} is missing: {resolved}")
    return resolved


def run_command(command):
    print(
        f"[{datetime.now(timezone.utc).isoformat()}] Executing: {shlex.join(command)}",
        flush=True,
    )
    result = subprocess.run(command, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"iPHoP failed with exit code {result.returncode}")


def run_add_to_db(args):
    fna_dir = require_path(args.fna_dir, "prepared MAG directory", True)
    gtdb_dir = require_path(args.gtdb_dir, "GTDB-Tk de novo directory", True)
    db_dir = require_path(args.db_dir, "base iPHoP database", True)
    if args.threads < 1:
        raise ValueError("--threads must be positive")
    if args.out_dir.exists():
        raise FileExistsError(f"Custom iPHoP database output already exists: {args.out_dir}")
    command = [
        "iphop", "add_to_db",
        "--fna_dir", str(fna_dir),
        "--gtdb_dir", str(gtdb_dir),
        "--db_dir", str(db_dir),
        "--out_dir", str(args.out_dir.resolve()),
        "-t", str(args.threads),
    ]
    run_command(command)
    if not args.out_dir.is_dir() or not any(args.out_dir.iterdir()):
        raise RuntimeError("iPHoP add_to_db completed without a non-empty database")
    host_table = args.out_dir / "db_infos" / "Host_Genomes.tsv"
    require_path(host_table, "custom iPHoP host metadata", False)
    requested = {path.stem for path in fna_dir.glob("*.fasta") if path.is_file()}
    with host_table.open(encoding="utf-8", newline="") as handle:
        retained = {row[0] for row in csv.reader(handle, delimiter="\t") if row}
    added = requested & retained
    if not added:
        raise RuntimeError("iPHoP add_to_db did not include any supplied MAG; inspect GTDB-Tk trees and host metadata")
    excluded = requested - retained
    if excluded:
        print("WARNING: MAGs absent from the custom iPHoP database: " + ", ".join(sorted(excluded)), file=sys.stderr)
    marker = args.out_dir / "metavirome_iphop_add_to_db.json"
    marker.write_text(
        json.dumps(
            {"status": "completed", "command": command,
             "added_mags": sorted(added), "excluded_mags": sorted(excluded)}, indent=2
        ) + "\n",
        encoding="utf-8",
    )
    print(marker)


def run_predict(args):
    input_fasta = require_path(args.input, "input vOTU FASTA", False)
    db_dir = require_path(args.db_dir, "iPHoP database", True)
    if args.threads < 1:
        raise ValueError("--threads must be positive")
    if not 75 <= args.min_score <= 100:
        raise ValueError("--min-score must be between 75 and 100")
    if args.max_thread_wish is not None and args.max_thread_wish < 1:
        raise ValueError("--max-thread-wish must be positive")
    if args.max_thread_wish is not None and args.single_thread_wish:
        raise ValueError("WIsH thread controls are mutually exclusive")
    if args.max_thread_wish is not None:
        help_result = subprocess.run(
            ["iphop", "predict", "--help"], stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, check=False,
        )
        if help_result.returncode != 0 or "--max_thread_wish" not in (help_result.stdout or ""):
            raise ValueError(
                "--iphop-max-thread-wish requires iPHoP >= 1.4.2 with "
                "--max_thread_wish support. The bundled 1.4.1 environment supports "
                "--iphop-single-thread-wish instead. No prediction was started."
            )
    if args.out_dir.exists():
        raise FileExistsError(f"iPHoP prediction output already exists: {args.out_dir}")
    command = [
        "iphop", "predict",
        "--fa_file", str(input_fasta),
        "--db_dir", str(db_dir),
        "--out_dir", str(args.out_dir.resolve()),
        "--num_threads", str(args.threads),
        "--min_score", str(args.min_score),
    ]
    for enabled, flag in (
        (args.no_qc, "--no_qc"),
        (args.debug, "--debug"),
        (args.add_tsv_output, "--add_tsv_output"),
        (args.single_thread_wish, "--single_thread_wish"),
    ):
        if enabled:
            command.append(flag)
    if args.max_thread_wish is not None:
        command.extend(("--max_thread_wish", str(args.max_thread_wish)))
    run_command(command)
    expected = (
        args.out_dir / f"Host_prediction_to_genus_m{args.min_score}.csv",
        args.out_dir / f"Host_prediction_to_genome_m{args.min_score}.csv",
        args.out_dir / "Detailed_output_by_tool.csv",
    )
    missing = [path for path in expected if not path.is_file() or path.stat().st_size == 0]
    if missing:
        raise RuntimeError(
            "iPHoP completed without required result files: "
            + ", ".join(str(path) for path in missing)
        )
    print(expected[0])


def main() -> int:
    args = parse_arguments()
    if shutil.which("iphop") is None:
        raise FileNotFoundError(
            "iphop was not found in the Virome-host_prediction environment"
        )
    if args.step == "add-to-db":
        run_add_to_db(args)
    else:
        run_predict(args)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"iPHoP wrapper error: {error}", file=sys.stderr)
        raise SystemExit(1)
