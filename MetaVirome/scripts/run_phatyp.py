#!/usr/bin/env python3
"""Run the PhaBOX2 PhaTYP task and publish one validated raw result table."""

import argparse
import csv
from importlib import metadata
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys


ID_COLUMNS = {
    "votu_id",
    "contig_id",
    "accession",
    "header",
    "seq_name",
    "sequence_id",
    "id",
    "name",
}
LIFESTYLE_COLUMNS = {
    "possible_lifestyle",
    "lifestyle",
    "phatyp",
    "type",
    "predicted_lifestyle",
    "prediction",
    "pred",
    "class",
    "label",
}
RESERVED_MIDFOLDER_ROOTS = {
    "final_prediction",
    "filtered_contigs.fa",
}


def normalize_column(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")


def version_pair(value: str):
    match = re.match(r"^(\d+)\.(\d+)", value)
    return (int(match.group(1)), int(match.group(2))) if match else (0, 0)


def read_fasta_ids(path: Path, label: str):
    """Read unique, nonempty FASTA records and return their first-token IDs."""
    identifiers = []
    seen = set()
    current = None
    sequence_length = 0

    def finish_record():
        if current is not None and sequence_length == 0:
            raise ValueError(f"{label} contains an empty FASTA record: {current}")

    with path.open(encoding="utf-8", errors="replace") as handle:
        for line_number, raw_line in enumerate(handle, 1):
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith(">"):
                finish_record()
                header = line[1:].strip()
                current = header.split()[0] if header else ""
                if not current:
                    raise ValueError(
                        f"{label} has an empty FASTA identifier at line {line_number}"
                    )
                if current in seen:
                    raise ValueError(f"{label} contains a duplicate FASTA ID: {current}")
                seen.add(current)
                identifiers.append(current)
                sequence_length = 0
            else:
                if current is None:
                    raise ValueError(
                        f"{label} has sequence data before its first FASTA header"
                    )
                sequence_length += len("".join(line.split()))
    finish_record()
    if not identifiers:
        raise ValueError(f"{label} contains no FASTA records: {path}")
    return identifiers


def validate_protein_mapping(input_votus: Path, proteins: Path):
    """Validate PhaBOX2's final-underscore protein-to-contig ID mapping."""
    votu_ids = set(read_fasta_ids(input_votus, "Input vOTU FASTA"))
    protein_ids = read_fasta_ids(proteins, "PhaTYP protein FASTA")
    mapped = []
    unmatched = []
    malformed = []
    for protein_id in protein_ids:
        if "_" not in protein_id or not protein_id.rsplit("_", 1)[1]:
            malformed.append(protein_id)
            continue
        contig_id = protein_id.rsplit("_", 1)[0]
        if contig_id in votu_ids:
            mapped.append(protein_id)
        else:
            unmatched.append(protein_id)
    if not mapped:
        examples = malformed[:3] + unmatched[:3]
        raise ValueError(
            "No provided protein IDs map to the input vOTUs using PhaBOX2's "
            "<vOTU_ID>_<ORF_ID> rule. Example protein IDs: "
            + ", ".join(examples)
        )
    return {
        "total": len(protein_ids),
        "mapped": len(mapped),
        "unmatched": len(unmatched),
        "malformed": len(malformed),
    }


def validate_midfolder(value: str) -> None:
    """Keep PhaBOX2 intermediates below output and away from reserved outputs."""
    midfolder = Path(value)
    if (
        midfolder.is_absolute()
        or value.strip() in ("", ".")
        or ".." in midfolder.parts
    ):
        raise ValueError(
            "PhaTYP midfolder must be a safe relative path below the output directory"
        )
    first_part = midfolder.parts[0].lower()
    if first_part in RESERVED_MIDFOLDER_ROOTS:
        raise ValueError(
            "PhaTYP midfolder conflicts with a reserved PhaBOX2 output path: "
            f"{first_part}"
        )


def check_runtime_compatibility() -> None:
    try:
        torch_version = metadata.version("torch")
        transformers_version = metadata.version("transformers")
    except metadata.PackageNotFoundError as error:
        raise RuntimeError(
            "PhaTYP requires both torch and transformers in Virome-phabox2"
        ) from error
    print(f"torch={torch_version}")
    print(f"transformers={transformers_version}")
    if version_pair(torch_version) < (2, 6):
        raise RuntimeError(
            "PhaTYP runtime requires torch >= 2.6 with current transformers security checks; "
            f"found torch {torch_version}"
        )
    if version_pair(transformers_version) >= (5, 0):
        raise RuntimeError(
            "PhaBOX2/PhaTYP is not compatible with transformers >= 5; "
            f"found transformers {transformers_version}. Use a compatible 4.x release."
        )


def table_has_lifestyle_columns(path: Path) -> bool:
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            first_line = handle.readline().strip()
    except OSError:
        return False
    if not first_line:
        return False
    delimiter = "\t" if "\t" in first_line else ","
    fields = next(csv.reader([first_line], delimiter=delimiter), [])
    normalized = {normalize_column(value) for value in fields}
    return bool(normalized & ID_COLUMNS) and bool(normalized & LIFESTYLE_COLUMNS)


def find_result_table(output_dir: Path, explicit: Path = None) -> Path:
    if explicit is not None:
        candidate = explicit if explicit.is_absolute() else output_dir / explicit
        if not candidate.is_file() or candidate.stat().st_size == 0:
            raise FileNotFoundError(f"Configured PhaTYP result table is missing or empty: {candidate}")
        if not table_has_lifestyle_columns(candidate):
            raise RuntimeError(
                f"Configured PhaTYP result table has no recognized ID/lifestyle columns: {candidate}"
            )
        return candidate

    official_result = output_dir / "final_prediction" / "phatyp_prediction.tsv"
    if (
        official_result.is_file()
        and official_result.stat().st_size > 0
        and table_has_lifestyle_columns(official_result)
    ):
        return official_result.resolve()

    candidates = []
    for pattern in ("*.csv", "*.tsv", "*.txt"):
        candidates.extend(output_dir.rglob(pattern))
    valid = sorted(
        {
            path.resolve()
            for path in candidates
            if path.is_file()
            and path.stat().st_size > 0
            and table_has_lifestyle_columns(path)
        }
    )
    if len(valid) != 1:
        raise RuntimeError(
            "Expected exactly one PhaTYP table with recognized ID and lifestyle columns; "
            f"found {len(valid)}. Use --result-file to select it explicitly. "
            f"Candidates: {', '.join(str(path) for path in valid[:10])}"
        )
    return valid[0]


def parse_arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--threads", required=True, type=int)
    parser.add_argument("--min-length", type=int, default=5000)
    parser.add_argument("--proteins", type=Path)
    parser.add_argument("--midfolder")
    parser.add_argument("--protein-coverage", type=float)
    parser.add_argument("--raw-result-copy", required=True, type=Path)
    parser.add_argument("--result-file", type=Path)
    parser.add_argument("--skip-runtime-check", action="store_true")
    return parser.parse_args()


def build_command(args, executable: str):
    """Build the official PhaBOX2 PhaTYP command from validated arguments."""
    command = [
        executable,
        "--task",
        "phatyp",
        "--contigs",
        str(args.input),
        "--outpth",
        str(args.output_dir),
        "--dbdir",
        str(args.database),
        "--threads",
        str(args.threads),
        "--len",
        str(args.min_length),
    ]
    if args.proteins is not None:
        command.extend(("--proteins", str(args.proteins)))
    if args.midfolder is not None:
        command.extend(("--midfolder", args.midfolder))
    if args.protein_coverage is not None:
        command.extend(("--cov", str(args.protein_coverage)))
    return command


def main() -> int:
    args = parse_arguments()
    if not args.input.is_file() or args.input.stat().st_size == 0:
        raise FileNotFoundError(f"Input vOTU FASTA is missing or empty: {args.input}")
    if not args.database.is_dir():
        raise FileNotFoundError(f"PhaBOX2 database directory is missing: {args.database}")
    if args.threads < 1:
        raise ValueError("PhaTYP threads must be positive")
    if args.min_length < 1000:
        raise ValueError("PhaTYP minimum length must be at least 1000 bp")
    if args.proteins is not None and (
        not args.proteins.is_file() or args.proteins.stat().st_size == 0
    ):
        raise FileNotFoundError(
            f"Provided PhaTYP protein FASTA is missing or empty: {args.proteins}"
        )
    protein_mapping = None
    if args.proteins is not None:
        protein_mapping = validate_protein_mapping(args.input, args.proteins)
    if args.midfolder is not None:
        validate_midfolder(args.midfolder)
    if args.protein_coverage is not None and not 0 <= args.protein_coverage <= 100:
        raise ValueError("PhaTYP protein coverage must be between 0 and 100")
    executable = shutil.which("phabox2")
    if executable is None:
        raise FileNotFoundError("The phabox2 executable is unavailable in Virome-phabox2")
    if not args.skip_runtime_check:
        check_runtime_compatibility()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    command = build_command(args, executable)
    print(f"PhaTYP input FASTA: {args.input}")
    print(f"PhaTYP output directory: {args.output_dir}")
    print(f"PhaBOX2 database: {args.database}")
    print(f"PhaTYP minimum length: {args.min_length}")
    print(f"PhaTYP provided proteins: {args.proteins or 'not provided'}")
    if protein_mapping is not None:
        print(
            "PhaTYP protein ID mapping: "
            f"total={protein_mapping['total']}, mapped={protein_mapping['mapped']}, "
            f"unmatched={protein_mapping['unmatched']}, "
            f"malformed={protein_mapping['malformed']}"
        )
    print(f"PhaTYP intermediate folder: {args.midfolder or 'PhaBOX2 default'}")
    print(
        "PhaTYP DIAMOND query/subject coverage: "
        f"{args.protein_coverage if args.protein_coverage is not None else 'PhaBOX2 default'}"
    )
    print("Command: " + shlex.join(command))
    result = subprocess.run(command, check=False)
    print(f"PhaTYP exit code: {result.returncode}")
    if result.returncode != 0:
        raise RuntimeError(f"PhaTYP failed with exit code {result.returncode}")
    source = find_result_table(args.output_dir, args.result_file)
    args.raw_result_copy.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.raw_result_copy.with_suffix(args.raw_result_copy.suffix + ".tmp")
    shutil.copyfile(source, temporary)
    temporary.replace(args.raw_result_copy)
    print(f"Detected PhaTYP result table: {source}")
    print(f"Canonical raw PhaTYP table: {args.raw_result_copy}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(1)
