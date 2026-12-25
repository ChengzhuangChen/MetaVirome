"""Orchestrate MetaVirome vOTU taxonomy classification."""

from dataclasses import dataclass, fields
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import traceback
from typing import Dict, List, Optional

from ..config import database_path, environment_path
from ..core.executor import (
    CommandSpec,
    CondaExecutor,
    completed_step_outputs_are_valid,
)
from ..core.provenance import provenance_record


RUN_MANIFEST_NAME = "taxonomy_classification_run.json"
TAXONOMY_DATABASE_FILES = (
    "NCBI_RefSeq_viral.dmnd",
    "pro2ictv_8_rank_tax.txt",
    "marker_VOG.hmm",
    "VOG_marker_table.txt",
    "IMGVR_high-quality_phage_vOTU_representatives.faa",
    "IMGVR_high-quality_phage_vOTU_representatives_pro2viral_gn_map.csv",
)
MANAGED_OUTPUT_NAMES = (
    "01_genomad_annotation",
    "02_protein_evidence",
    "03_gene_sharing_network",
    "logs",
    "vOTU_taxonomy.tsv",
    "vOTU_taxonomy_evidence.tsv",
    "taxonomy_summary.tsv",
)

MAIN_RUN_TAXONOMY_PROFILE = {
    "method": "integrated",
    "genomad_splits": 0,
    "genomad_sensitivity": 4.2,
    "genomad_evalue": 1e-3,
    "genomad_lenient_taxonomy": False,
    "genomad_full_ictv_lineage": False,
    "genomad_use_minimal_db": False,
    "genomad_cleanup": False,
    "genomad_verbose": True,
    "refseq_evalue": 1e-5,
    "refseq_query_cover": 50.0,
    "refseq_subject_cover": 50.0,
    "refseq_max_targets": 10000,
    "refseq_sensitivity": "default",
    "refseq_min_identity": None,
    "refseq_top": None,
    "refseq_block_size": None,
    "refseq_index_chunks": None,
    "refseq_matrix": "BLOSUM62",
    "refseq_min_protein_fraction": 0.30,
    "refseq_min_consensus": 0.50,
    "vog_report_evalue": 0.01,
    "vog_hit_evalue": 1e-5,
    "vog_min_bitscore": 40.0,
    "vog_max_sensitivity": False,
    "vog_disable_bias_filter": False,
    "vcontact_min_confidence": 0.90,
    "vcontact_rel_mode": "Diamond",
    "vcontact_pcs_mode": "MCL",
    "vcontact_vcs_mode": "ClusterONE",
    "evidence_priority": "refseq,vog,vcontact2,genomad",
}


@dataclass(frozen=True)
class TaxonomyClassificationConfig:
    """Configuration for standalone vOTU taxonomy classification."""

    input_votus: Path
    output_dir: Path
    database_root: Path
    conda_environment_root: Path
    method: str = "integrated"
    threads: int = 8
    genomad_splits: int = 0
    genomad_sensitivity: float = 4.2
    genomad_evalue: float = 1e-3
    genomad_lenient_taxonomy: bool = False
    genomad_full_ictv_lineage: bool = False
    genomad_use_minimal_db: bool = False
    genomad_cleanup: bool = False
    genomad_verbose: bool = True
    refseq_evalue: float = 1e-5
    refseq_query_cover: float = 50.0
    refseq_subject_cover: float = 50.0
    refseq_max_targets: int = 10000
    refseq_sensitivity: str = "default"
    refseq_min_identity: Optional[float] = None
    refseq_top: Optional[float] = None
    refseq_block_size: Optional[float] = None
    refseq_index_chunks: Optional[int] = None
    refseq_matrix: str = "BLOSUM62"
    refseq_min_protein_fraction: float = 0.30
    refseq_min_consensus: float = 0.50
    vog_report_evalue: float = 0.01
    vog_hit_evalue: float = 1e-5
    vog_min_bitscore: float = 40.0
    vog_max_sensitivity: bool = False
    vog_disable_bias_filter: bool = False
    vcontact_min_confidence: float = 0.90
    vcontact_rel_mode: str = "Diamond"
    vcontact_pcs_mode: str = "MCL"
    vcontact_vcs_mode: str = "ClusterONE"
    vcontact_cluster_one_jar: Optional[Path] = None
    evidence_priority: str = "refseq,vog,vcontact2,genomad"

    @property
    def tax_environment(self) -> Path:
        return environment_path(self.conda_environment_root, "Virome-Tax")

    @property
    def vcontact_environment(self) -> Path:
        return environment_path(self.conda_environment_root, "Virome-vContact2")

    @property
    def genomad_environment(self) -> Path:
        return environment_path(self.conda_environment_root, "Virome-geNomad")

    @property
    def taxonomy_database(self) -> Path:
        return database_path(self.database_root, "tax-classification")

    @property
    def genomad_database(self) -> Path:
        return database_path(self.database_root, "genomad")

    @property
    def cluster_one_jar(self) -> Path:
        return self.vcontact_cluster_one_jar or (
            self.vcontact_environment / "bin" / "cluster_one-1.0.jar"
        )

    @property
    def final_taxonomy(self) -> Path:
        return self.output_dir / "vOTU_taxonomy.tsv"

    @property
    def evidence_table(self) -> Path:
        return self.output_dir / "vOTU_taxonomy_evidence.tsv"

    @property
    def summary_table(self) -> Path:
        return self.output_dir / "taxonomy_summary.tsv"


