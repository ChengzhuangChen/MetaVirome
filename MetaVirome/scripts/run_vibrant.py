#!/usr/bin/env python3
"""Run VIBRANT inside the Virome-VIBRANT environment."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import shlex
import subprocess
import sys
import traceback


IUPAC_DNA_CHARACTERS = frozenset("ACGTRYSWKMBDHVN")


def log_event(message: str) -> None:
    timestamp = datetime.now(timezone.utc).isoformat()
    print(f"[{timestamp}] [MetaVirome][VIBRANT] {message}", file=sys.stderr, flush=True)


def validate_vibrant_input(input_fasta: Path) -> None:
    """Validate nucleotide FASTA constraints that VIBRANT may report ambiguously."""
    if not input_fasta.is_file():
        raise FileNotFoundError(f"Input FASTA does not exist: {input_fasta}")

    record_count = 0
    current_header = None
    current_length = 0

    def finish_record() -> None:
        if current_header is not None and current_length == 0:
            record_id = current_header.split()[0]
            raise ValueError(f"VIBRANT input contains an empty sequence: {record_id}")

    with input_fasta.open("r", encoding="utf-8") as handle:
        for line_number, raw_line in enumerate(handle, start=1):
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith(">"):
                finish_record()
                current_header = line[1:]
                if not current_header:
                    raise ValueError(
                        f"VIBRANT input has an empty FASTA header at line {line_number}"
                    )
                if "fragment" in current_header.lower():
                    raise ValueError(
                        "VIBRANT does not support FASTA headers containing "
                        f"'fragment': {current_header}"
                    )
                record_count += 1
                current_length = 0
                continue
            if current_header is None:
                raise ValueError(
                    "VIBRANT input sequence appears before the first FASTA header "
                    f"at line {line_number}"
                )
            invalid_characters = set(line.upper()) - IUPAC_DNA_CHARACTERS
            if invalid_characters:
                invalid_text = "".join(sorted(invalid_characters))
                record_id = current_header.split()[0]
                raise ValueError(
                    "VIBRANT input is not an IUPAC DNA FASTA: "
                    f"record {record_id} contains invalid character(s) "
                    f"{invalid_text!r} at line {line_number}"
                )
            current_length += len(line)

    finish_record()
    if record_count == 0:
        raise ValueError(f"VIBRANT input FASTA has no sequences: {input_fasta}")


def expected_output(input_fasta: Path, output_dir: Path) -> Path:
    stem = input_fasta.stem
    return (
        output_dir
        / f"VIBRANT_{stem}"
        / f"VIBRANT_phages_{stem}"
        / f"{stem}.phages_combined.fna"
    )


def vibrant_log_path(input_fasta: Path, output_dir: Path) -> Path:
    return output_dir / f"VIBRANT_log_run_{input_fasta.stem}.log"


def ensure_expected_output(input_fasta: Path, output_dir: Path) -> Path:
    """Return the result FASTA, creating an empty file for a verified zero-hit run."""
    output = expected_output(input_fasta, output_dir)
    if output.is_file():
        return output
    log_file = vibrant_log_path(input_fasta, output_dir)
    if log_file.is_file():
        log_text = log_file.read_text(encoding="utf-8", errors="replace").lower()
        error_markers = (
            "vibrant error:",
            "traceback (most recent call last)",
            "exception:",
        )
        if any(marker in log_text for marker in error_markers):
            raise RuntimeError(
                "VIBRANT reported an error and did not produce its result FASTA; "
                f"inspect log: {log_file}"
            )
        if "no phages found" in log_text:
            validate_vibrant_input(input_fasta)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.touch()
            return output
    raise RuntimeError(f"VIBRANT output FASTA is missing: {output}")


def parse_arguments():
    parser = argparse.ArgumentParser(description="Run VIBRANT for virus identification.")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--db-dir", required=True, type=Path)
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--min-length", type=int, default=5000)
    parser.add_argument("--min-orfs", type=int)
    parser.add_argument("--virome", action="store_true")
    parser.add_argument("--no-plot", action="store_true")
    return parser.parse_args()


def build_command(args, database_dir: Path, files_dir: Path) -> list:
    command = [
        "VIBRANT_run.py",
        "-i",
        str(args.input),
        "-folder",
        str(args.out_dir),
        "-t",
        str(args.threads),
        "-l",
        str(args.min_length),
        "-d",
        str(database_dir),
        "-m",
        str(files_dir),
    ]
    if args.min_orfs is not None:
        command.extend(["-o", str(args.min_orfs)])
    if args.virome:
        command.append("-virome")
    if args.no_plot:
        command.append("-no_plot")
    return command


def main() -> int:
    args = parse_arguments()
    log_event(f"Wrapper started. Input FASTA: {args.input}")
    validate_vibrant_input(args.input)
    log_event(
        f"Input validation passed. Size: {args.input.stat().st_size} bytes; "
        f"minimum length: {args.min_length} bp; threads: {args.threads}."
    )
    database_dir = args.db_dir / "databases"
    files_dir = args.db_dir / "files"
    if not database_dir.is_dir() or not files_dir.is_dir():
        raise FileNotFoundError(
            f"VIBRANT database must contain databases/ and files/: {args.db_dir}"
        )
    log_event(f"Database profiles directory: {database_dir}")
    log_event(f"VIBRANT support files directory: {files_dir}")
    log_event(f"Output directory: {args.out_dir}")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    if args.min_orfs is not None and args.min_orfs < 4:
        raise ValueError("VIBRANT --min-orfs must be at least 4")
    command = build_command(args, database_dir, files_dir)
    rendered_command = " ".join(shlex.quote(str(part)) for part in command)
    log_event(f"Executing tool command: {rendered_command}")
    result = subprocess.run(command, check=False)
    log_event(f"VIBRANT process return code: {result.returncode}")
    if result.returncode != 0:
        raise RuntimeError(f"VIBRANT failed with exit code {result.returncode}")
    output = ensure_expected_output(args.input, args.out_dir)
    if output.stat().st_size == 0:
        log_event("Verified biological zero-hit result; created an empty result FASTA.")
    log_event(f"Validated result FASTA: {output} ({output.stat().st_size} bytes)")
    log_event("Wrapper completed successfully.")
    print(output)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        log_event(f"ERROR {type(error).__name__}: {error}")
        traceback.print_exc(file=sys.stderr)
        raise SystemExit(1)
