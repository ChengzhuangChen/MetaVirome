#!/usr/bin/env python3
"""Run MetaPop with dependency checks, child-process guards, and output validation."""

import argparse
from datetime import datetime, timezone
try:
    from importlib import metadata as package_metadata
except ImportError:
    try:
        import importlib_metadata as package_metadata
    except ImportError:
        package_metadata = None
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
from typing import List, Optional, Tuple


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-samples", required=True, type=Path)
    parser.add_argument("--reference", required=True, type=Path)
    parser.add_argument("--norm", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--completion-marker", required=True, type=Path)
    parser.add_argument("--threads", required=True, type=int)
    parser.add_argument(
        "--analysis-mode",
        choices=("full", "preprocess", "micro", "macro"),
        default="full",
    )
    parser.add_argument("--genes", type=Path)
    parser.add_argument("--r-library", type=Path)
    parser.add_argument("--id-min", type=float, default=95.0)
    parser.add_argument("--min-len", type=int, default=50)
    parser.add_argument("--min-cov", type=int, default=20)
    parser.add_argument("--min-dep", type=int, default=10)
    parser.add_argument("--trunc", type=float, default=10.0)
    parser.add_argument("--global-identity", action="store_true")
    parser.add_argument("--min-qual", type=int, default=20)
    parser.add_argument("--min-obs", type=int, default=2)
    parser.add_argument("--min-pct", type=float, default=1.0)
    parser.add_argument("--reference-sample")
    parser.add_argument("--subsample-size", type=int, default=10)
    parser.add_argument("--whole-genomes", action="store_true")
    parser.add_argument("--genome-detection-cutoff", type=int, default=0)
    parser.add_argument("--minimum-bases-for-detection", type=int, default=5000)
    parser.add_argument("--plot-all", action="store_true")
    parser.add_argument("--snp-scale", choices=("local", "global", "both"), default="local")
    parser.add_argument("--no-visualization", action="store_true")
    return parser.parse_args()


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


def validate_r_packages(rscript: str, r_library: Optional[Path] = None) -> None:
    packages = (
        "doParallel", "data.table", "stringr", "ggplot2", "ggrepel",
        "cowplot", "vegan", "compositions", "pheatmap", "RColorBrewer",
        "bit64", "gggenes",
    )
    library_prefix = ""
    if r_library is not None:
        escaped_library = str(r_library.resolve()).replace("\\", "\\\\").replace("'", "\\'")
        library_prefix = f".libPaths(c('{escaped_library}',.libPaths()));"
    expression = (
        library_prefix
        + "required <- c(" + ",".join(f"'{name}'" for name in packages) + ");"
        "missing <- required[!vapply(required, requireNamespace, logical(1), quietly=TRUE)];"
        "if(length(missing)){cat(paste(missing, collapse=',')); quit(status=2)}"
    )
    result = subprocess.run(
        [rscript, "--vanilla", "-e", expression],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    if result.returncode != 0:
        details = result.stdout.strip() or "unknown R package check failure"
        raise RuntimeError(f"Required MetaPop R packages are missing: {details}")


def shell_wrapper(
    destination: Path,
    real_tool: Path,
    real_samtools: Path,
    failure_sentinel: Path,
) -> None:
    tool = shlex.quote(str(real_tool))
    samtools = shlex.quote(str(real_samtools))
    sentinel = shlex.quote(str(failure_sentinel))
    tool_name = shlex.quote(destination.name)
    content = f"""#!/usr/bin/env bash
set -uo pipefail
REAL_TOOL={tool}
REAL_SAMTOOLS={samtools}
FAILURE_SENTINEL={sentinel}
TOOL_NAME={tool_name}
if [[ "${{1:-}}" == "mpileup" ]]; then
    fasta=""
    previous=""
    for argument in "$@"; do
        if [[ "$previous" == "-f" ]]; then
            fasta="$argument"
            break
        fi
        previous="$argument"
    done
    if [[ -n "$fasta" && -s "$fasta" ]]; then
        if [[ ! -s "${{fasta}}.fai" || "$fasta" -nt "${{fasta}}.fai" ]]; then
            if ! "$REAL_SAMTOOLS" faidx "$fasta"; then
                echo "Reference indexing failed: $fasta" >> "$FAILURE_SENTINEL"
                exit 1
            fi
        fi
    fi
fi
"$REAL_TOOL" "$@"
status=$?
if [[ $status -ne 0 ]]; then
    printf '%s failed with status %s; arguments:' "$TOOL_NAME" "$status" >> "$FAILURE_SENTINEL"
    printf ' %q' "$@" >> "$FAILURE_SENTINEL"
    printf '\n' >> "$FAILURE_SENTINEL"
fi
exit $status
"""
    destination.write_text(content, encoding="utf-8")
    destination.chmod(0o755)


def require_nonempty_files(paths: List[Path], label: str) -> None:
    missing = [path for path in paths if not path.is_file() or path.stat().st_size == 0]
    if missing:
        raise RuntimeError(
            f"MetaPop {label} outputs are missing or empty: "
            + ", ".join(str(path) for path in missing)
        )


def validate_metapop_outputs(args: argparse.Namespace, metapop_dir: Path) -> dict:
    sample_ids = sorted(path.stem for path in args.input_samples.glob("*.bam"))
    if not sample_ids:
        raise RuntimeError(f"MetaPop input directory contains no BAM files: {args.input_samples}")

    genomes_dir = metapop_dir / "01.Genomes_and_Genes"
    require_nonempty_files(
        [genomes_dir / "all_genomes.fasta", genomes_dir / "all_genomes.fasta.fai"],
        "reference preparation",
    )

    breadth_files = [
        metapop_dir / "03.Breadth_and_Depth" / f"{sample}_breadth_and_depth.tsv"
        for sample in sample_ids
    ]
    depth_files = [
        metapop_dir / "04.Depth_per_Pos" / f"{sample}_depth_per_pos.tsv"
        for sample in sample_ids
    ]
    missing_preprocessing = [
        path for path in breadth_files + depth_files if not path.is_file()
    ]
    if missing_preprocessing:
        raise RuntimeError(
            "MetaPop preprocessing outputs are missing: "
            + ", ".join(str(path) for path in missing_preprocessing)
        )
    if not any(path.stat().st_size > 0 for path in breadth_files):
        raise RuntimeError(
            "MetaPop preprocessing produced no breadth/depth records for any sample"
        )

    required_by_mode: List[Path] = []
    if args.analysis_mode in ("full", "micro"):
        micro_dir = metapop_dir / "10.Microdiversity"
        required_by_mode.extend(
            (
                micro_dir / "global_contig_microdiversity.tsv",
                micro_dir / "local_contig_microdiversity.tsv",
            )
        )
    if args.analysis_mode in ("full", "macro"):
        macro_dir = metapop_dir / "11.Macrodiversity"
        required_by_mode.extend(
            (
                macro_dir / "raw_abundances_table.tsv",
                macro_dir / "normalized_abundances_table.tsv",
                macro_dir / "Alpha_diveristy_stats.tsv",
            )
        )
    require_nonempty_files(required_by_mode, args.analysis_mode)

    visualization_files: List[Path] = []
    if not args.no_visualization and args.analysis_mode != "preprocess":
        visualization_dir = metapop_dir / "12.Visualizations"
        if visualization_dir.is_dir():
            visualization_files = sorted(
                path
                for path in visualization_dir.rglob("*")
                if path.is_file() and path.stat().st_size > 0
            )
        if not visualization_files:
            raise RuntimeError(
                "MetaPop visualization was requested but produced no non-empty files"
            )

    return {
        "samples": sample_ids,
        "preprocessing_files": [str(path) for path in breadth_files + depth_files],
        "mode_required_files": [str(path) for path in required_by_mode],
        "visualization_file_count": len(visualization_files),
        "visualization_files": [str(path) for path in visualization_files],
    }


def main() -> None:
    args = parse_args()
    if args.threads < 1:
        raise ValueError("threads must be positive")
    if not 0 <= args.trunc <= 49.9:
        raise ValueError("trunc must be between 0 and 49.9")
    if args.minimum_bases_for_detection < 1:
        raise ValueError("minimum-bases-for-detection must be positive")
    if args.analysis_mode in ("full", "macro") and args.norm is None:
        raise ValueError(f"{args.analysis_mode} analysis requires a normalization file")
    if args.norm is not None and (
        not args.norm.is_file() or args.norm.stat().st_size == 0
    ):
        raise FileNotFoundError(f"Normalization file is missing or empty: {args.norm}")
    if not args.input_samples.is_dir():
        raise FileNotFoundError(f"MetaPop BAM directory is missing: {args.input_samples}")
    if not args.reference.is_dir():
        raise FileNotFoundError(f"MetaPop reference directory is missing: {args.reference}")
    required = ("metapop", "samtools", "bcftools", "prodigal", "Rscript")
    locations = {name: shutil.which(name) for name in required}
    missing = [name for name, path in locations.items() if path is None]
    if missing:
        raise FileNotFoundError(
            "Required MetaPop executables are missing: " + ", ".join(missing)
        )
    samtools_version = tool_version("samtools")
    bcftools_version = tool_version("bcftools")
    minimum = (1, 10, 0)
    if samtools_version < minimum:
        raise RuntimeError(f"samtools >= 1.10 is required; found {samtools_version}")
    if bcftools_version < minimum:
        raise RuntimeError(f"bcftools >= 1.10 is required; found {bcftools_version}")
    validate_r_packages(str(locations["Rscript"]), args.r_library)
    print("Required MetaPop executables and R packages passed preflight checks.")

    args.output.mkdir(parents=True, exist_ok=True)
    wrapper_dir = args.output / "metapop_tool_wrappers"
    wrapper_dir.mkdir(parents=True, exist_ok=True)
    failure_sentinel = args.output / "external_tool_failures.log"
    if failure_sentinel.exists():
        failure_sentinel.unlink()
    real_samtools = Path(locations["samtools"]).resolve()
    for name in ("samtools", "bcftools", "prodigal", "Rscript"):
        shell_wrapper(
            wrapper_dir / name,
            Path(locations[name]).resolve(),
            real_samtools,
            failure_sentinel,
        )

    command: List[str] = [
        locations["metapop"],
        "--input_samples", str(args.input_samples.resolve()),
        "--reference", str(args.reference.resolve()),
        "--output", str(args.output.resolve()),
        "--threads", str(args.threads),
        "--id_min", str(args.id_min),
        "--min_len", str(args.min_len),
        "--min_cov", str(args.min_cov),
        "--min_dep", str(args.min_dep),
        "--trunc", str(args.trunc),
        "--min_qual", str(args.min_qual),
        "--min_obs", str(args.min_obs),
        "--min_pct", str(args.min_pct),
        "--subsample_size", str(args.subsample_size),
        "--genome_detection_cutoff", str(args.genome_detection_cutoff),
        "--minimum_bases_for_detection", str(args.minimum_bases_for_detection),
        "--snp_scale", args.snp_scale,
    ]
    if args.norm is not None:
        command.extend(("--norm", str(args.norm.resolve())))
    if args.genes is not None:
        command.extend(("--genes", str(args.genes.resolve())))
    if args.r_library is not None:
        command.extend(("--library", str(args.r_library.resolve())))
    if args.reference_sample is not None:
        command.extend(("--ref_sample", args.reference_sample))
    for enabled, flag in (
        (args.global_identity, "--global"),
        (args.whole_genomes, "--whole_genomes"),
        (args.plot_all, "--plot_all"),
        (args.no_visualization, "--no_viz"),
    ):
        if enabled:
            command.append(flag)
    if args.analysis_mode == "preprocess":
        command.extend(("--preprocess_only", "--no_macro"))
    elif args.analysis_mode == "micro":
        command.append("--no_macro")
    elif args.analysis_mode == "macro":
        command.append("--no_micro")

    environment = dict(os.environ)
    environment["PATH"] = str(wrapper_dir) + os.pathsep + environment.get("PATH", "")
    print("MetaPop command: " + " ".join(shlex.quote(str(part)) for part in command))
    print(f"samtools version: {'.'.join(map(str, samtools_version))}")
    print(f"bcftools version: {'.'.join(map(str, bcftools_version))}")
    result = subprocess.run(command, env=environment, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"MetaPop exited with status {result.returncode}")
    if failure_sentinel.is_file() and failure_sentinel.stat().st_size > 0:
        raise RuntimeError(
            "MetaPop returned successfully, but an external child command failed; "
            f"see {failure_sentinel}"
        )

    metapop_dir = args.output / "MetaPop"
    settings = metapop_dir / "00.Log_and_Parameters" / "run_settings.tsv"
    files = sorted(path for path in metapop_dir.rglob("*") if path.is_file())
    if not settings.is_file() or settings.stat().st_size == 0:
        raise RuntimeError(
            "MetaPop exited successfully but its run settings file is missing: "
            f"{settings}"
        )
    validation = validate_metapop_outputs(args, metapop_dir)
    print(
        "Validated MetaPop outputs for samples: "
        + ", ".join(validation["samples"])
    )
    for path in validation["mode_required_files"]:
        print(f"Validated {args.analysis_mode} result: {path}")
    print(
        "Validated visualization files: "
        f"{validation['visualization_file_count']}"
    )
    metapop_version = "unknown"
    if package_metadata is not None:
        try:
            metapop_version = package_metadata.version("metapop")
        except package_metadata.PackageNotFoundError:
            pass
    marker = {
        "status": "completed",
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "analysis_mode": args.analysis_mode,
        "metapop_version": metapop_version,
        "samtools_version": ".".join(map(str, samtools_version)),
        "bcftools_version": ".".join(map(str, bcftools_version)),
        "command": command,
        "output_validation": validation,
        "result_file_count": len(files),
        "result_files": [str(path.relative_to(args.output)) for path in files],
    }
    temporary = args.completion_marker.with_suffix(args.completion_marker.suffix + ".tmp")
    temporary.write_text(json.dumps(marker, indent=2) + "\n", encoding="utf-8")
    temporary.replace(args.completion_marker)
    print(f"MetaPop completed with {len(files)} result file(s).")


if __name__ == "__main__":
    main()