def run_manifest_path(config: TaxonomyClassificationConfig) -> Path:
    return config.output_dir / RUN_MANIFEST_NAME


def workflow_log_path(config: TaxonomyClassificationConfig) -> Path:
    return config.output_dir / "logs" / "taxonomy_classification.log"


def _append_log(path: Path, level: str, message: str, *details: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).isoformat()
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"[{timestamp}] [{level}] {message}\n")
        for detail in details:
            for line in str(detail).splitlines() or [""]:
                handle.write(f"    {line}\n")


def _signature(path: Path) -> Dict[str, object]:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    stat = path.stat()
    return {"size": stat.st_size, "modified_time_ns": stat.st_mtime_ns, "sha256": digest.hexdigest()}


def _configuration_record(config: TaxonomyClassificationConfig) -> Dict[str, object]:
    record = {}
    for item in fields(config):
        value = getattr(config, item.name)
        record[item.name] = str(value) if isinstance(value, Path) else value
    record["input_signature"] = _signature(config.input_votus)
    databases = {"geNomad": config.genomad_database}
    environments = {"geNomad": config.genomad_environment}
    if config.method == "integrated":
        databases["taxonomy"] = config.taxonomy_database
        environments.update(
            {
                "taxonomy": config.tax_environment,
                "vContact2": config.vcontact_environment,
            }
        )
    record["resource_fingerprints"] = provenance_record(
        databases=databases,
        environments=environments,
    )
    return record


