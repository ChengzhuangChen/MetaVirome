#!/usr/bin/env python3
"""Validate, select, and stage MetaPop reference, BAM, and normalization inputs."""

import argparse
import gzip
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Dict, Iterable, List, Optional, Tuple


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reference", required=True, type=Path)
    parser.add_argument("--bam-files", required=True, nargs="+", type=Path)
    parser.add_argument("--bam-dir", required=True, type=Path)
    parser.add_argument("--reference-dir", required=True, type=Path)
    parser.add_argument("--norm-output", required=True, type=Path)
    parser.add_argument("--sample-output", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--norm-file", type=Path)
    parser.add_argument("--read-pair", nargs=3, action="append", default=[])
    parser.add_argument("--sample-file", type=Path)
    parser.add_argument("--sample-regex")
    parser.add_argument("--r-library", type=Path)
    parser.add_argument("--threads", type=int, default=1)
    return parser.parse_args()


def sample_id_from_bam(path: Path) -> str:
    name = path.name[:-4] if path.name.lower().endswith(".bam") else path.name
    for suffix in (".sorted", ".sort"):
        if name.lower().endswith(suffix):
            name = name[: -len(suffix)]
            break
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name) is None:
        raise ValueError(f"Unsupported sample ID derived from BAM filename: {path.name}")
    return name


