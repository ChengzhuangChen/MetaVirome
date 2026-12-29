"""Collect assemblies and check reference-free MetaQUAST reports."""

import csv
from pathlib import Path
from typing import Tuple

from ..core.executor import CommandSpec
from ..votus_mapping.workflow import SAMPLE_ID_PATTERN


def discover_assemblies(source: Path) -> Tuple[Path, ...]:
    candidates = sorted(source.iterdir()) if source.is_dir() else [source]
    files = tuple(path.absolute() for path in candidates
                  if path.is_file() and path.suffix.lower() in {".fa", ".fasta", ".fna"})
    if not files:
        raise ValueError(f"No uncompressed .fa, .fasta or .fna files found in {source}")
    return files


def assembly_labels(files: Tuple[Path, ...]) -> Tuple[str, ...]:
    labels = tuple(path.stem.removesuffix(".contigs") for path in files)
    for label in labels:
        if not SAMPLE_ID_PATTERN.fullmatch(label):
            raise ValueError(f"Invalid assembly label {label!r}. Use letters, digits, dots, underscores or hyphens.")
    if len(set(label.casefold() for label in labels)) != len(labels):
        raise ValueError("Duplicate assembly labels. Give each FASTA a unique sample name.")
    return labels


def assessment_command(files: Tuple[Path, ...], environment: Path, output: Path,
                       threads: int, minimum: int) -> CommandSpec:
    reports = output / "metaquast"
    return CommandSpec(
        name="MetaQUAST assessment",
        environment=environment,
        argv=("metaquast", "--max-ref-number", "0", "--min-contig", str(minimum),
              "--threads", str(threads), "--output-dir", str(reports),
              "--labels", ",".join(assembly_labels(files)), *map(str, files)),
        work_dir=output,
        log_file=output / "logs" / "metaquast.log",
        expected_outputs=(reports / "report.tsv", reports / "report.html"),
    )


def validate_reports(command: CommandSpec, files: Tuple[Path, ...]) -> None:
    tsv, html = command.expected_outputs
    for path in (tsv, html):
        if not path.is_file() or not path.stat().st_size:
            raise RuntimeError(f"Missing or empty MetaQUAST report: {path}")
    with tsv.open(encoding="utf-8-sig", newline="") as handle:
        rows = csv.reader(handle, delimiter="\t")
        header = next(rows, [])
        if (not header or header[0] != "Assembly" or
                sorted(header[1:]) != sorted(assembly_labels(files))):
            raise RuntimeError(f"MetaQUAST did not report all assemblies. Check --metaquast-min-contig and {tsv}")
        if not any(row and row[0] == "N50" and len(row) == len(header) for row in rows):
            raise RuntimeError(f"Incomplete MetaQUAST report (missing N50): {tsv}")
