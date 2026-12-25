"""Execution adapter for the MetaVirome host-prediction module."""

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import traceback
from typing import Dict, List, Optional, Tuple

from ..config import database_path, environment_path
from ..core.executor import CommandSpec, CondaExecutor
from ..core.provenance import provenance_record


HOST_ENVIRONMENT = "Virome-cherry"
RUN_MANIFEST_NAME = "host_prediction_run.json"
MANAGED_OUTPUT_NAMES = (
    "work",
    "logs",
    "host_prediction.tsv",
    "host_prediction_summary.json",
)
BASE_DATABASE_FILES = (
    "genus2host.pkl",
    "genus2hostlineage.pkl",
    "hostacc2ncbi.pkl",
    "hostacc2gtdb.pkl",
    "RefVirus.faa",
    "RefVirus.dmnd",
    "RefVirus.csv",
    "database_aai.tsv",
    "taxid.csv",
    "nodes.csv",
    "names.csv",
)


@dataclass(frozen=True)
class HostPredictionConfig:
    input_votus: Path
    output_dir: Path
    database_root: Path
    conda_environment_root: Path
    mode: str = "basic"
    threads: int = 8
    min_length: int = 3000
    protein_alignment_coverage: float = 50.0
    aai_threshold: float = 75.0
    coverage_threshold: float = 80.0
    aai_min_shared_genes: int = 15
    mcl_inflation: float = 2.0
    lca_threshold: float = 0.5
    mag_dir: Optional[Path] = None
    gtdb_file: Optional[Path] = None
    prophage_min_identity: float = 98.0
    prophage_min_coverage: float = 0.0
    prophage_min_length: int = 1000
    mag_crispr_enabled: bool = True
    mag_crispr_task: str = "blastn"
    mag_crispr_min_identity: float = 90.0
    mag_crispr_min_coverage: float = 90.0
    mag_trna_enabled: bool = True
    mag_trna_min_identity: float = 90.0
    mag_trna_min_coverage: float = 95.0
    mag_kmer_enabled: bool = True
    mag_kmer_protein_coverage: float = 50.0
    crispr_enabled: bool = True
    crispr_task: str = "blastn"
    crispr_evalue: float = 1.0
    crispr_max_targets: int = 25
    crispr_min_identity: float = 90.0
    crispr_min_coverage: float = 90.0
    max_alt_hosts: int = 5

    @property
    def environment(self) -> Path:
        return environment_path(self.conda_environment_root, HOST_ENVIRONMENT)

    @property
    def database(self) -> Path:
        return database_path(self.database_root, "phabox2-host")

    @property
    def result_tsv(self) -> Path:
        return self.output_dir / "host_prediction.tsv"

    @property
    def summary_json(self) -> Path:
        return self.output_dir / "host_prediction_summary.json"

    @property
    def detailed_log(self) -> Path:
        return self.output_dir / "logs" / "host_prediction.log"


def run_manifest_path(config: HostPredictionConfig) -> Path:
    return config.output_dir / RUN_MANIFEST_NAME


def _append_workflow_log(config: HostPredictionConfig, level: str, message: str) -> None:
    path = config.output_dir / "logs" / "host_prediction_workflow.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).isoformat()
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"[{timestamp}] [{level}] {message}\n")


def _file_signature(path: Path, *, include_hash: bool) -> Dict[str, object]:
    stat = path.stat()
    signature: Dict[str, object] = {
        "path": str(path.resolve()),
        "size": stat.st_size,
        "modified_time_ns": stat.st_mtime_ns,
    }
    if include_hash:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        signature["sha256"] = digest.hexdigest()
    return signature


def _mag_fastas(mag_dir: Path) -> Tuple[Path, ...]:
    return tuple(
        sorted(
            (
                path
                for path in mag_dir.iterdir()
                if path.is_file() and path.suffix.lower() in (".fa", ".fna", ".fasta")
            ),
            key=str,
        )
    )


