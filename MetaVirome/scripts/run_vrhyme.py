#!/usr/bin/env python3
"""Run vRhyme with validated BAM or coverage-table input."""

import argparse
import csv
import json
import math
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import time


def parse_arguments():
    parser = argparse.ArgumentParser(description="Run vRhyme viral genome binning.")
    parser.add_argument("--input-votus", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    coverage = parser.add_mutually_exclusive_group(required=True)
    coverage.add_argument("--bam-files", nargs="+", type=Path)
    coverage.add_argument("--coverage-table", type=Path)
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--proteins", type=Path)
    parser.add_argument("--genes", type=Path)
    parser.add_argument("--min-scaffold-length", type=int, default=2000)
    parser.add_argument("--read-identity", type=float, default=0.97)
    parser.add_argument("--mask", type=int, default=150)
    parser.add_argument("--outliers", type=float, default=4.0)
    parser.add_argument("--bin-size", type=int, default=2)
    parser.add_argument("--iterations", type=int, default=20)
    parser.add_argument("--max-redundant-proteins", type=int, default=50)
    parser.add_argument("--coverage-threshold", type=float, default=0.80)
    parser.add_argument("--model", choices=("hybrid", "ET", "NN"), default="hybrid")
    parser.add_argument("--max-gc", type=float, default=0.20)
    parser.add_argument("--min-kmer", type=float, default=0.60)
    parser.add_argument("--max-edges", type=int)
    parser.add_argument("--penalty-weight", type=float, default=0.20)
    parser.add_argument("--penalty-number", type=int, default=10)
    parser.add_argument("--refine-members", type=int, default=4)
    parser.add_argument("--keep-circular", action="store_true")
    parser.add_argument("--prefix", default="vRhyme_#__")
    parser.add_argument("--speed", action="store_true")
    return parser.parse_args()


def require_nonempty(path: Path, label: str) -> None:
    if not path.is_file() or path.stat().st_size == 0:
        raise FileNotFoundError(f"{label} is missing or empty: {path}")


def fasta_sequence_lengths(path: Path) -> dict:
    lengths = {}
    identifier = None
    length = 0
    with path.open(encoding="utf-8") as handle:
        for line_number, raw in enumerate(handle, 1):
            line = raw.strip()
            if not line:
                continue
            if line.startswith(">"):
                if identifier is not None:
                    if length == 0:
                        raise ValueError(f"Empty FASTA sequence: {identifier}")
                    lengths[identifier] = length
                identifier = line[1:].strip().split(maxsplit=1)[0]
                if not identifier or identifier in lengths:
                    raise ValueError(
                        f"Invalid or duplicate FASTA identifier at line {line_number}: {path}"
                    )
                length = 0
            else:
                if identifier is None:
                    raise ValueError(
                        f"Sequence data before the first FASTA header at line {line_number}: {path}"
                    )
                length += len(line)
    if identifier is not None:
        if length == 0:
            raise ValueError(f"Empty FASTA sequence: {identifier}")
        lengths[identifier] = length
    if not lengths:
        raise ValueError(f"Input FASTA contains no records: {path}")
    return lengths


def validate_bam_references(bam_files, expected_lengths) -> None:
    try:
        import pysam
    except ImportError as error:
        raise RuntimeError(
            "pysam is required to verify that BAM references match the vRhyme FASTA"
        ) from error
    for bam in bam_files:
        try:
            with pysam.AlignmentFile(str(bam), "rb") as alignment:
                references = tuple(alignment.references)
                lengths = tuple(alignment.lengths)
        except Exception as error:
            raise RuntimeError(f"Cannot read BAM header {bam}: {error}") from error
        if len(references) != len(set(references)) or len(references) != len(lengths):
            raise ValueError(f"BAM header contains duplicate or incomplete SQ records: {bam}")
        observed_lengths = dict(zip(references, lengths))
        missing = sorted(set(expected_lengths) - set(observed_lengths))
        extra = sorted(set(observed_lengths) - set(expected_lengths))
        length_mismatches = sorted(
            identifier
            for identifier in set(expected_lengths) & set(observed_lengths)
            if expected_lengths[identifier] != observed_lengths[identifier]
        )
        if missing or extra or length_mismatches:
            mismatch_details = [
                f"{identifier}:FASTA={expected_lengths[identifier]},BAM={observed_lengths[identifier]}"
                for identifier in length_mismatches[:10]
            ]
            raise ValueError(
                f"BAM reference names and lengths do not exactly match the vRhyme input FASTA: "
                f"{bam}; missing={missing[:10]}; extra={extra[:10]}; "
                f"length_mismatches={mismatch_details}"
            )


def validate_coverage_table(path: Path, input_lengths: dict, minimum_length: int) -> None:
    with path.open(encoding="utf-8", newline="") as handle:
        rows = csv.reader(handle, delimiter="\t")
        try:
            header = next(rows)
        except StopIteration as error:
            raise ValueError(f"Coverage table is empty: {path}") from error
        if len(header) < 3:
            raise ValueError(
                "A vRhyme coverage table must contain a scaffold column and at least one "
                "average/stdev sample pair"
            )
        if (len(header) - 1) % 2:
            raise ValueError(
                "Coverage columns after the scaffold column must occur as average/stdev pairs"
            )
        for index in range(1, len(header), 2):
            if not header[index].startswith("avg_") or not header[index + 1].startswith("stdev_"):
                raise ValueError(
                    "Coverage sample columns must alternate as avg_SAMPLE and stdev_SAMPLE"
                )
            if header[index][4:] != header[index + 1][6:]:
                raise ValueError(
                    f"Coverage average/stdev sample names do not match: "
                    f"{header[index]!r}, {header[index + 1]!r}"
                )
        observed = set()
        for line_number, row in enumerate(rows, 2):
            if not row or all(not value.strip() for value in row):
                continue
            if len(row) != len(header):
                raise ValueError(
                    f"Coverage-table row {line_number} has {len(row)} columns; expected {len(header)}"
                )
            identifier = row[0].strip()
            if not identifier or identifier in observed:
                raise ValueError(
                    f"Empty or duplicate coverage-table scaffold at line {line_number}: {identifier!r}"
                )
            for value in row[1:]:
                try:
                    numeric = float(value)
                except ValueError as error:
                    raise ValueError(
                        f"Non-numeric coverage value at line {line_number}: {value!r}"
                    ) from error
                if not math.isfinite(numeric):
                    raise ValueError(
                        f"Non-finite coverage value at line {line_number}: {value!r}"
                    )
                if numeric < 0:
                    raise ValueError(
                        f"Negative coverage value at line {line_number}: {value!r}"
                    )
            observed.add(identifier)
    eligible = {
        identifier for identifier, length in input_lengths.items() if length >= minimum_length
    }
    missing = sorted(eligible - observed)
    unknown = sorted(observed - set(input_lengths))
    if missing or unknown:
        raise ValueError(
            "Coverage-table scaffolds are incompatible with the vRhyme FASTA; "
            f"missing_eligible={missing[:10]}; unknown={unknown[:10]}"
        )


ZERO_BIN_PATTERNS = (
    re.compile(r"\bno\s+(?:multi-scaffold\s+)?bins?\b", re.IGNORECASE),
    re.compile(r"\b(?:0|zero)\s+(?:best\s+)?bins?\b", re.IGNORECASE),
    re.compile(r"\bbins?\s+(?:identified|recovered|retained|selected)\s*[:=]\s*0\b", re.IGNORECASE),
)


def zero_bin_log_evidence(output_dir: Path) -> Path:
    logs = sorted(path for path in output_dir.glob("log_vRhyme_*.log") if path.is_file())
    if not logs:
        raise RuntimeError(
            "vRhyme exited successfully but produced no best-bin outputs and no main log; "
            "the run cannot be classified as a valid zero-bin result"
        )
    for log in logs:
        text = log.read_text(encoding="utf-8", errors="replace")
        if any(pattern.search(text) for pattern in ZERO_BIN_PATTERNS):
            return log
    raise RuntimeError(
        "vRhyme exited successfully but produced no best-bin outputs. Its main log does not "
        "contain explicit zero-bin evidence, so MetaVirome will not silently accept the run. "
        f"Inspected: {', '.join(str(path) for path in logs)}"
    )


def unique_output(path: Path, pattern: str, label: str) -> Path:
    matches = sorted(item for item in path.glob(pattern) if item.is_file())
    if len(matches) != 1:
        raise RuntimeError(
            f"Expected exactly one {label} matching {pattern!r} below {path}, "
            f"found {len(matches)}: {', '.join(item.name for item in matches) or 'none'}"
        )
    require_nonempty(matches[0], label)
    return matches[0]


def resolve_best_outputs(output_dir: Path):
    memberships = sorted(output_dir.glob("vRhyme_best_bins.*.membership.tsv"))
    summaries = sorted(output_dir.glob("vRhyme_best_bins.*.summary.tsv"))
    bins_dir = output_dir / "vRhyme_best_bins_fasta"
    bins_are_absent_or_empty = (
        not bins_dir.exists()
        or (bins_dir.is_dir() and not any(bins_dir.iterdir()))
    )
    if not memberships and not summaries and bins_are_absent_or_empty:
        evidence = zero_bin_log_evidence(output_dir)
        membership = output_dir / "vRhyme_best_bins.0.membership.tsv"
        summary = output_dir / "vRhyme_best_bins.0.summary.tsv"
        membership.write_text("bin\tscaffold\n", encoding="utf-8")
        summary.write_text("bin\tmembers\n", encoding="utf-8")
        bins_dir.mkdir(exist_ok=True)
        print(
            "vRhyme explicitly reported no multi-scaffold bins; created zero-bin outputs. "
            f"Evidence: {evidence}"
        )
        return membership, summary, bins_dir
    membership = unique_output(
        output_dir, "vRhyme_best_bins.*.membership.tsv", "best-bin membership table"
    )
    summary = unique_output(
        output_dir, "vRhyme_best_bins.*.summary.tsv", "best-bin summary table"
    )
    if not bins_dir.is_dir():
        raise RuntimeError(f"vRhyme best-bin FASTA directory is missing: {bins_dir}")
    return membership, summary, bins_dir


def file_record(path: Path, root: Path) -> dict:
    return {"path": str(path.relative_to(root)), "size": path.stat().st_size}


def write_completion_marker(output_dir: Path, membership: Path, summary: Path, bins_dir: Path) -> Path:
    bin_fastas = sorted(
        item
        for item in bins_dir.iterdir()
        if item.is_file() and item.suffix.lower() in (".fa", ".fna", ".fasta")
    )
    empty_fastas = [item for item in bin_fastas if item.stat().st_size == 0]
    if empty_fastas:
        raise RuntimeError(
            "Empty vRhyme bin FASTA files: " + ", ".join(str(item) for item in empty_fastas)
        )
    marker = output_dir / "MetaVirome_vRhyme.completed.json"
    temporary = marker.with_suffix(marker.suffix + ".tmp")
    temporary.write_text(
        json.dumps(
            {
                "status": "completed",
                "membership": file_record(membership, output_dir),
                "summary": file_record(summary, output_dir),
                "bin_fastas": [file_record(path, bins_dir) for path in bin_fastas],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    temporary.replace(marker)
    return marker


def main() -> int:
    args = parse_arguments()
    require_nonempty(args.input_votus, "Input viral FASTA")
    input_lengths = fasta_sequence_lengths(args.input_votus)
    if args.min_scaffold_length < 2000:
        raise ValueError("The minimum vRhyme scaffold length cannot be below 2000 bp")
    eligible_count = sum(length >= args.min_scaffold_length for length in input_lengths.values())
    if eligible_count == 0:
        if args.output_dir.exists() or args.output_dir.is_symlink():
            raise FileExistsError(f"vRhyme output already exists: {args.output_dir}")
        args.output_dir.mkdir(parents=True)
        membership = args.output_dir / "vRhyme_best_bins.0.membership.tsv"
        summary = args.output_dir / "vRhyme_best_bins.0.summary.tsv"
        bins_dir = args.output_dir / "vRhyme_best_bins_fasta"
        membership.write_text("bin\tscaffold\n", encoding="utf-8")
        summary.write_text("bin\tmembers\n", encoding="utf-8")
        bins_dir.mkdir()
        marker = write_completion_marker(args.output_dir, membership, summary, bins_dir)
        record = json.loads(marker.read_text(encoding="utf-8"))
        record.update({"tool_executed": False, "skip_reason": "no_eligible_scaffolds",
                       "minimum_scaffold_length": args.min_scaffold_length,
                       "input_sequences": len(input_lengths)})
        marker.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        print("SKIP: No scaffold meets the binning length threshold; vRhyme was not executed.")
        print("All input sequences remain available for the unbinned viral genome catalog.")
        return 0
    for bam in args.bam_files or []:
        require_nonempty(bam, "Input BAM")
    if args.bam_files:
        validate_bam_references(args.bam_files, input_lengths)
    if args.coverage_table is not None:
        require_nonempty(args.coverage_table, "Coverage table")
        validate_coverage_table(args.coverage_table, input_lengths, args.min_scaffold_length)
    if (args.proteins is None) != (args.genes is None):
        raise ValueError("Proteins and genes must be provided together")
    for path, label in ((args.proteins, "Protein FASTA"), (args.genes, "Gene FASTA")):
        if path is not None:
            require_nonempty(path, label)
    if args.output_dir.exists() or args.output_dir.is_symlink():
        raise FileExistsError(f"vRhyme output already exists: {args.output_dir}")
    executable = shutil.which("vRhyme")
    if executable is None:
        raise RuntimeError("vRhyme is unavailable in the selected Conda environment")
    required_programs = ["mmseqs"]
    if args.bam_files:
        required_programs.append("samtools")
    if args.proteins is None:
        required_programs.append("prodigal")
    missing_programs = [program for program in required_programs if shutil.which(program) is None]
    if missing_programs:
        raise RuntimeError(
            "Required vRhyme program dependencies are unavailable: "
            + ", ".join(missing_programs)
        )
    args.output_dir.parent.mkdir(parents=True, exist_ok=True)

    command = [
        "vRhyme",
        "-i",
        str(args.input_votus),
        "-o",
        str(args.output_dir),
        "-t",
        str(args.threads),
        "-l",
        str(args.min_scaffold_length),
        "--bin_size",
        str(args.bin_size),
        "--iter",
        str(args.iterations),
        "--red",
        str(args.max_redundant_proteins),
        "--cov",
        str(args.coverage_threshold),
        "--model",
        args.model,
        "--max_gc",
        str(args.max_gc),
        "--min_kmer",
        str(args.min_kmer),
        "--penalty_w",
        str(args.penalty_weight),
        "--penalty_n",
        str(args.penalty_number),
        "--mems",
        str(args.refine_members),
        "--prefix",
        args.prefix,
        "--verbose",
    ]
    if args.bam_files:
        command.extend(("-b", *(str(path) for path in args.bam_files)))
        command.extend(
            (
                "--read_id",
                str(args.read_identity),
                "--mask",
                str(args.mask),
                "--outliers",
                str(args.outliers),
            )
        )
    else:
        command.extend(("-c", str(args.coverage_table)))
    if args.proteins is not None:
        command.extend(("-p", str(args.proteins), "-g", str(args.genes)))
    if args.max_edges is not None:
        command.extend(("--max_edges", str(args.max_edges)))
    if args.keep_circular:
        command.append("--keep_circ")
    if args.speed:
        command.append("--speed")

    print(f"vRhyme executable: {executable}")
    print(f"Input viral sequences: {args.input_votus} ({args.input_votus.stat().st_size} bytes)")
    print(
        "Coverage source: "
        + (f"{len(args.bam_files)} BAM file(s)" if args.bam_files else str(args.coverage_table))
    )
    for bam in args.bam_files or []:
        print(f"Input BAM: {bam} ({bam.stat().st_size} bytes)")
    print(f"Threads: {args.threads}; iterations: {args.iterations}")
    print(f"Minimum scaffold length: {args.min_scaffold_length}")
    print(
        f"Eligible input sequences: {eligible_count}/{len(input_lengths)}; "
        f"shorter sequences retained for the later unbinned catalog: {len(input_lengths) - eligible_count}"
    )
    print(f"Command: {shlex.join(command)}")
    started = time.monotonic()
    result = subprocess.run(command, check=False)
    elapsed = time.monotonic() - started
    print(f"vRhyme exit code: {result.returncode}")
    print(f"vRhyme elapsed seconds: {elapsed:.3f}")
    if result.returncode != 0:
        raise RuntimeError(f"vRhyme failed with exit code {result.returncode}")
    if not args.output_dir.is_dir():
        raise RuntimeError(f"vRhyme did not create its output directory: {args.output_dir}")
    membership, summary, bins_dir = resolve_best_outputs(args.output_dir)
    marker = write_completion_marker(args.output_dir, membership, summary, bins_dir)
    print(f"Validated membership table: {membership}")
    print(f"Validated summary table: {summary}")
    print(f"Validated best-bin FASTA directory: {bins_dir}")
    print(f"Completion marker: {marker}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(1)