def _write_json(path: Path, content: Dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _safe_remove(path: Path, root: Path) -> None:
    if path.parent.resolve() != root.resolve():
        raise ValueError(f"Refusing to remove a path outside the taxonomy output root: {path}")
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def prepare_output_directory(config, *, force: bool, resume: bool, dry_run: bool):
    if force and resume:
        raise ValueError("force and resume cannot be enabled together")
    root = config.output_dir
    manifest_path = run_manifest_path(config)
    managed = [root / name for name in MANAGED_OUTPUT_NAMES]
    previous = manifest_path.exists() or any(path.exists() for path in managed)
    configuration = _configuration_record(config)
    previous_status = None
    if resume and previous:
        if not manifest_path.is_file():
            raise RuntimeError(
                f"Cannot safely resume because {RUN_MANIFEST_NAME} is missing; use --force."
            )
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        previous_status = old.get("status")
        if old.get("configuration") != configuration:
            raise RuntimeError(
                "Cannot resume because the input or taxonomy configuration changed; "
                "use --force or a new output directory."
            )
    elif previous and not force:
        raise FileExistsError(
            "The output directory already contains tax-classification results; "
            "use --resume for an identical run or --force to restart."
        )
    if dry_run:
        return {"mode": "dry-run", "configuration": configuration}

    root.mkdir(parents=True, exist_ok=True)
    if force:
        from ..core.output_safety import validate_config_cleanup
        validate_config_cleanup(config, (*managed, manifest_path))
        resolved = root.resolve()
        if resolved in (Path(resolved.anchor).resolve(), Path.home().resolve()):
            raise ValueError(f"Refusing to force-clean unsafe output path: {resolved}")
        input_path = config.input_votus.resolve()
        for path in managed:
            if input_path.is_relative_to(path.resolve()):
                raise ValueError(f"Input vOTU FASTA is inside a managed output path: {input_path}")
        for path in managed:
            _safe_remove(path, root)
        if manifest_path.exists():
            _safe_remove(manifest_path, root)

    manifest = {
        "status": "running",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "mode": "force" if force else "resume" if resume else "new",
        "configuration": configuration,
        "executed_steps": [],
        "skipped_steps": [],
    }
    if resume:
        manifest["resumed_from_status"] = previous_status
    _write_json(manifest_path, manifest)
    return manifest


def _step_completed(command: CommandSpec) -> bool:
    return completed_step_outputs_are_valid(command)


def _clean_step(command: CommandSpec, config: TaxonomyClassificationConfig) -> None:
    owned = {
        "geNomad protein and taxonomy annotation": (config.output_dir / "01_genomad_annotation",),
        "RefSeq and marker VOG evidence search": (config.output_dir / "02_protein_evidence",),
        "vContact2 reference network": (config.output_dir / "03_gene_sharing_network",),
        "MetaVirome taxonomy evidence integration": (
            config.final_taxonomy, config.evidence_table, config.summary_table,
        ),
        "Publish geNomad taxonomy": (
            config.final_taxonomy, config.evidence_table, config.summary_table,
        ),
    }[command.name]
    for path in owned:
        _safe_remove(path, config.output_dir)


def build_taxonomy_commands(config: TaxonomyClassificationConfig) -> List[CommandSpec]:
    """Build the selected taxonomy command chain."""
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    logs = config.output_dir / "logs"
    annotation_root = config.output_dir / "01_genomad_annotation"
    genomad_tool_output = annotation_root / "genomad_output"
    raw_taxonomy = annotation_root / "vOTU.Taxonomy.raw.tsv"
    proteins = annotation_root / "vOTUs.proteins.faa"
    protein_map = annotation_root / "vOTUs.protein_to_votu.csv"
    search_root = config.output_dir / "02_protein_evidence"
    diamond_output = search_root / "refseq" / "viral_refseq.diamond.tsv"
    hmm_output = search_root / "vog" / "marker_vog.hmmsearch.tblout"
    hmm_log = search_root / "vog" / "marker_vog.hmmsearch.stdout.log"
    network_root = config.output_dir / "03_gene_sharing_network"
    combined_proteins = network_root / "input" / "combined_query_reference.faa"
    combined_map = network_root / "input" / "combined_protein_map.csv"
    vcontact_output = network_root / "vcontact2_output"
    vcontact_overview = network_root / "genome_by_genome_overview.csv"

    genomad_argv = [
        "python", str(scripts / "run_genomad_taxonomy.py"),
        "--input", str(config.input_votus),
        "--tool-output", str(genomad_tool_output),
        "--database", str(config.genomad_database),
        "--threads", str(config.threads),
        "--splits", str(config.genomad_splits),
        "--sensitivity", str(config.genomad_sensitivity),
        "--evalue", str(config.genomad_evalue),
        "--taxonomy-copy", str(raw_taxonomy),
        "--protein-copy", str(proteins),
        "--protein-map", str(protein_map),
    ]
    if config.genomad_lenient_taxonomy:
        genomad_argv.append("--lenient-taxonomy")
    if config.genomad_full_ictv_lineage:
        genomad_argv.append("--full-ictv-lineage")
    if config.genomad_use_minimal_db:
        genomad_argv.append("--use-minimal-db")
    if config.genomad_cleanup:
        genomad_argv.append("--cleanup")
    if not config.genomad_verbose:
        genomad_argv.append("--quiet")

    commands = [
        CommandSpec(
            name="geNomad protein and taxonomy annotation",
            environment=config.genomad_environment,
            argv=tuple(genomad_argv),
            work_dir=config.output_dir,
            log_file=logs / "genomad_taxonomy.log",
            expected_outputs=(raw_taxonomy, proteins, protein_map),
        )
    ]

    integration_argv = [
        "python", str(scripts / "integrate_taxonomy_evidence.py"),
        "--method", config.method,
        "--input-votus", str(config.input_votus),
        "--genomad-taxonomy", str(raw_taxonomy),
        "--evidence-priority", config.evidence_priority,
        "--output", str(config.final_taxonomy),
        "--evidence-output", str(config.evidence_table),
        "--summary", str(config.summary_table),
    ]
    if config.genomad_full_ictv_lineage:
        integration_argv.append("--genomad-full-ictv-lineage")

    if config.method == "integrated":
        search_argv = [
            "python", str(scripts / "run_taxonomy_evidence_search.py"),
            "--proteins", str(proteins),
            "--refseq-db", str(config.taxonomy_database / "NCBI_RefSeq_viral.dmnd"),
            "--vog-hmm", str(config.taxonomy_database / "marker_VOG.hmm"),
            "--diamond-output", str(diamond_output),
            "--hmm-output", str(hmm_output),
            "--hmm-log", str(hmm_log),
            "--threads", str(config.threads),
            "--refseq-evalue", str(config.refseq_evalue),
            "--refseq-query-cover", str(config.refseq_query_cover),
            "--refseq-subject-cover", str(config.refseq_subject_cover),
            "--refseq-max-targets", str(config.refseq_max_targets),
            "--refseq-sensitivity", config.refseq_sensitivity,
            "--refseq-matrix", config.refseq_matrix,
            "--vog-report-evalue", str(config.vog_report_evalue),
        ]
        for option, value in (
            ("--refseq-min-identity", config.refseq_min_identity),
            ("--refseq-top", config.refseq_top),
            ("--refseq-block-size", config.refseq_block_size),
            ("--refseq-index-chunks", config.refseq_index_chunks),
        ):
            if value is not None:
                search_argv.extend((option, str(value)))
        if config.vog_max_sensitivity:
            search_argv.append("--vog-max-sensitivity")
        if config.vog_disable_bias_filter:
            search_argv.append("--vog-disable-bias-filter")
        commands.append(
            CommandSpec(
                name="RefSeq and marker VOG evidence search",
                environment=config.tax_environment,
                argv=tuple(search_argv),
                work_dir=config.output_dir,
                log_file=logs / "protein_taxonomy_evidence.log",
                expected_outputs=(diamond_output, hmm_output, hmm_log),
            )
        )
        vcontact_argv = [
            "python", str(scripts / "run_vcontact_taxonomy.py"),
            "--query-proteins", str(proteins),
            "--query-map", str(protein_map),
            "--reference-proteins", str(
                config.taxonomy_database / "IMGVR_high-quality_phage_vOTU_representatives.faa"
            ),
            "--reference-map", str(
                config.taxonomy_database
                / "IMGVR_high-quality_phage_vOTU_representatives_pro2viral_gn_map.csv"
            ),
            "--combined-proteins", str(combined_proteins),
            "--combined-map", str(combined_map),
            "--output-dir", str(vcontact_output),
            "--overview-copy", str(vcontact_overview),
            "--threads", str(config.threads),
            "--rel-mode", config.vcontact_rel_mode,
            "--pcs-mode", config.vcontact_pcs_mode,
            "--vcs-mode", config.vcontact_vcs_mode,
        ]
        if "ClusterONE" in (config.vcontact_pcs_mode, config.vcontact_vcs_mode):
            vcontact_argv.extend(("--cluster-one-jar", str(config.cluster_one_jar)))
        commands.append(
            CommandSpec(
                name="vContact2 reference network",
                environment=config.vcontact_environment,
                argv=tuple(vcontact_argv),
                work_dir=config.output_dir,
                log_file=logs / "vcontact2_taxonomy.log",
                expected_outputs=(vcontact_overview,),
            )
        )
        integration_argv.extend(
            (
                "--protein-map", str(protein_map),
                "--diamond-tsv", str(diamond_output),
                "--refseq-tax-map", str(config.taxonomy_database / "pro2ictv_8_rank_tax.txt"),
                "--hmm-tblout", str(hmm_output),
                "--vog-marker-table", str(config.taxonomy_database / "VOG_marker_table.txt"),
                "--vcontact-overview", str(vcontact_overview),
                "--imgvr-map", str(
                    config.taxonomy_database
                    / "IMGVR_high-quality_phage_vOTU_representatives_pro2viral_gn_map.csv"
                ),
                "--refseq-min-protein-fraction", str(config.refseq_min_protein_fraction),
                "--refseq-min-consensus", str(config.refseq_min_consensus),
                "--vog-hit-evalue", str(config.vog_hit_evalue),
                "--vog-min-bitscore", str(config.vog_min_bitscore),
                "--vcontact-min-confidence", str(config.vcontact_min_confidence),
            )
        )
        integration_name = "MetaVirome taxonomy evidence integration"
        integration_environment = config.tax_environment
    else:
        integration_name = "Publish geNomad taxonomy"
        integration_environment = config.genomad_environment

    commands.append(
        CommandSpec(
            name=integration_name,
            environment=integration_environment,
            argv=tuple(integration_argv),
            work_dir=config.output_dir,
            log_file=logs / "taxonomy_integration.log",
            expected_outputs=(config.final_taxonomy, config.evidence_table, config.summary_table),
        )
    )
    return commands


def _validate_config(config: TaxonomyClassificationConfig) -> None:
    if not config.input_votus.is_file() or config.input_votus.stat().st_size == 0:
        raise FileNotFoundError(f"Input vOTU FASTA is missing or empty: {config.input_votus}")
    if config.input_votus.suffix.lower() not in (".fa", ".fna", ".fasta"):
        raise ValueError("Input vOTUs must use .fa, .fna, or .fasta suffix")
    if config.method not in ("integrated", "genomad"):
        raise ValueError("method must be integrated or genomad")
    if config.threads < 1 or config.genomad_splits < 0:
        raise ValueError("threads must be positive and genomad_splits cannot be negative")
    if config.genomad_sensitivity < 0:
        raise ValueError("genomad_sensitivity cannot be negative")
    if config.genomad_evalue <= 0:
        raise ValueError("genomad_evalue must be positive")
    if config.method != "integrated":
        return
    positive = {
        "refseq_evalue": config.refseq_evalue,
        "vog_report_evalue": config.vog_report_evalue,
        "vog_hit_evalue": config.vog_hit_evalue,
    }
    if any(value <= 0 for value in positive.values()):
        raise ValueError("Integrated-mode E-value thresholds must be positive")
    if config.refseq_max_targets < 1:
        raise ValueError("refseq_max_targets must be positive")
    for name, value in (
        ("refseq_query_cover", config.refseq_query_cover),
        ("refseq_subject_cover", config.refseq_subject_cover),
    ):
        if not 0 <= value <= 100:
            raise ValueError(f"{name} must be between 0 and 100")
    for name, value in (
        ("refseq_min_identity", config.refseq_min_identity),
        ("refseq_top", config.refseq_top),
    ):
        if value is not None and not 0 <= value <= 100:
            raise ValueError(f"{name} must be between 0 and 100")
    if config.refseq_block_size is not None and config.refseq_block_size <= 0:
        raise ValueError("refseq_block_size must be positive")
    if config.refseq_index_chunks is not None and config.refseq_index_chunks < 1:
        raise ValueError("refseq_index_chunks must be positive")
    if config.refseq_sensitivity not in {
        "default", "faster", "fast", "mid-sensitive", "sensitive",
        "more-sensitive", "very-sensitive", "ultra-sensitive",
    }:
        raise ValueError("Unsupported DIAMOND sensitivity mode")
    if config.refseq_matrix not in {
        "BLOSUM45", "BLOSUM50", "BLOSUM62", "BLOSUM80", "BLOSUM90",
        "PAM30", "PAM70", "PAM250",
    }:
        raise ValueError("Unsupported DIAMOND scoring matrix")
    if config.vcontact_rel_mode not in {"Diamond", "BLASTP"}:
        raise ValueError("vContact2 0.11.3 supports Diamond or BLASTP in this workflow; its advertised MMSeqs2 branch is not implemented")
    if config.vcontact_pcs_mode not in {"MCL", "ClusterONE"}:
        raise ValueError("Unsupported vContact2 PC clustering mode")
    if config.vcontact_vcs_mode not in {"MCL", "ClusterONE"}:
        raise ValueError("Unsupported vContact2 VC clustering mode")
    for name, value in (
        ("refseq_min_protein_fraction", config.refseq_min_protein_fraction),
        ("refseq_min_consensus", config.refseq_min_consensus),
        ("vcontact_min_confidence", config.vcontact_min_confidence),
    ):
        if not 0 <= value <= 1:
            raise ValueError(f"{name} must be between 0 and 1")
    priority = [item.strip().lower() for item in config.evidence_priority.split(",") if item.strip()]
    if len(priority) != 4 or set(priority) != {"refseq", "vog", "vcontact2", "genomad"}:
        raise ValueError("evidence_priority must contain refseq,vog,vcontact2,genomad exactly once")


def required_resource_paths(config: TaxonomyClassificationConfig):
    """Return all selected taxonomy databases, files, and environments."""
    paths = [
        ("geNomad database", config.genomad_database),
        ("geNomad Conda environment", config.genomad_environment),
    ]
    if config.method == "integrated":
        paths.extend(
            (
                ("taxonomy database", config.taxonomy_database),
                ("taxonomy Conda environment", config.tax_environment),
                ("vContact2 Conda environment", config.vcontact_environment),
            )
        )
        if "ClusterONE" in (config.vcontact_pcs_mode, config.vcontact_vcs_mode):
            paths.append(("ClusterONE JAR", config.cluster_one_jar))
        paths.extend(
            (f"taxonomy database file {name}", config.taxonomy_database / name)
            for name in TAXONOMY_DATABASE_FILES
        )
    return paths


def run_taxonomy_classification(
    config: TaxonomyClassificationConfig,
    dry_run: bool = False,
    executor: CondaExecutor = None,
    force: bool = False,
    resume: bool = False,
) -> List[CommandSpec]:
    """Run the selected MetaVirome taxonomy workflow."""
    _validate_config(config)
    commands = build_taxonomy_commands(config)
    manifest = prepare_output_directory(
        config, force=force, resume=resume, dry_run=dry_run
    )
    if dry_run:
        return commands

    log = workflow_log_path(config)
    if not resume:
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("", encoding="utf-8")
    _append_log(
        log, "INFO", "MetaVirome tax-classification workflow started.",
        f"Mode: {manifest['mode']}", f"Method: {config.method}",
        f"Input vOTUs: {config.input_votus}", f"Output directory: {config.output_dir}",
        f"Threads: {config.threads}", f"geNomad database: {config.genomad_database}",
        f"Taxonomy database: {config.taxonomy_database if config.method == 'integrated' else 'not used'}",
        f"Evidence priority: {config.evidence_priority}",
    )
    for index, command in enumerate(commands, 1):
        _append_log(
            log, "PLAN", f"Step {index}/{len(commands)}: {command.name}",
            f"Environment: {command.environment}", f"Command: {command.display_command()}",
            *(f"Expected output: {path}" for path in command.expected_outputs),
        )

    command_executor = executor or CondaExecutor()
    upstream_reran = False
    try:
        missing = []
        for label, path in required_resource_paths(config):
            expects_file = "file" in label.lower() or "jar" in label.lower()
            exists = (
                path.is_file() and path.stat().st_size > 0
                if expects_file
                else path.is_dir()
            )
            _append_log(log, "PREFLIGHT", f"{label}: {'OK' if exists else 'MISSING'}", str(path))
            if not exists:
                missing.append(path)
        if missing:
            raise FileNotFoundError(
                "Required taxonomy resources are missing: " + ", ".join(str(path) for path in missing)
            )
        for command in commands:
            command_executor.validate(command)
        _append_log(log, "PREFLIGHT", "All selected environments, databases, and files passed validation.")

        for command in commands:
            complete = all(path.exists() for path in command.expected_outputs)
            if resume and not upstream_reran and complete and _step_completed(command):
                manifest["skipped_steps"].append(command.name)
                _append_log(log, "SKIP", f"Skipping verified completed step: {command.name}")
                continue
            if resume or upstream_reran:
                _clean_step(command, config)
                _append_log(log, "CLEAN", f"Removed stale outputs before rerun: {command.name}")
            _append_log(log, "RUN", f"Starting step: {command.name}", f"Step log: {command.log_file}")
            command_executor.run(command)
            manifest["executed_steps"].append(command.name)
            upstream_reran = True
            _append_log(log, "DONE", f"Completed step: {command.name}")

        manifest.update(
            {"status": "completed", "finished_at": datetime.now(timezone.utc).isoformat(), "detailed_log": str(log)}
        )
        _write_json(run_manifest_path(config), manifest)
        _append_log(
            log, "SUCCESS", "MetaVirome tax-classification completed successfully.",
            f"Canonical taxonomy: {config.final_taxonomy}",
            f"Evidence table: {config.evidence_table}",
            f"Summary: {config.summary_table}",
        )
    except Exception as error:
        manifest.update(
            {
                "status": "failed", "finished_at": datetime.now(timezone.utc).isoformat(),
                "error_type": type(error).__name__, "error": str(error), "detailed_log": str(log),
            }
        )
        _write_json(run_manifest_path(config), manifest)
        _append_log(
            log, "ERROR", "MetaVirome tax-classification failed.",
            f"Exception type: {type(error).__name__}", f"Exception message: {error}",
            "Python traceback:", traceback.format_exc().rstrip(),
            "Inspect this workflow log and the most recent step .log/.log.json files.",
        )
        raise
    return commands