def validate_host_prediction_config(
    config: HostPredictionConfig,
    *,
    allow_missing_gtdb_file: bool = False,
) -> None:
    if not config.input_votus.is_file() or config.input_votus.stat().st_size == 0:
        raise FileNotFoundError(f"Input vOTU FASTA does not exist: {config.input_votus}")
    if config.input_votus.suffix.lower() not in (".fa", ".fna", ".fasta"):
        raise ValueError("Input vOTUs must use .fa, .fna, or .fasta suffix")
    if config.mode not in ("basic", "mag"):
        raise ValueError("Host prediction mode must be basic or mag")
    if config.threads < 1:
        raise ValueError("threads must be positive")
    if config.min_length < 1000:
        raise ValueError("min_length must be at least 1000 bp")
    for name, value in (
        ("protein_alignment_coverage", config.protein_alignment_coverage),
        ("aai_threshold", config.aai_threshold),
        ("coverage_threshold", config.coverage_threshold),
        ("prophage_min_identity", config.prophage_min_identity),
        ("prophage_min_coverage", config.prophage_min_coverage),
        ("crispr_min_identity", config.crispr_min_identity),
        ("crispr_min_coverage", config.crispr_min_coverage),
        ("mag_crispr_min_identity", config.mag_crispr_min_identity),
        ("mag_crispr_min_coverage", config.mag_crispr_min_coverage),
        ("mag_trna_min_identity", config.mag_trna_min_identity),
        ("mag_trna_min_coverage", config.mag_trna_min_coverage),
        ("mag_kmer_protein_coverage", config.mag_kmer_protein_coverage),
    ):
        if not 0 <= value <= 100:
            raise ValueError(f"{name} must be between 0 and 100")
    if config.aai_min_shared_genes < 1:
        raise ValueError("aai_min_shared_genes must be positive")
    if config.mcl_inflation <= 1:
        raise ValueError("mcl_inflation must be greater than 1")
    if not 0 < config.lca_threshold <= 1:
        raise ValueError("lca_threshold must be greater than 0 and at most 1")
    if config.prophage_min_length < 100:
        raise ValueError("prophage_min_length must be at least 100 bp")
    if config.mag_crispr_task not in ("blastn-short", "blastn"):
        raise ValueError("mag_crispr_task must be blastn-short or blastn")
    if config.crispr_task not in ("blastn-short", "blastn"):
        raise ValueError("crispr_task must be blastn-short or blastn")
    if config.crispr_evalue <= 0:
        raise ValueError("crispr_evalue must be positive")
    if config.crispr_max_targets < 1:
        raise ValueError("crispr_max_targets must be positive")
    if config.max_alt_hosts < 0:
        raise ValueError("max_alt_hosts cannot be negative")

    if config.mode == "mag":
        if config.mag_dir is None or config.gtdb_file is None:
            raise ValueError("MAG mode requires both --mag_dir and --gtdb_file")
        if not config.mag_dir.is_dir():
            raise FileNotFoundError(f"MAG directory does not exist: {config.mag_dir}")
        if not _mag_fastas(config.mag_dir):
            raise ValueError("MAG directory contains no .fa, .fna, or .fasta files")
        if not allow_missing_gtdb_file and not config.gtdb_file.is_file():
            raise FileNotFoundError(f"GTDB-Tk summary does not exist: {config.gtdb_file}")
    elif config.mag_dir is not None or config.gtdb_file is not None:
        raise ValueError("--mag_dir and --gtdb_file are valid only in MAG mode")


