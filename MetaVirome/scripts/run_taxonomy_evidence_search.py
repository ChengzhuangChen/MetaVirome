#!/usr/bin/env python3
"""Generate RefSeq protein and marker VOG evidence for MetaVirome taxonomy."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys


def parse_arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proteins", required=True, type=Path)
    parser.add_argument("--refseq-db", required=True, type=Path)
    parser.add_argument("--vog-hmm", required=True, type=Path)
    parser.add_argument("--diamond-output", required=True, type=Path)
    parser.add_argument("--hmm-output", required=True, type=Path)
    parser.add_argument("--hmm-log", required=True, type=Path)
    parser.add_argument("--threads", required=True, type=int)
    parser.add_argument("--refseq-evalue", type=float, default=1e-5)
    parser.add_argument("--refseq-query-cover", type=float, default=50.0)
    parser.add_argument("--refseq-subject-cover", type=float, default=50.0)
    parser.add_argument("--refseq-max-targets", type=int, default=10000)
    parser.add_argument(
        "--refseq-sensitivity",
        choices=(
            "default", "faster", "fast", "mid-sensitive", "sensitive",
            "more-sensitive", "very-sensitive", "ultra-sensitive",
        ),
        default="default",
    )
    parser.add_argument("--refseq-min-identity", type=float)
    parser.add_argument("--refseq-top", type=float)
    parser.add_argument("--refseq-block-size", type=float)
    parser.add_argument("--refseq-index-chunks", type=int)
    parser.add_argument(
        "--refseq-matrix",
        choices=(
            "BLOSUM45", "BLOSUM50", "BLOSUM62", "BLOSUM80", "BLOSUM90",
            "PAM30", "PAM70", "PAM250",
        ),
        default="BLOSUM62",
    )
    parser.add_argument("--vog-report-evalue", type=float, default=0.01)
    parser.add_argument("--vog-max-sensitivity", action="store_true")
    parser.add_argument("--vog-disable-bias-filter", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_arguments()
    for executable in ("diamond", "hmmsearch"):
        if shutil.which(executable) is None:
            raise FileNotFoundError(f"Required executable is not available: {executable}")
    for path in (args.proteins, args.refseq_db, args.vog_hmm):
        if not path.is_file() or path.stat().st_size == 0:
            raise FileNotFoundError(f"Required input is missing or empty: {path}")
    for path in (args.diamond_output, args.hmm_output, args.hmm_log):
        path.parent.mkdir(parents=True, exist_ok=True)

    diamond_command = [
        "diamond", "blastp", "--query", str(args.proteins),
        "--db", str(args.refseq_db), "--threads", str(args.threads),
        "--evalue", str(args.refseq_evalue),
        "--query-cover", str(args.refseq_query_cover),
        "--subject-cover", str(args.refseq_subject_cover),
        "--outfmt", "6", "qseqid", "sseqid", "bitscore",
        "--out", str(args.diamond_output), "--quiet",
    ]
    if args.refseq_top is None:
        diamond_command.extend(("--max-target-seqs", str(args.refseq_max_targets)))
    else:
        diamond_command.extend(("--top", str(args.refseq_top)))
    if args.refseq_sensitivity != "default":
        diamond_command.append(f"--{args.refseq_sensitivity}")
    if args.refseq_min_identity is not None:
        diamond_command.extend(("--id", str(args.refseq_min_identity)))
    if args.refseq_block_size is not None:
        diamond_command.extend(("--block-size", str(args.refseq_block_size)))
    if args.refseq_index_chunks is not None:
        diamond_command.extend(("--index-chunks", str(args.refseq_index_chunks)))
    if args.refseq_matrix != "BLOSUM62":
        diamond_command.extend(("--matrix", args.refseq_matrix))
    print("Generating RefSeq viral-protein similarity evidence.")
    subprocess.run(diamond_command, check=True)
    if not args.diamond_output.exists():
        raise RuntimeError("DIAMOND did not create its output file")

    hmm_command = [
        "hmmsearch", "-E", str(args.vog_report_evalue),
        "--cpu", str(args.threads), "--tblout", str(args.hmm_output),
    ]
    if args.vog_max_sensitivity:
        hmm_command.append("--max")
    if args.vog_disable_bias_filter:
        hmm_command.append("--nobias")
    hmm_command.extend((str(args.vog_hmm), str(args.proteins)))
    print("Generating marker VOG evidence.")
    with args.hmm_log.open("w", encoding="utf-8") as handle:
        subprocess.run(hmm_command, check=True, stdout=handle)
    if not args.hmm_output.exists():
        raise RuntimeError("HMMER did not create its table output")
    print(f"DIAMOND evidence: {args.diamond_output}")
    print(f"Marker VOG evidence: {args.hmm_output}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(1)
