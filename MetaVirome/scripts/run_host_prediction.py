#!/usr/bin/env python3
"""Run the optional PhaBOX2 engine in the Virome-cherry environment."""

import argparse
from collections import Counter
import json
import logging
from pathlib import Path
import shutil
import sys
import time
import traceback


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from MetaVirome.host_prediction.pipeline import run  # noqa: E402


def configure_logging() -> logging.Logger:
    formatter = logging.Formatter(
        "%(asctime)sZ [%(levelname)s] [MetaVirome][HostPrediction] %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )
    formatter.converter = time.gmtime
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(formatter)
    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(logging.INFO)
    return logging.getLogger("host_prediction")


def parse_arguments():
    parser = argparse.ArgumentParser(description="Run MetaVirome host prediction.")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--mode", choices=("basic", "mag"), default="basic")
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--min-length", type=int, default=3000)
    parser.add_argument("--protein-alignment-coverage", type=float, default=50.0)
    parser.add_argument("--aai-threshold", type=float, default=75.0)
    parser.add_argument("--coverage-threshold", type=float, default=80.0)
    parser.add_argument("--aai-min-shared-genes", type=int, default=15)
    parser.add_argument("--mcl-inflation", type=float, default=2.0)
    parser.add_argument("--lca-threshold", type=float, default=0.5)
    parser.add_argument("--mag-dir", type=Path)
    parser.add_argument("--gtdb-file", type=Path)
    parser.add_argument("--prophage-min-identity", type=float, default=98.0)
    parser.add_argument("--prophage-min-coverage", type=float, default=0.0)
    parser.add_argument("--prophage-min-length", type=int, default=1000)
    parser.add_argument("--no-mag-crispr", action="store_true")
    parser.add_argument("--mag-crispr-task", choices=("blastn-short", "blastn"), default="blastn")
    parser.add_argument("--mag-crispr-min-identity", type=float, default=90.0)
    parser.add_argument("--mag-crispr-min-coverage", type=float, default=90.0)
    parser.add_argument("--no-mag-trna", action="store_true")
    parser.add_argument("--mag-trna-min-identity", type=float, default=90.0)
    parser.add_argument("--mag-trna-min-coverage", type=float, default=95.0)
    parser.add_argument("--no-mag-kmer", action="store_true")
    parser.add_argument("--mag-kmer-protein-coverage", type=float, default=50.0)
    parser.add_argument("--no-crispr", action="store_true")
    parser.add_argument("--crispr-task", choices=("blastn", "blastn-short"), default="blastn")
    parser.add_argument("--crispr-evalue", type=float, default=1.0)
    parser.add_argument("--crispr-max-targets", type=int, default=25)
    parser.add_argument("--crispr-min-identity", type=float, default=90.0)
    parser.add_argument("--crispr-min-coverage", type=float, default=90.0)
    parser.add_argument("--max-alt-hosts", type=int, default=5)
    return parser.parse_args()


def main() -> int:
    args = parse_arguments()
    logger = configure_logging()
    logger.info("Wrapper started with Python %s", sys.version.splitlines()[0])
    logger.info("Input clustered vOTU FASTA: %s", args.input)
    logger.info("Database directory: %s", args.database)
    logger.info("Output directory: %s", args.output_dir)
    logger.info("Prediction mode: %s", args.mode)
    logger.info("Threads: %d; minimum vOTU length: %d bp", args.threads, args.min_length)
    logger.info(
        "Core DIAMOND protein coverage: query >= %.3f%%; subject >= %.3f%%",
        args.protein_alignment_coverage,
        args.protein_alignment_coverage,
    )
    logger.info(
        "AAI settings: identity >= %.3f%%; coverage >= %.3f%%; shared genes >= %d; MCL inflation %.3f; LCA support %.4f",
        args.aai_threshold,
        args.coverage_threshold,
        args.aai_min_shared_genes,
        args.mcl_inflation,
        args.lca_threshold,
    )
    logger.info(
        "CRISPR evidence: %s; task=%s; identity >= %.3f%%; spacer coverage >= %.3f%%; E-value <= %s; maximum targets %d",
        "disabled" if args.no_crispr else "enabled",
        args.crispr_task,
        args.crispr_min_identity,
        args.crispr_min_coverage,
        args.crispr_evalue,
        args.crispr_max_targets,
    )
    if args.mode == "mag":
        logger.info("MAG directory: %s", args.mag_dir)
        logger.info("GTDB-Tk summary: %s", args.gtdb_file)
        logger.info(
            "Prophage settings: identity >= %.3f%%; vOTU coverage >= %.3f%%; alignment length >= %d bp",
            args.prophage_min_identity,
            args.prophage_min_coverage,
            args.prophage_min_length,
        )
        logger.info(
            "MAG evidence: CRISPR=%s (task=%s, identity>=%.3f%%, coverage>=%.3f%%); tRNA=%s (identity>=%.3f%%, coverage>=%.3f%%); CHERRY k-mer=%s (protein coverage>=%.3f%%)",
            "disabled" if args.no_mag_crispr else "enabled",
            args.mag_crispr_task,
            args.mag_crispr_min_identity,
            args.mag_crispr_min_coverage,
            "disabled" if args.no_mag_trna else "enabled",
            args.mag_trna_min_identity,
            args.mag_trna_min_coverage,
            "disabled" if args.no_mag_kmer else "enabled",
            args.mag_kmer_protein_coverage,
        )
    required_executables = ["prodigal-gv", "diamond", "mcl"]
    if not args.no_crispr or args.mode == "mag":
        required_executables.append("blastn")
    if args.mode == "mag":
        required_executables.append("makeblastdb")
    if args.mode == "mag" and not args.no_mag_crispr:
        required_executables.append("java")
    if args.mode == "mag" and not args.no_mag_trna:
        required_executables.append("aragorn")
    missing_executables = []
    for executable in required_executables:
        logger.info("Executable %s: %s", executable, shutil.which(executable) or "NOT FOUND")
        if shutil.which(executable) is None:
            missing_executables.append(executable)
    if missing_executables:
        raise RuntimeError(
            "Required executables are unavailable in the Virome-cherry environment: "
            + ", ".join(missing_executables)
        )

    args.output_dir.mkdir(parents=True, exist_ok=True)
    work_dir = args.output_dir / "work"
    work_dir.mkdir(parents=True, exist_ok=True)
    dataframe = run(
        contigs_fa=str(args.input),
        db_dir=str(args.database),
        out_dir=str(work_dir),
        threads=args.threads,
        min_len=args.min_length,
        protein_alignment_coverage=args.protein_alignment_coverage,
        aai_threshold=args.aai_threshold,
        cov_threshold=args.coverage_threshold,
        aai_min_shared_genes=args.aai_min_shared_genes,
        mcl_inflation=args.mcl_inflation,
        lca_threshold=args.lca_threshold,
        mag_dir=str(args.mag_dir) if args.mode == "mag" else None,
        gtdb_file=str(args.gtdb_file) if args.mode == "mag" else None,
        prophage_min_identity=args.prophage_min_identity,
        prophage_min_coverage=args.prophage_min_coverage,
        prophage_min_length=args.prophage_min_length,
        mag_crispr_enabled=not args.no_mag_crispr,
        mag_crispr_task=args.mag_crispr_task,
        mag_crispr_min_identity=args.mag_crispr_min_identity,
        mag_crispr_min_coverage=args.mag_crispr_min_coverage,
        mag_trna_enabled=not args.no_mag_trna,
        mag_trna_min_identity=args.mag_trna_min_identity,
        mag_trna_min_coverage=args.mag_trna_min_coverage,
        mag_kmer_enabled=not args.no_mag_kmer,
        mag_kmer_protein_coverage=args.mag_kmer_protein_coverage,
        crispr_enabled=not args.no_crispr,
        crispr_task=args.crispr_task,
        crispr_evalue=args.crispr_evalue,
        crispr_max_targets=args.crispr_max_targets,
        crispr_min_identity=args.crispr_min_identity,
        crispr_min_coverage=args.crispr_min_coverage,
        max_alt_hosts=args.max_alt_hosts,
    )

    work_result = work_dir / "host_prediction.tsv"
    if not work_result.is_file():
        raise RuntimeError(f"Host prediction result is missing: {work_result}")
    final_result = args.output_dir / "host_prediction.tsv"
    shutil.copyfile(work_result, final_result)

    method_counts = Counter(str(value) for value in dataframe["method"])
    classified = int((dataframe["host"] != "unclassified").sum())
    summary = {
        "mode": args.mode,
        "retained_votus": int(len(dataframe)),
        "classified_votus": classified,
        "unclassified_votus": int(len(dataframe) - classified),
        "method_counts": dict(sorted(method_counts.items())),
        "result_tsv": str(final_result),
        "work_directory": str(work_dir),
    }
    summary_path = args.output_dir / "host_prediction_summary.json"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    logger.info(
        "Prediction summary: classified %d of %d vOTUs; method counts: %s",
        classified,
        len(dataframe),
        dict(method_counts),
    )
    logger.info("Canonical result TSV: %s", final_result)
    logger.info("Summary JSON: %s", summary_path)
    logger.info("Wrapper completed successfully.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        logger = logging.getLogger("host_prediction")
        if not logger.handlers and not logging.getLogger().handlers:
            logger = configure_logging()
        logger.error("%s: %s", type(error).__name__, error)
        traceback.print_exc(file=sys.stderr)
        raise SystemExit(1)