def _configuration_record(config: HostPredictionConfig) -> Dict[str, object]:
    record = {
        key: str(value) if isinstance(value, Path) else value
        for key, value in asdict(config).items()
    }
    record["input_signature"] = _file_signature(config.input_votus, include_hash=True)
    record["resource_fingerprints"] = provenance_record(
        databases={"PhaBOX2 host": config.database},
        environments={"PhaBOX2 host": config.environment},
    )
    if config.mode == "mag":
        record["gtdb_signature"] = _file_signature(config.gtdb_file, include_hash=True)
        record["mag_signatures"] = [
            _file_signature(path, include_hash=True)
            for path in _mag_fastas(config.mag_dir)
        ]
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
    config: HostPredictionConfig,
    *,
    force: bool,
    resume: bool,
    dry_run: bool,
) -> Tuple[Dict[str, object], bool]:
    if force and resume:
        raise ValueError("force and resume cannot be enabled together")
    output_root = config.output_dir
    manifest_path = run_manifest_path(config)
    managed_paths = [output_root / name for name in MANAGED_OUTPUT_NAMES]
    previous_results = manifest_path.exists() or any(path.exists() for path in managed_paths)
    configuration = _configuration_record(config)
    skip_completed = False

    if resume:
        if not manifest_path.is_file():
            raise RuntimeError("Cannot resume host prediction without its run manifest")
        previous = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(previous, dict):
            raise RuntimeError("Invalid host-prediction run manifest; use a new output directory or --force")
        if previous.get("configuration") != configuration:
            raise RuntimeError(
                "Cannot resume because the configuration or an input file changed"
            )
        if previous.get("status") != "completed":
            raise RuntimeError(
                "Host prediction cannot safely resume an incomplete internal pipeline; "
                "use --force after correcting the cause"
            )
        skip_completed = all(path.is_file() and path.stat().st_size > 0
                             for path in (config.result_tsv, config.summary_json))
        if not skip_completed:
            raise RuntimeError(
                "Completed host-prediction manifest has missing outputs; use --force"
            )
        current_outputs = [_file_signature(path, include_hash=True)
                           for path in (config.result_tsv, config.summary_json)]
        if previous.get("output_fingerprints") != current_outputs:
            raise RuntimeError("Host-prediction outputs changed or have no saved fingerprints; use --force or a new output directory")
    elif previous_results and not force:
        raise FileExistsError(
            "The output directory already contains host-prediction results; "
            "use --resume for an identical completed run or --force to restart"
        )

    if dry_run:
        return {"status": "dry-run", "configuration": configuration}, skip_completed

    if skip_completed:
        # Preserve the original completion time, output fingerprints and diagnostics.
        return previous, True

    output_root.mkdir(parents=True, exist_ok=True)
    if force:
        from ..core.output_safety import validate_config_cleanup
        validate_config_cleanup(config, (*managed_paths, manifest_path))
        resolved_root = output_root.resolve()
        if resolved_root in (Path(resolved_root.anchor).resolve(), Path.home().resolve()):
            raise ValueError(f"Refusing to force-clean unsafe output: {resolved_root}")
        protected_inputs = [config.input_votus]
        if config.mag_dir is not None:
            protected_inputs.append(config.mag_dir)
        if config.gtdb_file is not None:
            protected_inputs.append(config.gtdb_file)
        for managed_path in managed_paths:
            resolved_managed = managed_path.resolve()
            for protected in protected_inputs:
                if protected.resolve().is_relative_to(resolved_managed):
                    raise ValueError(
                        f"Refusing to force-clean input inside managed output: {protected}"
                    )
        for path in managed_paths:
            _remove_managed_path(path, output_root)
        if manifest_path.exists() or manifest_path.is_symlink():
            _remove_managed_path(manifest_path, output_root)

    manifest = {
        "status": "completed" if skip_completed else "running",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "mode": "force" if force else "resume" if resume else "new",
        "configuration": configuration,
        "skipped_completed_run": skip_completed,
    }
    _write_json(manifest_path, manifest)
    return manifest, skip_completed


def required_database_paths(config: HostPredictionConfig) -> Tuple[Path, ...]:
    paths = [config.database / name for name in BASE_DATABASE_FILES]
    if config.crispr_enabled:
        paths.append(config.database / "CRISPRs_acc2host.pkl")
    if config.mode == "mag" and config.mag_crispr_enabled:
        paths.append(config.database / "CRT1.2-CLI.jar")
    if config.mode == "mag" and config.mag_kmer_enabled:
        paths.extend(config.database / "cherry" / f"{index}.m" for index in range(1, 6))
    return tuple(paths)


def _blast_database_prefix_exists(prefix: Path) -> bool:
    """Require the non-empty nucleotide BLAST index triplet used by this DB."""
    return all(Path(str(prefix) + suffix).is_file()
               and Path(str(prefix) + suffix).stat().st_size > 0
               for suffix in (".nhr", ".nin", ".nsq"))


def preflight_host_prediction_runtime(config: HostPredictionConfig) -> None:
    """Validate Virome-cherry and all selected PhaBOX2 database assets."""
    missing_database_paths = [
        path for path in required_database_paths(config)
        if not path.is_file() or path.stat().st_size == 0
    ]
    crispr_prefix = config.database / "crispr_db" / "allCRISPRs"
    if config.crispr_enabled and not _blast_database_prefix_exists(crispr_prefix):
        missing_database_paths.append(crispr_prefix)
    if missing_database_paths:
        raise FileNotFoundError(
            "Required cherry_db files are missing: "
            + ", ".join(str(path) for path in missing_database_paths)
        )
    if not config.environment.is_dir():
        raise FileNotFoundError(
            f"Required Virome-cherry Conda environment is missing: {config.environment}"
        )


