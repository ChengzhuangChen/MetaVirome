"""CheckV filtering, MMseqs2 clustering, and final vOTU quality control."""

from dataclasses import dataclass, fields
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import traceback
from typing import Dict, List, Optional

from ..scripts.filter_checkv_sequences import QUALITY_LEVELS as CHECKV_QUALITY_LEVELS
from ..config import database_path, environment_path
from ..core.executor import (
    CommandSpec,
    CondaExecutor,
    completed_step_outputs_are_valid,
)
from ..core.provenance import provenance_record
from ..core.empty_results import archive_managed_outputs


RUN_MANIFEST_NAME = "votus_cluster_run.json"
DEFAULT_QUALITIES = ",".join(CHECKV_QUALITY_LEVELS)
MANAGED_OUTPUT_NAMES = (
    "checkv_initial",
    "checkv_filter",
    "mmseqs",
    "checkv_votus",
    "logs",
    "vOTUs.fasta",
    "vOTU_clusters.tsv",
    "vOTU_clustering_summary.tsv",
    "vOTUs_quality_summary.tsv",
    "vOTUs_checkv_linked.fasta",
    "no_viruses.json",
)

# main-run records this stable profile so later orchestration uses the same
# defaults as the standalone command and the original workflow scripts.
MAIN_RUN_VOTUS_CLUSTER_PROFILE = {
    "checkv_remove_tmp": True,
    "checkv_filter_host_evidence": True,
    "checkv_require_viral_genes": False,
    "checkv_min_completeness": None,
    "checkv_remove_missing_completeness": False,
    "checkv_max_contamination": None,
    "checkv_allowed_qualities": DEFAULT_QUALITIES,
    "checkv_provirus_policy": "retain",
    "checkv_region_min_length": 1000,
    "filter_rule": (
        "exclude Not-determined; also remove when viral_genes == 0 and "
        "(host_genes > 0 or provirus == Yes)"
    ),
    "mmseqs_min_seq_id": 0.95,
    "mmseqs_coverage": 0.85,
    "mmseqs_cov_mode": 1,
    "mmseqs_cluster_mode": 2,
    "mmseqs_evalue": 1e-5,
    "mmseqs_cluster_reassign": True,
    "mmseqs_sensitivity": None,
    "mmseqs_kmer_size": None,
    "mmseqs_max_seqs": None,
    "mmseqs_seq_id_mode": None,
    "mmseqs_min_aln_len": None,
    "mmseqs_cluster_steps": None,
    "mmseqs_single_step_clustering": False,
    "mmseqs_split_memory_limit": None,
    "mmseqs_db_load_mode": None,
    "mmseqs_mask_mode": None,
    "mmseqs_mask_lower_case": None,
    "mmseqs_verbosity": 2,
    "keep_mmseqs_tmp": False,
}


@dataclass(frozen=True)
class VOTUClusterConfig:
    """Configuration for the standalone vOTU clustering module."""

    input_viruses: Path
    output_dir: Path
    database_root: Path
    conda_environment_root: Path
    threads: int = 8
    checkv_remove_tmp: bool = True
    checkv_filter_host_evidence: bool = True
    checkv_require_viral_genes: bool = False
    checkv_min_completeness: Optional[float] = None
    checkv_remove_missing_completeness: bool = False
    checkv_max_contamination: Optional[float] = None
    checkv_allowed_qualities: Optional[str] = DEFAULT_QUALITIES
    checkv_provirus_policy: str = "retain"
    checkv_region_min_length: int = 1000
    mmseqs_min_seq_id: float = 0.95
    mmseqs_coverage: float = 0.85
    mmseqs_cov_mode: int = 1
    mmseqs_cluster_mode: int = 2
    mmseqs_evalue: float = 1e-5
    mmseqs_cluster_reassign: bool = True
    mmseqs_sensitivity: Optional[float] = None
    mmseqs_kmer_size: Optional[int] = None
    mmseqs_max_seqs: Optional[int] = None
    mmseqs_seq_id_mode: Optional[int] = None
    mmseqs_min_aln_len: Optional[int] = None
    mmseqs_cluster_steps: Optional[int] = None
    mmseqs_single_step_clustering: bool = False
    mmseqs_split_memory_limit: Optional[str] = None
    mmseqs_db_load_mode: Optional[int] = None
    mmseqs_mask_mode: Optional[int] = None
    mmseqs_mask_lower_case: Optional[bool] = None
    mmseqs_verbosity: int = 2
    keep_mmseqs_tmp: bool = False
    stage: str = "full"
    checkv_input_fasta: Optional[Path] = None

    @property
    def checkv_environment(self) -> Path:
        return environment_path(self.conda_environment_root, "Virome-CheckV")

    @property
    def mmseqs_environment(self) -> Path:
        return environment_path(self.conda_environment_root, "Virome-MMseqs2")

    @property
    def checkv_database(self) -> Path:
        return database_path(self.database_root, "checkv")

    @property
    def final_fasta(self) -> Path:
        return self.output_dir / "vOTUs.fasta"

    @property
    def curated_fasta(self) -> Path:
        return self.output_dir / "checkv_filter" / "filtered_viruses.fasta"

    @property
    def final_quality_summary(self) -> Path:
        return self.output_dir / "vOTUs_quality_summary.tsv"

    @property
    def final_checkv_input(self) -> Path:
        if self.checkv_input_fasta is None:
            return self.final_fasta
        return self.output_dir / "vOTUs_checkv_linked.fasta"


