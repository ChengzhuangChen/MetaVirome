#!/usr/bin/env python3
"""Run and validate MMseqs2 nucleotide vOTU clustering."""

import argparse
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import time


def require_nonempty_file(path: Path, label: str) -> None:
    if not path.is_file():
        raise FileNotFoundError(f"{label} does not exist: {path}")
    if path.stat().st_size == 0:
        raise ValueError(f"{label} is empty: {path}")


def count_fasta_records(path: Path) -> int:
    count = 0
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.startswith(">"):
                count += 1
    return count


def safe_remove_tmp(path: Path) -> None:
    resolved = path.resolve()
    filesystem_root = Path(resolved.anchor).resolve()
    if resolved in (filesystem_root, Path.home().resolve()):
        raise ValueError(f"Refusing to remove unsafe MMseqs2 temporary path: {resolved}")
    if resolved.is_dir():
        shutil.rmtree(resolved)
    elif resolved.exists() or resolved.is_symlink():
        resolved.unlink()


def parse_arguments():
    parser = argparse.ArgumentParser(
        description="Cluster filtered viral sequences into nucleotide vOTUs with MMseqs2."
    )
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output-prefix", required=True, type=Path)
    parser.add_argument("--tmp-dir", required=True, type=Path)
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--min-seq-id", type=float, default=0.95)
    parser.add_argument("--coverage", type=float, default=0.85)
    parser.add_argument("--cov-mode", type=int, default=1)
    parser.add_argument("--cluster-mode", type=int, default=2)
    parser.add_argument("--evalue", type=float, default=1e-5)
    parser.add_argument("--no-cluster-reassign", action="store_true")
    parser.add_argument("--sensitivity", type=float)
    parser.add_argument("--kmer-size", type=int)
    parser.add_argument("--max-seqs", type=int)
    parser.add_argument("--seq-id-mode", type=int)
    parser.add_argument("--min-aln-len", type=int)
    parser.add_argument("--cluster-steps", type=int)
    parser.add_argument("--single-step-clustering", action="store_true")
    parser.add_argument("--split-memory-limit")
    parser.add_argument("--db-load-mode", type=int)
    parser.add_argument("--mask-mode", type=int)
    parser.add_argument("--mask-lower-case", type=int)
    parser.add_argument("--verbosity", type=int, default=2)
    parser.add_argument("--keep-tmp", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_arguments()
    require_nonempty_file(args.input, "Filtered viral FASTA")
    if args.threads < 1:
        raise ValueError("MMseqs2 threads must be positive")
    if not 0 <= args.min_seq_id <= 1:
        raise ValueError("MMseqs2 minimum sequence identity must be between 0 and 1")
    if not 0 <= args.coverage <= 1:
        raise ValueError("MMseqs2 coverage must be between 0 and 1")
    if args.cov_mode not in range(0, 6):
        raise ValueError("MMseqs2 cov-mode must be between 0 and 5")
    if args.cluster_mode not in range(0, 4):
        raise ValueError("MMseqs2 cluster-mode must be between 0 and 3")
    if args.evalue <= 0:
        raise ValueError("MMseqs2 E-value must be positive")
    if args.sensitivity is not None and not 1.0 <= args.sensitivity <= 7.5:
        raise ValueError("MMseqs2 sensitivity must be between 1.0 and 7.5")
    if args.kmer_size is not None and args.kmer_size < 0:
        raise ValueError("MMseqs2 k-mer size cannot be negative")
    if args.max_seqs is not None and args.max_seqs < 1:
        raise ValueError("MMseqs2 max-seqs must be positive")
    if args.seq_id_mode is not None and args.seq_id_mode not in range(0, 3):
        raise ValueError("MMseqs2 seq-id-mode must be between 0 and 2")
    if args.min_aln_len is not None and args.min_aln_len < 0:
        raise ValueError("MMseqs2 min-aln-len cannot be negative")
    if args.cluster_steps is not None and args.cluster_steps not in range(1, 10):
        raise ValueError("MMseqs2 cluster-steps must be between 1 and 9")
    if args.single_step_clustering and not args.no_cluster_reassign:
        raise ValueError(
            "MMseqs2 single-step clustering requires cluster reassignment to be disabled"
        )
    if args.single_step_clustering and args.cluster_steps is not None:
        raise ValueError(
            "MMseqs2 cluster-steps cannot be used with single-step clustering"
        )
    if (
        args.split_memory_limit is not None
        and re.fullmatch(
            r"0|[1-9][0-9]*(?:B|K|M|G|T)?",
            args.split_memory_limit.upper(),
        )
        is None
    ):
        raise ValueError(
            "MMseqs2 split-memory-limit must be 0 or an integer optionally followed by B/K/M/G/T"
        )
    if args.db_load_mode is not None and args.db_load_mode not in range(0, 4):
        raise ValueError("MMseqs2 db-load-mode must be between 0 and 3")
    if args.mask_mode is not None and args.mask_mode not in (0, 1):
        raise ValueError("MMseqs2 mask mode must be 0 or 1")
    if args.mask_lower_case is not None and args.mask_lower_case not in (0, 1):
        raise ValueError("MMseqs2 mask-lower-case must be 0 or 1")
    if args.verbosity not in range(0, 4):
        raise ValueError("MMseqs2 verbosity must be between 0 and 3")
    executable = shutil.which("mmseqs")
    if executable is None:
        raise RuntimeError("The mmseqs executable is unavailable in this environment")

    args.output_prefix.parent.mkdir(parents=True, exist_ok=True)
    args.tmp_dir.mkdir(parents=True, exist_ok=True)
    command = [
        "mmseqs",
        "easy-cluster",
        str(args.input),
        str(args.output_prefix),
        str(args.tmp_dir),
        "--min-seq-id",
        str(args.min_seq_id),
        "-c",
        str(args.coverage),
        "--cov-mode",
        str(args.cov_mode),
        "--cluster-mode",
        str(args.cluster_mode),
        "-e",
        str(args.evalue),
    ]
    if not args.no_cluster_reassign:
        command.append("--cluster-reassign")
    for option, value in (
        ("-s", args.sensitivity),
        ("-k", args.kmer_size),
        ("--max-seqs", args.max_seqs),
        ("--seq-id-mode", args.seq_id_mode),
        ("--min-aln-len", args.min_aln_len),
        ("--cluster-steps", args.cluster_steps),
        ("--split-memory-limit", args.split_memory_limit),
        ("--db-load-mode", args.db_load_mode),
        ("--mask", args.mask_mode),
        ("--mask-lower-case", args.mask_lower_case),
    ):
        if value is not None:
            command.extend((option, str(value)))
    if args.single_step_clustering:
        command.append("--single-step-clustering")
    command.extend(("--threads", str(args.threads), "-v", str(args.verbosity)))

    print(f"MMseqs2 input FASTA: {args.input}")
    print(f"MMseqs2 input bytes: {args.input.stat().st_size}")
    print(f"MMseqs2 executable: {executable}")
    print(f"MMseqs2 output prefix: {args.output_prefix}")
    print(f"MMseqs2 temporary directory: {args.tmp_dir}")
    print(f"MMseqs2 minimum sequence identity: {args.min_seq_id}")
    print(f"MMseqs2 coverage: {args.coverage}; cov-mode: {args.cov_mode}")
    print(f"MMseqs2 cluster-mode: {args.cluster_mode}; E-value: {args.evalue}")
    print(
        "MMseqs2 cluster reassignment: "
        f"{'disabled' if args.no_cluster_reassign else 'enabled'}"
    )
    print(f"MMseqs2 sensitivity: {args.sensitivity or 'tool default'}")
    print(f"MMseqs2 k-mer size: {args.kmer_size if args.kmer_size is not None else 'tool default'}")
    print(f"MMseqs2 max-seqs: {args.max_seqs or 'tool default'}")
    print(f"MMseqs2 seq-id-mode: {args.seq_id_mode if args.seq_id_mode is not None else 'tool default'}")
    print(f"MMseqs2 minimum alignment length: {args.min_aln_len if args.min_aln_len is not None else 'tool default'}")
    print(f"MMseqs2 cluster steps: {args.cluster_steps or 'tool default'}")
    print(f"MMseqs2 single-step clustering: {args.single_step_clustering}")
    print(f"MMseqs2 split memory limit: {args.split_memory_limit or 'tool default'}")
    print(f"MMseqs2 database load mode: {args.db_load_mode if args.db_load_mode is not None else 'tool default'}")
    print(f"MMseqs2 mask mode: {args.mask_mode if args.mask_mode is not None else 'tool default'}")
    print(f"MMseqs2 mask lower case: {args.mask_lower_case if args.mask_lower_case is not None else 'tool default'}")
    print(f"Command: {shlex.join(command)}")
    started = time.monotonic()
    try:
        result = subprocess.run(command, check=False)
    except FileNotFoundError as error:
        raise RuntimeError("The mmseqs executable is unavailable in this environment") from error
    elapsed = time.monotonic() - started
    print(f"MMseqs2 exit code: {result.returncode}")
    print(f"MMseqs2 elapsed seconds: {elapsed:.3f}")
    if result.returncode != 0:
        raise RuntimeError(f"MMseqs2 easy-cluster failed with exit code {result.returncode}")

    representative_fasta = Path(f"{args.output_prefix}_rep_seq.fasta")
    cluster_tsv = Path(f"{args.output_prefix}_cluster.tsv")
    require_nonempty_file(representative_fasta, "MMseqs2 representative FASTA")
    require_nonempty_file(cluster_tsv, "MMseqs2 cluster table")
    representative_count = count_fasta_records(representative_fasta)
    if representative_count == 0:
        raise RuntimeError(
            f"MMseqs2 representative FASTA contains no records: {representative_fasta}"
        )
    print(f"MMseqs2 representative sequences: {representative_count}")
    print(f"MMseqs2 representative FASTA: {representative_fasta}")
    print(f"MMseqs2 cluster table: {cluster_tsv}")
    if args.keep_tmp:
        print(f"MMseqs2 temporary files retained: {args.tmp_dir}")
    else:
        safe_remove_tmp(args.tmp_dir)
        print(f"MMseqs2 temporary files removed: {args.tmp_dir}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(1)