def build_host_prediction_command(config: HostPredictionConfig) -> CommandSpec:
    script = Path(__file__).resolve().parents[1] / "scripts" / "run_host_prediction.py"
    argv: List[str] = [
        "python",
        str(script),
        "--input",
        str(config.input_votus),
        "--output-dir",
        str(config.output_dir),
        "--database",
        str(config.database),
        "--mode",
        config.mode,
        "--threads",
        str(config.threads),
        "--min-length",
        str(config.min_length),
        "--protein-alignment-coverage",
        str(config.protein_alignment_coverage),
        "--aai-threshold",
        str(config.aai_threshold),
        "--coverage-threshold",
        str(config.coverage_threshold),
        "--aai-min-shared-genes",
        str(config.aai_min_shared_genes),
        "--mcl-inflation",
        str(config.mcl_inflation),
        "--lca-threshold",
        str(config.lca_threshold),
        "--prophage-min-identity",
        str(config.prophage_min_identity),
        "--prophage-min-coverage",
        str(config.prophage_min_coverage),
        "--prophage-min-length",
        str(config.prophage_min_length),
        "--mag-crispr-task",
        config.mag_crispr_task,
        "--mag-crispr-min-identity",
        str(config.mag_crispr_min_identity),
        "--mag-crispr-min-coverage",
        str(config.mag_crispr_min_coverage),
        "--mag-trna-min-identity",
        str(config.mag_trna_min_identity),
        "--mag-trna-min-coverage",
        str(config.mag_trna_min_coverage),
        "--mag-kmer-protein-coverage",
        str(config.mag_kmer_protein_coverage),
        "--crispr-evalue",
        str(config.crispr_evalue),
        "--crispr-task",
        config.crispr_task,
        "--crispr-max-targets",
        str(config.crispr_max_targets),
        "--crispr-min-identity",
        str(config.crispr_min_identity),
        "--crispr-min-coverage",
        str(config.crispr_min_coverage),
        "--max-alt-hosts",
        str(config.max_alt_hosts),
    ]
    if config.mode == "mag":
        argv.extend(("--mag-dir", str(config.mag_dir), "--gtdb-file", str(config.gtdb_file)))
    if not config.crispr_enabled:
        argv.append("--no-crispr")
    if not config.mag_crispr_enabled:
        argv.append("--no-mag-crispr")
    if not config.mag_trna_enabled:
        argv.append("--no-mag-trna")
    if not config.mag_kmer_enabled:
        argv.append("--no-mag-kmer")
    return CommandSpec(
        name="Host prediction",
        environment=config.environment,
        argv=tuple(argv),
        work_dir=config.output_dir,
        log_file=config.detailed_log,
        expected_outputs=(config.result_tsv, config.summary_json),
    )


def run_host_prediction(
    config: HostPredictionConfig,
    *,
    dry_run: bool = False,
    resume: bool = False,
    force: bool = False,
    executor: Optional[CondaExecutor] = None,
) -> CommandSpec:
    validate_host_prediction_config(config)
    preflight_host_prediction_runtime(config)
    command = build_host_prediction_command(config)
    manifest, skip_completed = prepare_output_directory(
        config,
        force=force,
        resume=resume,
        dry_run=dry_run,
    )
    if dry_run:
        return command

    _append_workflow_log(
        config,
        "INFO",
        f"Host prediction started: mode={config.mode}; environment={config.environment}; database={config.database}",
    )
    if skip_completed:
        _append_workflow_log(
            config,
            "SKIP",
            "Identical completed host-prediction run verified; no command was executed.",
        )
        return command

    try:
        _append_workflow_log(
            config,
            "PREFLIGHT",
            "Conda environment, cherry_db files, and input files passed validation.",
        )
        command_executor = executor or CondaExecutor()
        command_executor.validate(command)
        command_executor.run(command)
        manifest.update(
            {
                "status": "completed",
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "result_tsv": str(config.result_tsv),
                "summary_json": str(config.summary_json),
                "output_fingerprints": [_file_signature(path, include_hash=True)
                                        for path in (config.result_tsv, config.summary_json)],
            }
        )
        _write_json(run_manifest_path(config), manifest)
        _append_workflow_log(
            config,
            "SUCCESS",
            f"Host prediction completed successfully: {config.result_tsv}",
        )
    except Exception as error:
        manifest.update(
            {
                "status": "failed",
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "error_type": type(error).__name__,
                "error": str(error),
            }
        )
        _write_json(run_manifest_path(config), manifest)
        _append_workflow_log(
            config,
            "ERROR",
            "Host prediction failed: "
            f"{type(error).__name__}: {error}\n{traceback.format_exc().rstrip()}",
        )
        raise
    return command