def run_manifest_path(config: VOTUClusterConfig) -> Path:
    if config.stage == "full":
        return config.output_dir / RUN_MANIFEST_NAME
    return config.output_dir / f"votus_cluster_{config.stage}_run.json"


def workflow_log_path(config: VOTUClusterConfig) -> Path:
    suffix = "" if config.stage == "full" else f"_{config.stage}"
    return config.output_dir / "logs" / f"votus_cluster{suffix}.log"


def _append_workflow_log(path: Path, level: str, message: str, *details: str) -> None:
    timestamp = datetime.now(timezone.utc).isoformat()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"[{timestamp}] [{level}] {message}\n")
        for detail in details:
            for line in str(detail).splitlines() or [""]:
                handle.write(f"    {line}\n")


def _input_signature(path: Path) -> Dict[str, object]:
    stat = path.stat()
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return {
        "size": stat.st_size,
        "modified_time_ns": stat.st_mtime_ns,
        "sha256": digest.hexdigest(),
    }


def _configuration_record(config: VOTUClusterConfig) -> Dict[str, object]:
    record: Dict[str, object] = {}
    for item in fields(config):
        value = getattr(config, item.name)
        record[item.name] = str(value) if isinstance(value, Path) else value
    record["input_signature"] = _input_signature(config.input_viruses)
    record["checkv_input_signature"] = (
        _input_signature(config.checkv_input_fasta)
        if config.checkv_input_fasta is not None
        else None
    )
    record["resource_fingerprints"] = provenance_record(
        databases={"CheckV": config.checkv_database},
        environments={
            "CheckV": config.checkv_environment,
            "MMseqs2": config.mmseqs_environment,
        },
    )
    return record