def tool_version(command: str) -> Tuple[int, ...]:
    result = subprocess.run(
        [command, "--version"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    match = re.search(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?", result.stdout)
    if result.returncode != 0 or match is None:
        raise RuntimeError(f"Cannot determine {command} version: {result.stdout.strip()}")
    return tuple(int(value or 0) for value in match.groups())


def validate_metapop_environment(r_library: Optional[Path] = None) -> Dict[str, str]:
    required = ("metapop", "samtools", "bcftools", "prodigal", "Rscript")
    locations = {name: shutil.which(name) for name in required}
    missing = [name for name, path in locations.items() if path is None]
    if missing:
        raise FileNotFoundError(
            "Required MetaPop executables are missing: " + ", ".join(missing)
        )
    missing_python = [
        name for name in ("numpy", "pysam") if importlib.util.find_spec(name) is None
    ]
    if missing_python:
        raise ImportError(
            "Required MetaPop Python packages are missing: "
            + ", ".join(missing_python)
        )
    metapop_check = subprocess.run(
        [str(locations["metapop"]), "--help"],
        text=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        check=False,
    )
    if metapop_check.returncode != 0:
        raise RuntimeError(
            "The metapop executable failed its startup check: "
            + metapop_check.stderr.strip()
        )
    r_packages = (
        "doParallel", "data.table", "stringr", "ggplot2", "ggrepel",
        "cowplot", "vegan", "compositions", "pheatmap", "RColorBrewer",
        "bit64", "gggenes",
    )
    r_library_prefix = ""
    if r_library is not None:
        escaped_library = str(r_library.resolve()).replace("\\", "\\\\").replace("'", "\\'")
        r_library_prefix = f".libPaths(c('{escaped_library}',.libPaths()));"
    r_expression = (
        r_library_prefix
        + "required <- c(" + ",".join(f"'{name}'" for name in r_packages) + ");"
        "missing <- required[!vapply(required, requireNamespace, logical(1), quietly=TRUE)];"
        "if(length(missing)){cat(paste(missing, collapse=',')); quit(status=2)}"
    )
    r_check = subprocess.run(
        [str(locations["Rscript"]), "--vanilla", "-e", r_expression],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    if r_check.returncode != 0:
        details = r_check.stdout.strip() or "unknown R package check failure"
        raise RuntimeError(f"Required MetaPop R packages are missing: {details}")
    minimum = (1, 10, 0)
    versions = {
        "samtools": tool_version("samtools"),
        "bcftools": tool_version("bcftools"),
    }
    for name, version in versions.items():
        if version < minimum:
            raise RuntimeError(f"{name} >= 1.10 is required; found {version}")
    print("MetaPop environment preflight passed.")
    for name in required:
        print(f"Executable {name}: {locations[name]}")
    for name, version in versions.items():
        print(f"{name} version: {'.'.join(map(str, version))}")
    print("Python packages numpy and pysam: available")
    print("Required MetaPop R packages: available")
    return {name: str(path) for name, path in locations.items()}


def parse_fasta(path: Path) -> Dict[str, int]:
    sequences: Dict[str, int] = {}
    current: Optional[str] = None
    length = 0
    with path.open("r", encoding="utf-8") as handle:
        for line_number, raw in enumerate(handle, 1):
            line = raw.strip()
            if not line:
                continue
            if line.startswith(">"):
                if current is not None:
                    sequences[current] = length
                current = line[1:].split()[0] if line[1:].split() else ""
                if not current:
                    raise ValueError(f"Empty FASTA identifier at line {line_number}: {path}")
                if current in sequences:
                    raise ValueError(f"Duplicate FASTA identifier: {current}")
                length = 0
            else:
                if current is None:
                    raise ValueError(f"Sequence data occurs before the first header: {path}")
                invalid = set(line.upper()) - set("ACGTN")
                if invalid:
                    raise ValueError(
                        f"MetaPop supports only A/C/G/T/N sequence characters; "
                        f"unsupported characters for {current}: {''.join(sorted(invalid))}"
                    )
                length += len(line)
    if current is not None:
        sequences[current] = length
    if not sequences:
        raise ValueError(f"No FASTA records were found: {path}")
    empty = [name for name, size in sequences.items() if size == 0]
    if empty:
        raise ValueError("Empty FASTA sequences: " + ", ".join(empty[:10]))
    return sequences


def write_normalized_fasta(source: Path, destination: Path) -> Dict[str, int]:
    """Write an uppercase, one-sequence-line-per-record FASTA atomically."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".tmp")
    if temporary.exists() or temporary.is_symlink():
        temporary.unlink()

    sequences: Dict[str, int] = {}
    current_id: Optional[str] = None
    current_header: Optional[str] = None
    sequence_parts: List[str] = []

    def write_record(handle) -> None:
        if current_id is None or current_header is None:
            return
        if not sequence_parts:
            raise ValueError(f"Empty FASTA sequence: {current_id}")
        sequence = "".join(sequence_parts).upper()
        sequences[current_id] = len(sequence)
        handle.write(f">{current_header}\n{sequence}\n")

    try:
        with source.open("r", encoding="utf-8") as input_handle, temporary.open(
            "w", encoding="utf-8", newline="\n"
        ) as output_handle:
            for line_number, raw in enumerate(input_handle, 1):
                line = raw.strip()
                if not line:
                    continue
                if line.startswith(">"):
                    write_record(output_handle)
                    header = line[1:].strip()
                    identifier = header.split()[0] if header.split() else ""
                    if not identifier:
                        raise ValueError(
                            f"Empty FASTA identifier at line {line_number}: {source}"
                        )
                    if identifier in sequences:
                        raise ValueError(f"Duplicate FASTA identifier: {identifier}")
                    current_id = identifier
                    current_header = header
                    sequence_parts = []
                    continue
                if current_id is None:
                    raise ValueError(
                        f"Sequence data occurs before the first header: {source}"
                    )
                normalized_line = line.upper()
                invalid = set(normalized_line) - set("ACGTN")
                if invalid:
                    raise ValueError(
                        "MetaPop supports only A/C/G/T/N sequence characters; "
                        f"unsupported characters for {current_id}: "
                        f"{''.join(sorted(invalid))}"
                    )
                sequence_parts.append(normalized_line)
            write_record(output_handle)

        if not sequences:
            raise ValueError(f"No FASTA records were found: {source}")
        temporary.replace(destination)
    except Exception:
        if temporary.exists() or temporary.is_symlink():
            temporary.unlink()
        raise
    return sequences


def bam_header(path: Path) -> Dict[str, int]:
    quickcheck = subprocess.run(
        ["samtools", "quickcheck", "-v", str(path)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    if quickcheck.returncode != 0:
        raise RuntimeError(
            f"samtools quickcheck failed for {path}: {quickcheck.stdout.strip()}"
        )
    result = subprocess.run(
        ["samtools", "view", "-H", str(path)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Cannot read BAM header for {path}: {result.stderr.strip()}")
    references: Dict[str, int] = {}
    for line in result.stdout.splitlines():
        if not line.startswith("@SQ\t"):
            continue
        values = {}
        for field in line.split("\t")[1:]:
            if ":" in field:
                key, value = field.split(":", 1)
                values[key] = value
        if "SN" in values and "LN" in values:
            references[values["SN"]] = int(values["LN"])
    if not references:
        raise ValueError(f"BAM header contains no @SQ reference records: {path}")
    return references


def validate_bam_reference(path: Path, reference: Dict[str, int]) -> None:
    observed = bam_header(path)
    missing = sorted(set(reference) - set(observed))
    extra = sorted(set(observed) - set(reference))
    mismatched = sorted(
        name for name in set(reference) & set(observed)
        if reference[name] != observed[name]
    )
    if missing or extra or mismatched:
        details = []
        if missing:
            details.append("missing=" + ",".join(missing[:10]))
        if extra:
            details.append("extra=" + ",".join(extra[:10]))
        if mismatched:
            details.append("length_mismatch=" + ",".join(mismatched[:10]))
        raise ValueError(
            f"BAM reference does not exactly match the input vOTU FASTA ({path}): "
            + "; ".join(details)
        )


def read_selected_samples(path: Optional[Path]) -> Optional[set]:
    if path is None:
        return None
    selected = set()
    with path.open("r", encoding="utf-8-sig") as handle:
        for raw in handle:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            sample = line.split()[0]
            if sample in selected:
                raise ValueError(f"Duplicate sample ID in sample file: {sample}")
            selected.add(sample)
    if not selected:
        raise ValueError(f"Sample file contains no IDs: {path}")
    return selected


def parse_norm_file(path: Path) -> Dict[str, float]:
    counts: Dict[str, float] = {}
    with path.open("r", encoding="utf-8-sig") as handle:
        for line_number, raw in enumerate(handle, 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            fields = line.split("\t")
            if len(fields) != 2:
                raise ValueError(
                    f"Normalization line {line_number} must have exactly two tab-separated fields"
                )
            sample = fields[0].strip()
            if sample in counts:
                raise ValueError(f"Duplicate normalization sample: {sample}")
            try:
                value = float(fields[1])
            except ValueError as error:
                raise ValueError(
                    f"Invalid normalization count at line {line_number}: {fields[1]}"
                ) from error
            if value <= 0:
                raise ValueError(f"Normalization count must be positive for sample {sample}")
            counts[sample] = value
    if not counts:
        raise ValueError(f"Normalization file contains no records: {path}")
    return counts


def count_fastq_records(path: Path) -> int:
    opener = gzip.open if path.name.lower().endswith(".gz") else open
    line_count = 0
    with opener(path, "rb") as handle:
        for _ in handle:
            line_count += 1
    if line_count == 0 or line_count % 4:
        raise ValueError(
            f"FASTQ line count is empty or not divisible by four: {path} ({line_count})"
        )
    return line_count // 4


def link_file(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() or destination.is_symlink():
        destination.unlink()
    os.symlink(source.resolve(), destination)


def find_bam_index(path: Path) -> Optional[Path]:
    candidates = (Path(str(path) + ".bai"), path.with_suffix(".bai"))
    return next(
        (candidate for candidate in candidates if candidate.is_file() and candidate.stat().st_size > 0),
        None,
    )


def write_tsv(path: Path, rows: Iterable[Tuple[object, ...]]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        for row in rows:
            handle.write("\t".join(str(value) for value in row) + "\n")
    temporary.replace(path)


def main() -> None:
    args = parse_args()
    if args.threads < 1:
        raise ValueError("threads must be positive")
    validate_metapop_environment(args.r_library)
    reference = args.reference.resolve()
    reference_records = parse_fasta(reference)
    bams = {sample_id_from_bam(path): path.resolve() for path in args.bam_files}
    if len(bams) != len(args.bam_files):
        raise ValueError("BAM filenames produce duplicate sample IDs")

    selected_file = read_selected_samples(args.sample_file)
    pattern = re.compile(args.sample_regex) if args.sample_regex else None
    available = set(bams)
    selected = set(available)
    if selected_file is not None:
        unknown = sorted(selected_file - available)
        if unknown:
            raise ValueError(
                "Sample file contains IDs without BAM files: " + ", ".join(unknown)
            )
        selected &= selected_file
    if pattern is not None:
        selected = {sample for sample in selected if pattern.search(sample)}
    if not selected:
        raise ValueError("Sample selection retained no BAM files")

    read_pairs = {
        values[0]: (Path(values[1]).resolve(), Path(values[2]).resolve())
        for values in args.read_pair
    }
    if len(read_pairs) != len(args.read_pair):
        raise ValueError("Read-pair arguments contain duplicate sample IDs")
    if args.norm_file is not None:
        normalization = parse_norm_file(args.norm_file.resolve())
        missing = sorted(selected - set(normalization))
        if missing:
            raise ValueError(
                "Normalization file is missing selected samples: " + ", ".join(missing)
            )
        normalization_source = str(args.norm_file.resolve())
    elif read_pairs:
        missing = sorted(selected - set(read_pairs))
        if missing:
            raise ValueError(
                "Paired reads are missing for normalization samples: " + ", ".join(missing)
            )
        normalization = {}
        for sample in sorted(selected, key=str.casefold):
            read1, read2 = read_pairs[sample]
            count1 = count_fastq_records(read1)
            count2 = count_fastq_records(read2)
            if count1 != count2:
                raise ValueError(
                    f"Paired FASTQ record counts differ for {sample}: R1={count1}, R2={count2}"
                )
            normalization[sample] = float(count1 + count2)
        normalization_source = "paired FASTQ record counts"
    else:
        normalization = {}
        normalization_source = None

    args.bam_dir.mkdir(parents=True, exist_ok=True)
    args.reference_dir.mkdir(parents=True, exist_ok=True)
    args.norm_output.parent.mkdir(parents=True, exist_ok=True)
    staged_reference = args.reference_dir / "vOTUs.fasta"
    staged_records = write_normalized_fasta(reference, staged_reference)
    verified_staged_records = parse_fasta(staged_reference)
    if staged_records != reference_records or verified_staged_records != reference_records:
        raise RuntimeError(
            "Normalized MetaPop reference does not match the source FASTA IDs and lengths"
        )
    reference_entries = sorted(args.reference_dir.iterdir())
    if reference_entries != [staged_reference]:
        raise RuntimeError(
            "MetaPop reference directory must contain only the normalized vOTUs.fasta: "
            + ", ".join(str(path) for path in reference_entries)
        )

    sample_rows: List[Tuple[object, ...]] = [
        ("sample_id", "source_bam", "staged_bam", "read1", "read2", "normalization_count")
    ]
    manifest_samples = []
    for sample in sorted(selected, key=str.casefold):
        source_bam = bams[sample]
        validate_bam_reference(source_bam, reference_records)
        staged_bam = args.bam_dir / f"{sample}.bam"
        link_file(source_bam, staged_bam)
        source_index = find_bam_index(source_bam)
        read1, read2 = read_pairs.get(sample, ("", ""))
        value = normalization.get(sample)
        formatted = "" if value is None else int(value) if value.is_integer() else value
        sample_rows.append((sample, source_bam, staged_bam, read1, read2, formatted))
        manifest_samples.append(
            {
                "sample_id": sample,
                "source_bam": str(source_bam),
                "staged_bam": str(staged_bam),
                "source_bam_index_available": source_index is not None,
                "normalization_count": formatted,
            }
        )

    if normalization:
        write_tsv(
            args.norm_output,
            (
                (
                    sample,
                    int(normalization[sample])
                    if normalization[sample].is_integer()
                    else normalization[sample],
                )
                for sample in sorted(selected, key=str.casefold)
            ),
        )
    elif args.norm_output.exists() or args.norm_output.is_symlink():
        args.norm_output.unlink()
    write_tsv(args.sample_output, sample_rows)
    manifest = {
        "status": "completed",
        "reference": str(reference),
        "staged_reference": str(staged_reference.resolve()),
        "staged_reference_format": "uppercase; one sequence line per FASTA record",
        "reference_records": len(reference_records),
        "normalization_source": normalization_source,
        "sample_file": str(args.sample_file.resolve()) if args.sample_file else None,
        "sample_regex": args.sample_regex,
        "samples": manifest_samples,
    }
    temporary = args.manifest.with_suffix(args.manifest.suffix + ".tmp")
    temporary.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    temporary.replace(args.manifest)
    print(f"Validated and staged {len(selected)} MetaPop sample(s).")
    print(f"Reference sequences: {len(reference_records)}")
    print(f"Normalized MetaPop reference: {staged_reference}")
    print("Reference format: uppercase; one sequence line per FASTA record")
    print(f"Normalization source: {normalization_source or 'not requested'}")


if __name__ == "__main__":
    main()
