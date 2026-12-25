#!/usr/bin/env python3
"""Run GTDB-Tk classify_wf inside the Virome-gtdb-tk environment."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Dict, Iterable, List, Sequence, Tuple


SUPPORTED_SUFFIXES = (".fa", ".fasta", ".fna")


def parse_arguments(argv: Sequence[str] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Classify custom MAGs with GTDB-Tk and create one combined summary."
        )
    )
    parser.add_argument("--genome-dir", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--db-dir", required=True, type=Path)
    parser.add_argument("--cpus", type=int, default=8)
    parser.add_argument("--prefix", default="gtdbtk")
    parser.add_argument(
        "--full-tree",
        "--full_tree",
        action="store_true",
        help="Use the unsplit bacterial tree; requires more than 320 GB RAM.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Ask GTDB-Tk to continue if classification fails for one genome.",
    )
    return parser.parse_args(argv)


def discover_genomes(genome_dir: Path) -> List[Path]:
    if not genome_dir.is_dir():
        raise FileNotFoundError(f"MAG directory does not exist: {genome_dir}")
    genomes = sorted(
        path.resolve()
        for path in genome_dir.iterdir()
        if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES
    )
    if not genomes:
        suffix_text = ", ".join(SUPPORTED_SUFFIXES)
        raise ValueError(f"No MAG files found; supported suffixes: {suffix_text}")
    return genomes


def genome_identifier(path: Path) -> str:
    identifier = re.sub(r"[^A-Za-z0-9_.-]+", "_", path.stem).strip("_.-")
    if not identifier:
        raise ValueError(f"Cannot derive a valid genome identifier from: {path.name}")
    return identifier


def write_batch_file(genomes: Iterable[Path], batch_file: Path) -> Dict[str, Path]:
    genome_map: Dict[str, Path] = {}
    lines = []
    for genome in genomes:
        identifier = genome_identifier(genome)
        if identifier in genome_map:
            raise ValueError(
                f"Duplicate GTDB genome identifier '{identifier}' from "
                f"{genome_map[identifier].name} and {genome.name}"
            )
        genome_map[identifier] = genome
        lines.append(f"{genome}\t{identifier}\n")
    batch_file.write_text("".join(lines), encoding="utf-8")
    return genome_map


def build_command(args: argparse.Namespace, batch_file: Path) -> List[str]:
    command = [
        "gtdbtk",
        "classify_wf",
        "--batchfile",
        str(batch_file),
        "--out_dir",
        str(args.out_dir),
        "--prefix",
        args.prefix,
        "--cpus",
        str(args.cpus),
    ]
    if args.full_tree:
        command.append("--full_tree")
    if args.force:
        command.append("--force")
    return command


def combine_summaries(out_dir: Path, prefix: str) -> Tuple[Path, List[Path]]:
    summary_files = [
        out_dir / f"{prefix}.bac120.summary.tsv",
        out_dir / f"{prefix}.ar53.summary.tsv",
    ]
    existing = [path for path in summary_files if path.is_file()]
    if not existing:
        raise RuntimeError(
            "GTDB-Tk completed without bac120 or ar53 summary output."
        )

    combined_file = out_dir / f"{prefix}.combined.summary.tsv"
    header = None
    output_lines: List[str] = []
    for summary_file in existing:
        lines = summary_file.read_text(encoding="utf-8").splitlines()
        if not lines:
            continue
        if header is None:
            header = lines[0]
            output_lines.append(header)
        elif lines[0] != header:
            raise RuntimeError(
                f"GTDB summary columns differ between domains: {summary_file}"
            )
        output_lines.extend(line for line in lines[1:] if line)
    if header is None:
        raise RuntimeError("GTDB-Tk summary files are empty.")
    combined_file.write_text("\n".join(output_lines) + "\n", encoding="utf-8")
    return combined_file, existing


def write_manifest(path: Path, content: Dict[str, object]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(content, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def main(argv: Sequence[str] = None) -> int:
    args = parse_arguments(argv)
    if args.cpus < 1:
        raise ValueError("--cpus must be at least 1")
    if not args.db_dir.is_dir():
        raise FileNotFoundError(f"GTDB-Tk database does not exist: {args.db_dir}")
    if args.out_dir.exists():
        if not args.out_dir.is_dir():
            raise NotADirectoryError(
                f"GTDB output path is not a directory: {args.out_dir}"
            )
        if any(args.out_dir.iterdir()):
            raise FileExistsError(
                f"GTDB output directory is not empty: {args.out_dir}"
            )

    genomes = discover_genomes(args.genome_dir)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    batch_file = args.out_dir / "metavirome_gtdbtk.batchfile.tsv"
    log_file = args.out_dir / "metavirome_gtdbtk.log"
    manifest_file = args.out_dir / "metavirome_gtdbtk.run.json"
    genome_map = write_batch_file(genomes, batch_file)
    command = build_command(args, batch_file)

    started_at = datetime.now(timezone.utc)
    manifest: Dict[str, object] = {
        "command": command,
        "genome_dir": str(args.genome_dir.resolve()),
        "database_dir": str(args.db_dir.resolve()),
        "out_dir": str(args.out_dir.resolve()),
        "genomes": {key: str(value) for key, value in genome_map.items()},
        "started_at": started_at.isoformat(),
        "status": "running",
    }
    write_manifest(manifest_file, manifest)

    environment = dict(os.environ)
    environment["GTDBTK_DATA_PATH"] = str(args.db_dir.resolve())
    with log_file.open("w", encoding="utf-8") as log_handle:
        log_handle.write("$ " + " ".join(command) + "\n")
        log_handle.flush()
        try:
            result = subprocess.run(
                command,
                cwd=args.out_dir,
                env=environment,
                stdout=log_handle,
                stderr=subprocess.STDOUT,
                text=True,
                check=False,
            )
        except FileNotFoundError as error:
            raise RuntimeError(
                "gtdbtk executable was not found in the active environment"
            ) from error

    manifest["finished_at"] = datetime.now(timezone.utc).isoformat()
    manifest["return_code"] = result.returncode
    if result.returncode != 0:
        manifest["status"] = "failed"
        write_manifest(manifest_file, manifest)
        raise RuntimeError(
            f"GTDB-Tk failed with exit code {result.returncode}; see {log_file}"
        )

    combined_file, source_summaries = combine_summaries(args.out_dir, args.prefix)
    manifest.update(
        {
            "status": "completed",
            "summary_files": [str(path) for path in source_summaries],
            "combined_summary": str(combined_file),
        }
    )
    write_manifest(manifest_file, manifest)
    print(combined_file)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"GTDB-Tk wrapper error: {error}", file=sys.stderr)
        raise SystemExit(1)