def _write_json(path: Path, content: Dict[str, object]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(content, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _remove_managed_path(path: Path, output_root: Path) -> None:
    if path.parent.resolve() != output_root.resolve():
        raise ValueError(f"Refusing to remove path outside output directory: {path}")
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def prepare_output_directory(
    config: VOTUClusterConfig,
    *,
    force: bool,
    resume: bool,
    dry_run: bool,
) -> Dict[str, object]:
    """Apply the module output policy and create the run manifest."""
    if force and resume:
        raise ValueError("force and resume cannot be enabled together")

    output_root = config.output_dir
    manifest_path = run_manifest_path(config)
    if config.stage == "curate":
        managed_names = ("checkv_initial", "checkv_filter", "no_viruses.json")
    elif config.stage == "cluster":
        managed_names = (
            "mmseqs", "checkv_votus", "vOTUs.fasta", "vOTU_clusters.tsv",
            "vOTU_clustering_summary.tsv", "vOTUs_quality_summary.tsv",
            "vOTUs_checkv_linked.fasta", "no_viruses.json",
        )
    else:
        managed_names = MANAGED_OUTPUT_NAMES
    managed_paths = [output_root / name for name in managed_names]
    previous_results = manifest_path.exists() or any(
        path.exists() or path.is_symlink() for path in managed_paths
    )
    configuration = _configuration_record(config)
    previous_status = None

    if resume and previous_results:
        if not manifest_path.is_file():
            raise RuntimeError(
                "Cannot safely resume: module outputs exist but "
                f"{RUN_MANIFEST_NAME} is missing; use --force to restart."
            )
        previous_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        previous_status = previous_manifest.get("status")
        if previous_manifest.get("configuration") != configuration:
            raise RuntimeError(
                "Cannot resume because the input file or analysis configuration "
                "has changed; use --force or a new output directory."
            )
    elif previous_results and not force:
        raise FileExistsError(
            "The output directory already contains votus-cluster results; use "
            "--resume for the identical configuration or --force to restart."
        )

    if dry_run:
        return {"status": "dry-run", "configuration": configuration}

    output_root.mkdir(parents=True, exist_ok=True)
    if resume and (output_root / "no_viruses.json").exists():
        _remove_managed_path(output_root / "no_viruses.json", output_root)
    if force:
        from ..core.output_safety import validate_config_cleanup
        validate_config_cleanup(config, (*managed_paths, manifest_path))
        resolved_root = output_root.resolve()
        filesystem_root = Path(resolved_root.anchor).resolve()
        if resolved_root in (filesystem_root, Path.home().resolve()):
            raise ValueError(f"Refusing to force-clean unsafe output: {resolved_root}")
        resolved_input = config.input_viruses.resolve()
        protected_inputs = [resolved_input]
        if config.checkv_input_fasta is not None:
            protected_inputs.append(config.checkv_input_fasta.resolve())
        for managed_path in managed_paths:
            if any(path.is_relative_to(managed_path.resolve()) for path in protected_inputs):
                raise ValueError(
                    "Refusing to force-clean because an input FASTA is inside a "
                    f"managed output path: {managed_path}"
                )
        for path in managed_paths:
            _remove_managed_path(path, output_root)
        if manifest_path.exists() or manifest_path.is_symlink():
            _remove_managed_path(manifest_path, output_root)

    manifest: Dict[str, object] = {
        "status": "running",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "mode": "force" if force else "resume" if resume else "new",
        "configuration": configuration,
        "skipped_steps": [],
        "executed_steps": [],
    }
    if resume:
        manifest["resumed_from_status"] = previous_status
    _write_json(manifest_path, manifest)
    return manifest


def _step_manifest_is_completed(command: CommandSpec) -> bool:
    return completed_step_outputs_are_valid(command)


def build_votus_cluster_commands(config: VOTUClusterConfig) -> List[CommandSpec]:
    """Build the complete five-step vOTU command chain."""
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    logs = config.output_dir / "logs"
    initial_dir = config.output_dir / "checkv_initial"
    initial_quality = initial_dir / "quality_summary.tsv"
    filter_dir = config.output_dir / "checkv_filter"
    filtered_fasta = config.curated_fasta
    legacy_filtered_fasta = (
        filtered_fasta if config.checkv_provirus_policy == "retain"
        else filter_dir / "filtered_viruses.original.fasta"
    )
    filtered_quality = filter_dir / "filtered_quality_summary.tsv"
    removed_ids = filter_dir / "removed_by_checkv_filter.ids.txt"
    filter_summary = filter_dir / "filter_summary.tsv"
    mmseqs_dir = config.output_dir / "mmseqs"
    mmseqs_prefix = mmseqs_dir / "votus"
    raw_representatives = mmseqs_dir / "votus_rep_seq.fasta"
    raw_clusters = mmseqs_dir / "votus_cluster.tsv"
    cluster_table = config.output_dir / "vOTU_clusters.tsv"
    cluster_summary = config.output_dir / "vOTU_clustering_summary.tsv"
    final_checkv_dir = config.output_dir / "checkv_votus"
    final_checkv_quality = final_checkv_dir / "quality_summary.tsv"

    initial_checkv_argv = [
        "python", str(scripts / "run_checkv.py"),
        "--input", str(config.input_viruses),
        "--output-dir", str(initial_dir),
        "--database", str(config.checkv_database),
        "--threads", str(config.threads),
    ]
    if not config.checkv_remove_tmp:
        initial_checkv_argv.append("--keep-tmp")

    filter_argv = [
        "python", str(scripts / "filter_checkv_sequences.py"),
        "--quality-tsv", str(initial_quality),
        "--input-fasta", str(config.input_viruses),
        "--output-fasta", str(legacy_filtered_fasta),
        "--output-quality-tsv", str(filtered_quality),
        "--removed-ids", str(removed_ids),
        "--summary", str(filter_summary),
        "--allow-empty",
    ]
    if not config.checkv_filter_host_evidence:
        filter_argv.append("--no-host-evidence-filter")
    if config.checkv_require_viral_genes:
        filter_argv.append("--require-viral-genes")
    if config.checkv_min_completeness is not None:
        filter_argv.extend(
            ("--min-completeness", str(config.checkv_min_completeness))
        )
    if config.checkv_remove_missing_completeness:
        filter_argv.append("--remove-missing-completeness")
    if config.checkv_max_contamination is not None:
        filter_argv.extend(
            ("--max-contamination", str(config.checkv_max_contamination))
        )
    if config.checkv_allowed_qualities is not None:
        filter_argv.extend(
            ("--allowed-qualities", config.checkv_allowed_qualities)
        )

    mmseqs_argv = [
        "python", str(scripts / "run_mmseqs_votu_cluster.py"),
        "--input", str(filtered_fasta),
        "--output-prefix", str(mmseqs_prefix),
        "--tmp-dir", str(mmseqs_dir / "tmp"),
        "--threads", str(config.threads),
        "--min-seq-id", str(config.mmseqs_min_seq_id),
        "--coverage", str(config.mmseqs_coverage),
        "--cov-mode", str(config.mmseqs_cov_mode),
        "--cluster-mode", str(config.mmseqs_cluster_mode),
        "--evalue", str(config.mmseqs_evalue),
        "--verbosity", str(config.mmseqs_verbosity),
    ]
    if not config.mmseqs_cluster_reassign:
        mmseqs_argv.append("--no-cluster-reassign")
    for option, value in (
        ("--sensitivity", config.mmseqs_sensitivity),
        ("--kmer-size", config.mmseqs_kmer_size),
        ("--max-seqs", config.mmseqs_max_seqs),
        ("--seq-id-mode", config.mmseqs_seq_id_mode),
        ("--min-aln-len", config.mmseqs_min_aln_len),
        ("--cluster-steps", config.mmseqs_cluster_steps),
        (
            "--split-memory-limit",
            config.mmseqs_split_memory_limit.upper()
            if config.mmseqs_split_memory_limit is not None
            else None,
        ),
        ("--db-load-mode", config.mmseqs_db_load_mode),
        ("--mask-mode", config.mmseqs_mask_mode),
    ):
        if value is not None:
            mmseqs_argv.extend((option, str(value)))
    if config.mmseqs_single_step_clustering:
        mmseqs_argv.append("--single-step-clustering")
    if config.mmseqs_mask_lower_case is not None:
        mmseqs_argv.extend(
            (
                "--mask-lower-case",
                "1" if config.mmseqs_mask_lower_case else "0",
            )
        )
    if config.keep_mmseqs_tmp:
        mmseqs_argv.append("--keep-tmp")

    final_checkv_argv = [
        "python", str(scripts / "run_checkv.py"),
        "--input", str(config.final_checkv_input),
        "--output-dir", str(final_checkv_dir),
        "--database", str(config.checkv_database),
        "--threads", str(config.threads),
        "--quality-copy", str(config.final_quality_summary),
        "--require-complete-id-match",
    ]
    if not config.checkv_remove_tmp:
        final_checkv_argv.append("--keep-tmp")

    initial_and_filter = [
        CommandSpec(
            name="Initial CheckV quality assessment",
            environment=config.checkv_environment,
            argv=tuple(initial_checkv_argv),
            work_dir=config.output_dir,
            log_file=logs / "checkv_initial.log",
            expected_outputs=(initial_quality,) + (
                (initial_dir / "contamination.tsv",)
                if config.checkv_provirus_policy == "trim" else ()
            ),
        ),
        CommandSpec(
            name="Filter viruses using CheckV evidence",
            environment=config.checkv_environment,
            argv=tuple(filter_argv),
            work_dir=config.output_dir,
            log_file=logs / "checkv_filter.log",
            expected_outputs=(legacy_filtered_fasta, filtered_quality, removed_ids, filter_summary),
        ),
        CommandSpec(
            name="MMseqs2 nucleotide vOTU clustering",
            environment=config.mmseqs_environment,
            argv=tuple(mmseqs_argv),
            work_dir=config.output_dir,
            log_file=logs / "mmseqs_votu_cluster.log",
            expected_outputs=(raw_representatives, raw_clusters),
        ),
        CommandSpec(
            name="Publish canonical vOTU outputs",
            environment=config.mmseqs_environment,
            argv=(
                "python", str(scripts / "finalize_votu_outputs.py"),
                "--input-fasta", str(filtered_fasta),
                "--representative-fasta", str(raw_representatives),
                "--cluster-tsv", str(raw_clusters),
                "--output-fasta", str(config.final_fasta),
                "--output-clusters", str(cluster_table),
                "--summary", str(cluster_summary),
            ),
            work_dir=config.output_dir,
            log_file=logs / "publish_votu_outputs.log",
            expected_outputs=(config.final_fasta, cluster_table, cluster_summary),
        ),
    ]
    if config.checkv_input_fasta is not None:
        initial_and_filter.append(
            CommandSpec(
                name="Select CheckV-linked vOTU representatives",
                environment=config.checkv_environment,
                argv=(
                    "python", str(scripts / "select_fasta_records.py"),
                    "--representatives", str(config.final_fasta),
                    "--source", str(config.checkv_input_fasta),
                    "--output", str(config.final_checkv_input),
                ),
                work_dir=config.output_dir,
                log_file=logs / "select_checkv_linked_votus.log",
                expected_outputs=(config.final_checkv_input,),
            )
        )
    initial_and_filter.append(
        CommandSpec(
            name="Final CheckV quality assessment for vOTUs",
            environment=config.checkv_environment,
            argv=tuple(final_checkv_argv),
            work_dir=config.output_dir,
            log_file=logs / "checkv_votus.log",
            expected_outputs=(final_checkv_quality, config.final_quality_summary),
        )
    )
    curation_step_count = 2
    if config.checkv_provirus_policy != "retain":
        region_map = filter_dir / "sequence_regions.tsv"
        region_summary = filter_dir / "region_policy_summary.tsv"
        initial_and_filter.insert(2, CommandSpec(
            name="Curate CheckV provirus regions",
            environment=config.checkv_environment,
            argv=("python", str(scripts / "curate_checkv_regions.py"),
                  "--input", str(legacy_filtered_fasta), "--quality-tsv", str(filtered_quality),
                  "--contamination-tsv", str(initial_dir / "contamination.tsv"),
                  "--output", str(filtered_fasta), "--mapping-tsv", str(region_map),
                  "--summary-tsv", str(region_summary), "--policy", config.checkv_provirus_policy,
                  "--minimum-length", str(config.checkv_region_min_length), "--allow-empty"),
            work_dir=config.output_dir, log_file=logs / "checkv_regions.log",
            expected_outputs=(filtered_fasta, region_map, region_summary),
        ))
        curation_step_count += 1
    if config.stage == "curate":
        return initial_and_filter[:curation_step_count]
    if config.stage == "cluster":
        cluster_input = config.input_viruses
        cluster_commands = initial_and_filter[curation_step_count:]
        mmseqs_command = cluster_commands[0]
        mmseqs_argv = list(mmseqs_command.argv)
        mmseqs_argv[mmseqs_argv.index(str(filtered_fasta))] = str(cluster_input)
        publish_command = cluster_commands[1]
        publish_argv = list(publish_command.argv)
        publish_argv[publish_argv.index(str(filtered_fasta))] = str(cluster_input)
        rebuilt = [
            CommandSpec(
                name=mmseqs_command.name,
                environment=mmseqs_command.environment,
                argv=tuple(mmseqs_argv),
                work_dir=mmseqs_command.work_dir,
                log_file=mmseqs_command.log_file,
                expected_outputs=mmseqs_command.expected_outputs,
                hash_expected_output_contents=mmseqs_command.hash_expected_output_contents,
            ),
            CommandSpec(
                name=publish_command.name,
                environment=publish_command.environment,
                argv=tuple(publish_argv),
                work_dir=publish_command.work_dir,
                log_file=publish_command.log_file,
                expected_outputs=publish_command.expected_outputs,
                hash_expected_output_contents=publish_command.hash_expected_output_contents,
            ),
        ]
        rebuilt.extend(cluster_commands[2:])
        return rebuilt
    return initial_and_filter


def _clean_step_outputs(command: CommandSpec, config: VOTUClusterConfig) -> None:
    """Remove only outputs owned by a step before a verified rerun."""
    directory_by_name = {
        "Initial CheckV quality assessment": config.output_dir / "checkv_initial",
        "Filter viruses using CheckV evidence": config.output_dir / "checkv_filter",
        "MMseqs2 nucleotide vOTU clustering": config.output_dir / "mmseqs",
        "Final CheckV quality assessment for vOTUs": config.output_dir / "checkv_votus",
    }
    directory = directory_by_name.get(command.name)
    if directory is not None:
        _remove_managed_path(directory, config.output_dir)
    for output in command.expected_outputs:
        if output.parent.resolve() == config.output_dir.resolve():
            _remove_managed_path(output, config.output_dir)


def _validate_config(config: VOTUClusterConfig) -> None:
    if not config.input_viruses.is_file():
        raise FileNotFoundError(f"Input viral FASTA does not exist: {config.input_viruses}")
    if config.input_viruses.stat().st_size == 0:
        raise ValueError(f"Input viral FASTA is empty: {config.input_viruses}")
    if config.input_viruses.suffix.lower() not in (".fa", ".fna", ".fasta"):
        raise ValueError("Input viruses must use .fa, .fna, or .fasta suffix")
    if config.checkv_input_fasta is not None:
        if not config.checkv_input_fasta.is_file() or config.checkv_input_fasta.stat().st_size == 0:
            raise FileNotFoundError(
                f"Alternate CheckV input FASTA is missing or empty: {config.checkv_input_fasta}"
            )
        if config.checkv_input_fasta.suffix.lower() not in (".fa", ".fna", ".fasta"):
            raise ValueError("Alternate CheckV input must use .fa, .fna, or .fasta suffix")
    if config.threads < 1:
        raise ValueError("threads must be positive")
    if config.stage not in ("full", "curate", "cluster"):
        raise ValueError("stage must be full, curate, or cluster")
    if config.checkv_provirus_policy not in ("retain", "trim", "exclude"):
        raise ValueError("checkv_provirus_policy must be retain, trim, or exclude")
    if config.checkv_region_min_length < 1000:
        raise ValueError("checkv_region_min_length cannot be below 1000 bp")
    for name, value in (
        ("checkv_min_completeness", config.checkv_min_completeness),
        ("checkv_max_contamination", config.checkv_max_contamination),
    ):
        if value is not None and not 0 <= value <= 100:
            raise ValueError(f"{name} must be between 0 and 100")
    if (
        config.checkv_remove_missing_completeness
        and config.checkv_min_completeness is None
    ):
        raise ValueError(
            "checkv_remove_missing_completeness requires checkv_min_completeness"
        )
    if config.checkv_allowed_qualities is not None:
        requested = {
            value.strip().lower()
            for value in config.checkv_allowed_qualities.split(",")
            if value.strip()
        }
        allowed = {value.lower() for value in CHECKV_QUALITY_LEVELS}
        if not requested or requested - allowed:
            raise ValueError(
                "checkv_allowed_qualities must be a comma-separated subset of: "
                + ", ".join(CHECKV_QUALITY_LEVELS)
            )
    if not 0 <= config.mmseqs_min_seq_id <= 1:
        raise ValueError("mmseqs_min_seq_id must be between 0 and 1")
    if not 0 <= config.mmseqs_coverage <= 1:
        raise ValueError("mmseqs_coverage must be between 0 and 1")
    if config.mmseqs_cov_mode not in range(0, 6):
        raise ValueError("mmseqs_cov_mode must be between 0 and 5")
    if config.mmseqs_cluster_mode not in range(0, 4):
        raise ValueError("mmseqs_cluster_mode must be between 0 and 3")
    if config.mmseqs_evalue <= 0:
        raise ValueError("mmseqs_evalue must be positive")
    if (
        config.mmseqs_sensitivity is not None
        and not 1.0 <= config.mmseqs_sensitivity <= 7.5
    ):
        raise ValueError("mmseqs_sensitivity must be between 1.0 and 7.5")
    if config.mmseqs_kmer_size is not None and config.mmseqs_kmer_size < 0:
        raise ValueError("mmseqs_kmer_size cannot be negative")
    if config.mmseqs_max_seqs is not None and config.mmseqs_max_seqs < 1:
        raise ValueError("mmseqs_max_seqs must be positive")
    if (
        config.mmseqs_seq_id_mode is not None
        and config.mmseqs_seq_id_mode not in range(0, 3)
    ):
        raise ValueError("mmseqs_seq_id_mode must be between 0 and 2")
    if config.mmseqs_min_aln_len is not None and config.mmseqs_min_aln_len < 0:
        raise ValueError("mmseqs_min_aln_len cannot be negative")
    if (
        config.mmseqs_cluster_steps is not None
        and config.mmseqs_cluster_steps not in range(1, 10)
    ):
        raise ValueError("mmseqs_cluster_steps must be between 1 and 9")
    if config.mmseqs_single_step_clustering and config.mmseqs_cluster_reassign:
        raise ValueError(
            "mmseqs_single_step_clustering requires cluster reassignment to be disabled"
        )
    if (
        config.mmseqs_single_step_clustering
        and config.mmseqs_cluster_steps is not None
    ):
        raise ValueError(
            "mmseqs_cluster_steps cannot be used with single-step clustering"
        )
    if (
        config.mmseqs_split_memory_limit is not None
        and re.fullmatch(
            r"0|[1-9][0-9]*(?:B|K|M|G|T)?",
            config.mmseqs_split_memory_limit.upper(),
        )
        is None
    ):
        raise ValueError(
            "mmseqs_split_memory_limit must be 0 or an integer optionally followed by B/K/M/G/T"
        )
    if (
        config.mmseqs_db_load_mode is not None
        and config.mmseqs_db_load_mode not in range(0, 4)
    ):
        raise ValueError("mmseqs_db_load_mode must be between 0 and 3")
    if config.mmseqs_mask_mode is not None and config.mmseqs_mask_mode not in (0, 1):
        raise ValueError("mmseqs_mask_mode must be 0 or 1")
    if config.mmseqs_verbosity not in range(0, 4):
        raise ValueError("mmseqs_verbosity must be between 0 and 3")


def _finish_empty_curation(config, command, commands, manifest, log):
    """Complete valid zero-hit filtering without invoking MMseqs2 or CheckV again."""
    if (config.stage not in ("full", "curate")
            or config.curated_fasta not in command.expected_outputs
            or not config.curated_fasta.is_file()
            or config.curated_fasta.stat().st_size != 0):
        return False
    remaining = commands[commands.index(command) + 1:]
    paths = [output for step in remaining for output in step.expected_outputs]
    paths.extend(config.output_dir / name for name in ("mmseqs", "checkv_votus"))
    for step in remaining:
        paths.extend((step.log_file, step.log_file.with_suffix(step.log_file.suffix + ".json")))
    protected = [config.input_viruses, config.database_root, config.conda_environment_root]
    if config.checkv_input_fasta is not None:
        protected.append(config.checkv_input_fasta)
    archived = archive_managed_outputs(config.output_dir, paths, protected=protected)
    if config.stage == "full":
        config.final_fasta.write_text("", encoding="utf-8")
        (config.output_dir / "vOTU_clusters.tsv").write_text(
            "representative_id\tmember_id\n", encoding="utf-8")
        (config.output_dir / "vOTU_clustering_summary.tsv").write_text(
            "metric\tvalue\ninput_filtered_virus_sequences\t0\nvotu_representative_sequences\t0\n",
            encoding="utf-8")
        initial = config.output_dir / "checkv_initial" / "quality_summary.tsv"
        with initial.open(encoding="utf-8") as handle:
            header = handle.readline()
        config.final_quality_summary.write_text(header, encoding="utf-8")
    outcome = {"status": "completed-no-viruses", "stage": config.stage,
               "reason": "No viral sequences remain after CheckV filtering/region curation.",
               "sequence_count": 0,
               "not_run_steps": [step.name for step in remaining],
               "archived_outputs": archived}
    _write_json(config.output_dir / "no_viruses.json", outcome)
    manifest.update(outcome, finished_at=datetime.now(timezone.utc).isoformat(), detailed_log=str(log))
    _write_json(run_manifest_path(config), manifest)
    _append_workflow_log(log, "NO_RESULTS", outcome["reason"],
                         "MMseqs2 and final CheckV were not run; this is not a tool failure.")
    return True


def run_votus_cluster(
    config: VOTUClusterConfig,
    dry_run: bool = False,
    executor: CondaExecutor = None,
    force: bool = False,
    resume: bool = False,
) -> List[CommandSpec]:
    """Run the complete CheckV and MMseqs2 vOTU workflow."""
    _validate_config(config)
    commands = build_votus_cluster_commands(config)
    command_executor = executor or CondaExecutor()
    manifest = prepare_output_directory(
        config, force=force, resume=resume, dry_run=dry_run
    )
    if dry_run:
        return commands

    detailed_log = workflow_log_path(config)
    if not resume:
        detailed_log.parent.mkdir(parents=True, exist_ok=True)
        detailed_log.write_text("", encoding="utf-8")
    _append_workflow_log(
        detailed_log,
        "INFO",
        "MetaVirome votus-cluster workflow started.",
        f"Mode: {manifest['mode']}",
        f"Input viral FASTA: {config.input_viruses}",
        f"Output directory: {config.output_dir}",
        f"Threads: {config.threads}",
        f"CheckV database: {config.checkv_database}",
        f"CheckV environment: {config.checkv_environment}",
        f"CheckV host-evidence filter: {config.checkv_filter_host_evidence}",
        f"CheckV require viral genes: {config.checkv_require_viral_genes}",
        f"CheckV provirus policy: {config.checkv_provirus_policy}",
        f"Minimum extracted viral-region length: {config.checkv_region_min_length}",
        f"CheckV minimum completeness: {config.checkv_min_completeness}",
        f"CheckV remove missing completeness: {config.checkv_remove_missing_completeness}",
        f"CheckV maximum contamination: {config.checkv_max_contamination}",
        f"CheckV allowed qualities: {config.checkv_allowed_qualities or DEFAULT_QUALITIES}",
        f"MMseqs2 environment: {config.mmseqs_environment}",
        f"MMseqs2 minimum identity: {config.mmseqs_min_seq_id}",
        f"MMseqs2 coverage: {config.mmseqs_coverage}",
        f"MMseqs2 coverage mode: {config.mmseqs_cov_mode}",
        f"MMseqs2 cluster mode: {config.mmseqs_cluster_mode}",
        f"MMseqs2 E-value: {config.mmseqs_evalue}",
        f"MMseqs2 cluster reassignment: {config.mmseqs_cluster_reassign}",
        f"MMseqs2 sensitivity: {config.mmseqs_sensitivity}",
        f"MMseqs2 k-mer size: {config.mmseqs_kmer_size}",
        f"MMseqs2 maximum prefilter results: {config.mmseqs_max_seqs}",
        f"MMseqs2 sequence identity mode: {config.mmseqs_seq_id_mode}",
        f"MMseqs2 minimum alignment length: {config.mmseqs_min_aln_len}",
        f"MMseqs2 cluster steps: {config.mmseqs_cluster_steps}",
        f"MMseqs2 single-step clustering: {config.mmseqs_single_step_clustering}",
        f"MMseqs2 split memory limit: {config.mmseqs_split_memory_limit}",
        f"MMseqs2 database load mode: {config.mmseqs_db_load_mode}",
        f"MMseqs2 mask mode: {config.mmseqs_mask_mode}",
        f"MMseqs2 mask lower case: {config.mmseqs_mask_lower_case}",
        f"Final vOTU FASTA: {config.final_fasta}",
        f"Run manifest: {run_manifest_path(config)}",
    )
    _append_workflow_log(
        detailed_log,
        "INFO",
        "Saved configuration and input signature.",
        json.dumps(manifest["configuration"], ensure_ascii=False, sort_keys=True),
    )
    for index, command in enumerate(commands, 1):
        _append_workflow_log(
            detailed_log,
            "PLAN",
            f"Step {index}/{len(commands)}: {command.name}",
            f"Environment: {command.environment}",
            f"Working directory: {command.work_dir}",
            f"Step log: {command.log_file}",
            f"Command: {command.display_command()}",
            "Expected outputs:",
            *(f"  - {path}" for path in command.expected_outputs),
        )

    upstream_reran = False
    try:
        preflight_paths = []
        if config.stage in ("full", "curate", "cluster"):
            preflight_paths.extend(
                (("CheckV database", config.checkv_database),
                 ("CheckV Conda environment", config.checkv_environment))
            )
        if config.stage in ("full", "cluster"):
            preflight_paths.append(("MMseqs2 Conda environment", config.mmseqs_environment))
        missing = []
        for label, path in preflight_paths:
            exists = path.is_dir()
            _append_workflow_log(
                detailed_log,
                "PREFLIGHT",
                f"{label}: {'OK' if exists else 'MISSING'}",
                str(path),
            )
            if not exists:
                missing.append(path)
        if missing:
            raise FileNotFoundError(
                "Required database or Conda environment directories are missing: "
                + ", ".join(str(path) for path in missing)
            )
        for command in commands:
            command_executor.validate(command)
        _append_workflow_log(
            detailed_log,
            "PREFLIGHT",
            "All required database, environment, and working directory checks passed.",
        )

        for command in commands:
            outputs_complete = bool(command.expected_outputs) and all(
                output.exists() for output in command.expected_outputs
            )
            safely_completed = _step_manifest_is_completed(command)
            if resume and not upstream_reran and outputs_complete and safely_completed:
                manifest["skipped_steps"].append(command.name)
                _append_workflow_log(
                    detailed_log,
                    "SKIP",
                    f"Skipping verified completed step: {command.name}",
                    *(f"Existing output: {path}" for path in command.expected_outputs),
                )
                if _finish_empty_curation(config, command, commands, manifest, detailed_log):
                    return commands
                continue

            if resume or upstream_reran:
                _clean_step_outputs(command, config)
                _append_workflow_log(
                    detailed_log,
                    "CLEAN",
                    f"Removed step-owned stale outputs before rerun: {command.name}",
                )
            _append_workflow_log(
                detailed_log,
                "RUN",
                f"Starting step: {command.name}",
                f"Detailed step output: {command.log_file}",
            )
            command_executor.run(command, dry_run=False)
            manifest["executed_steps"].append(command.name)
            upstream_reran = True
            _append_workflow_log(
                detailed_log,
                "DONE",
                f"Completed step: {command.name}",
                *(f"Validated output: {path}" for path in command.expected_outputs),
            )
            if _finish_empty_curation(config, command, commands, manifest, detailed_log):
                return commands

        manifest.update(
            {
                "status": "completed",
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "detailed_log": str(detailed_log),
            }
        )
        _write_json(run_manifest_path(config), manifest)
        _append_workflow_log(
            detailed_log,
            "SUCCESS",
            "MetaVirome votus-cluster workflow completed successfully.",
            f"Final vOTU FASTA: {config.final_fasta}",
            f"Final CheckV summary: {config.final_quality_summary}",
            f"Executed steps: {len(manifest['executed_steps'])}",
            f"Skipped steps: {len(manifest['skipped_steps'])}",
        )
    except Exception as error:
        manifest.update(
            {
                "status": "failed",
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "error_type": type(error).__name__,
                "error": str(error),
                "detailed_log": str(detailed_log),
            }
        )
        _write_json(run_manifest_path(config), manifest)
        _append_workflow_log(
            detailed_log,
            "ERROR",
            "MetaVirome votus-cluster workflow failed.",
            f"Exception type: {type(error).__name__}",
            f"Exception message: {error}",
            "Python traceback:",
            traceback.format_exc().rstrip(),
            "Troubleshooting: inspect this workflow log, then inspect the most recent step log and its JSON execution record.",
            "Use --resume only with the identical input and settings. Use --force after changing any parameter.",
        )
        raise
    return commands
