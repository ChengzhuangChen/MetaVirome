"""Orchestrate DeePhage and PhaTYP virus lifestyle prediction."""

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
from ..scripts.run_phatyp import validate_midfolder, validate_protein_mapping
from .deephage import MODEL_FILES


RUN_MANIFEST_NAME = "lifestyle_prediction_run.json"
MANAGED_OUTPUT_NAMES = (
    "01_deephage",
    "01_phatyp",
    "logs",
    "vOTU_lifestyle.tsv",
    "lifestyle_summary.tsv",
)
METHOD_ENVIRONMENTS = {
    "deephage": "Virome-DeePhage",
    "phatyp": "Virome-PhaBOX2",
}
MAIN_RUN_LIFESTYLE_PROFILE = {
    "method": "deephage",
    "deephage_cutoff": 0.4,
    "deephage_batch_size": 128,
    "deephage_strict_bases": False,
    "deephage_progress_every": 1000,
    "deephage_verify_checksums": True,
}


@dataclass(frozen=True)
class LifestylePredictionConfig:
    """Configuration for standalone virus lifestyle prediction."""

    input_votus: Path
    output_dir: Path
    database_root: Optional[Path]
    conda_environment_root: Path
    method: str = "deephage"
    threads: int = 8
    deephage_cutoff: float = 0.4
    deephage_batch_size: int = 128
    deephage_strict_bases: bool = False
    deephage_progress_every: int = 1000
    deephage_verify_checksums: bool = True
    phatyp_min_length: int = 5000
    phatyp_proteins: Optional[Path] = None
    phatyp_midfolder: Optional[str] = None
    phatyp_protein_coverage: Optional[float] = None
    phatyp_result_file: Optional[Path] = None
    phatyp_runtime_check: bool = True

    @property
    def environment(self) -> Path:
        return environment_path(
            self.conda_environment_root,
            METHOD_ENVIRONMENTS[self.method],
        )

    @property
    def phabox2_database(self) -> Path:
        if self.database_root is None:
            raise ValueError(
                "A MetaVirome database root is required for the PhaTYP method"
            )
        return database_path(self.database_root, "lifestyle-phatyp")

    @property
    def deephage_model_dir(self) -> Path:
        """Return the bundled, non-configurable DeePhage model directory."""
        return Path(__file__).resolve().parent / "deephage_models"

    @property
    def final_table(self) -> Path:
        return self.output_dir / "vOTU_lifestyle.tsv"

    @property
    def summary_table(self) -> Path:
        return self.output_dir / "lifestyle_summary.tsv"


def run_manifest_path(config: LifestylePredictionConfig) -> Path:
    return config.output_dir / RUN_MANIFEST_NAME


def workflow_log_path(config: LifestylePredictionConfig) -> Path:
    return config.output_dir / "logs" / "lifestyle_prediction.log"


def _append_log(path: Path, level: str, message: str, *details: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).isoformat()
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


def _configuration_record(config: LifestylePredictionConfig) -> Dict[str, object]:
    record = {}
    for item in fields(config):
        value = getattr(config, item.name)
        record[item.name] = str(value) if isinstance(value, Path) else value
    record["input_signature"] = _input_signature(config.input_votus)
    if config.phatyp_proteins is not None:
        record["phatyp_proteins_signature"] = _input_signature(
            config.phatyp_proteins
        )
    model_files = {}
    databases = {}
    if config.method == "deephage":
        model_files = {
            filename: config.deephage_model_dir / filename
            for filename in MODEL_FILES.values()
        }
        model_files["SHA256SUMS"] = config.deephage_model_dir / "SHA256SUMS"
    else:
        databases["PhaBOX2"] = config.phabox2_database
    record["resource_fingerprints"] = provenance_record(
        databases=databases,
        environments={config.method: config.environment},
        model_files=model_files,
    )
    return record


def _write_json(path: Path, content: Dict[str, object]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(content, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _remove_managed_path(path: Path, root: Path) -> None:
    if path.parent.resolve() != root.resolve():
        raise ValueError(f"Refusing to remove path outside lifestyle output: {path}")
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def prepare_output_directory(
    config: LifestylePredictionConfig,
    *,
    force: bool,
    resume: bool,
    dry_run: bool,
) -> Dict[str, object]:
    if force and resume:
        raise ValueError("force and resume cannot be enabled together")
    root = config.output_dir
    manifest_path = run_manifest_path(config)
    managed = [root / name for name in MANAGED_OUTPUT_NAMES]
    previous = manifest_path.exists() or any(
        path.exists() or path.is_symlink() for path in managed
    )
    configuration = _configuration_record(config)
    previous_status = None
    if resume and previous:
        if not manifest_path.is_file():
            raise RuntimeError(
                f"Cannot safely resume because {RUN_MANIFEST_NAME} is missing; use --force."
            )
        previous_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        previous_status = previous_manifest.get("status")
        if previous_manifest.get("configuration") != configuration:
            raise RuntimeError(
                "Cannot resume because the input or lifestyle configuration changed; "
                "use --force or a new output directory."
            )
    elif previous and not force:
        raise FileExistsError(
            "The output directory already contains votus-lifestyle-prediction results; "
            "use --resume for an identical run or --force to restart."
        )
    if dry_run:
        return {"status": "dry-run", "configuration": configuration}

    root.mkdir(parents=True, exist_ok=True)
    if force:
        from ..core.output_safety import validate_config_cleanup
        validate_config_cleanup(config, (*managed, manifest_path))
        resolved_root = root.resolve()
        filesystem_root = Path(resolved_root.anchor).resolve()
        if resolved_root in (filesystem_root, Path.home().resolve()):
            raise ValueError(f"Refusing to force-clean unsafe output: {resolved_root}")
        input_path = config.input_votus.resolve()
        for path in managed:
            if input_path.is_relative_to(path.resolve()):
                raise ValueError(
                    f"Input vOTU FASTA is inside a managed output path: {input_path}"
                )
        for path in managed:
            _remove_managed_path(path, root)
        if manifest_path.exists() or manifest_path.is_symlink():
            _remove_managed_path(manifest_path, root)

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


def build_lifestyle_commands(config: LifestylePredictionConfig) -> List[CommandSpec]:
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    logs = config.output_dir / "logs"
    if config.method == "deephage":
        method_dir = config.output_dir / "01_deephage"
        raw_table = method_dir / "deephage_prediction.csv"
        tool_argv = [
            "python",
            str(Path(__file__).resolve().parent / "deephage.py"),
            str(config.input_votus),
            str(raw_table),
            "--model-dir",
            str(config.deephage_model_dir),
            "--cutoff",
            str(config.deephage_cutoff),
            "--batch-size",
            str(config.deephage_batch_size),
            "--progress-every",
            str(config.deephage_progress_every),
        ]
        if config.deephage_strict_bases:
            tool_argv.append("--strict-bases")
        if not config.deephage_verify_checksums:
            tool_argv.append("--skip-checksum-verification")
        tool_name = "DeePhage lifestyle prediction"
        tool_log = logs / "deephage.log"
        minimum_predicted_length = 0
        extra_environment = {
            "OMP_NUM_THREADS": str(config.threads),
            "MKL_NUM_THREADS": str(config.threads),
            "OPENBLAS_NUM_THREADS": str(config.threads),
            "NUMEXPR_NUM_THREADS": str(config.threads),
            "KERAS_BACKEND": "tensorflow",
            "TF_CPP_MIN_LOG_LEVEL": "2",
        }
    else:
        method_dir = config.output_dir / "01_phatyp"
        raw_table = method_dir / "phatyp_prediction.raw.tsv"
        tool_output = method_dir / "phabox2_output"
        tool_argv = [
            "python",
            str(scripts / "run_phatyp.py"),
            "--input",
            str(config.input_votus),
            "--output-dir",
            str(tool_output),
            "--database",
            str(config.phabox2_database),
            "--threads",
            str(config.threads),
            "--min-length",
            str(config.phatyp_min_length),
            "--raw-result-copy",
            str(raw_table),
        ]
        if config.phatyp_result_file is not None:
            tool_argv.extend(("--result-file", str(config.phatyp_result_file)))
        if config.phatyp_proteins is not None:
            tool_argv.extend(("--proteins", str(config.phatyp_proteins)))
        if config.phatyp_midfolder is not None:
            tool_argv.extend(("--midfolder", config.phatyp_midfolder))
        if config.phatyp_protein_coverage is not None:
            tool_argv.extend(
                ("--protein-coverage", str(config.phatyp_protein_coverage))
            )
        if not config.phatyp_runtime_check:
            tool_argv.append("--skip-runtime-check")
        tool_name = "PhaTYP lifestyle prediction"
        tool_log = logs / "phatyp.log"
        minimum_predicted_length = config.phatyp_min_length
        extra_environment = {}

    normalize_argv = (
        "python",
        str(scripts / "normalize_lifestyle_predictions.py"),
        "--input-votus",
        str(config.input_votus),
        "--raw-table",
        str(raw_table),
        "--output",
        str(config.final_table),
        "--summary",
        str(config.summary_table),
        "--method",
        config.method,
        "--minimum-predicted-length",
        str(minimum_predicted_length),
    )
    return [
        CommandSpec(
            name=tool_name,
            environment=config.environment,
            argv=tuple(tool_argv),
            work_dir=config.output_dir,
            log_file=tool_log,
            expected_outputs=(raw_table,),
            extra_environment=extra_environment,
        ),
        CommandSpec(
            name="Publish canonical lifestyle predictions",
            environment=config.environment,
            argv=normalize_argv,
            work_dir=config.output_dir,
            log_file=logs / "publish_lifestyle.log",
            expected_outputs=(config.final_table, config.summary_table),
        ),
    ]


def _validate_config(config: LifestylePredictionConfig) -> None:
    if not config.input_votus.is_file() or config.input_votus.stat().st_size == 0:
        raise FileNotFoundError(f"Input vOTU FASTA is missing or empty: {config.input_votus}")
    if config.input_votus.suffix.lower() not in (".fa", ".fna", ".fasta"):
        raise ValueError("Input vOTUs must use .fa, .fna, or .fasta suffix")
    if config.method not in METHOD_ENVIRONMENTS:
        raise ValueError("method must be deephage or phatyp")
    if config.method == "phatyp" and config.database_root is None:
        raise ValueError("database_root is required for the PhaTYP method")
    if config.threads < 1:
        raise ValueError("threads must be positive")
    if not 0 <= config.deephage_cutoff < 1:
        raise ValueError("deephage_cutoff must be in the interval [0, 1)")
    if config.deephage_batch_size < 1:
        raise ValueError("deephage_batch_size must be positive")
    if config.deephage_progress_every < 0:
        raise ValueError("deephage_progress_every cannot be negative")
    if config.phatyp_min_length < 1000:
        raise ValueError("phatyp_min_length must be at least 1000 bp")
    if config.phatyp_proteins is not None and (
        not config.phatyp_proteins.is_file()
        or config.phatyp_proteins.stat().st_size == 0
    ):
        raise FileNotFoundError(
            f"PhaTYP protein FASTA is missing or empty: {config.phatyp_proteins}"
        )
    if config.phatyp_proteins is not None:
        validate_protein_mapping(config.input_votus, config.phatyp_proteins)
    if config.phatyp_midfolder is not None:
        validate_midfolder(config.phatyp_midfolder)
    if config.phatyp_protein_coverage is not None and not (
        0 <= config.phatyp_protein_coverage <= 100
    ):
        raise ValueError("phatyp_protein_coverage must be between 0 and 100")


def required_resource_paths(config: LifestylePredictionConfig):
    """Return all resources required by the selected lifestyle method."""
    paths = [(f"{config.method} Conda environment", config.environment, "directory")]
    if config.method == "deephage":
        paths.extend(
            (
                f"DeePhage model {filename}",
                config.deephage_model_dir / filename,
                "file",
            )
            for filename in MODEL_FILES.values()
        )
    else:
        paths.append(("PhaBOX2 database", config.phabox2_database, "directory"))
        if config.phatyp_proteins is not None:
            paths.append(
                ("PhaTYP protein FASTA", config.phatyp_proteins, "file")
            )
    return paths


def _clean_step(command: CommandSpec, config: LifestylePredictionConfig) -> None:
    if command.name == "DeePhage lifestyle prediction":
        paths = (config.output_dir / "01_deephage",)
    elif command.name == "PhaTYP lifestyle prediction":
        paths = (config.output_dir / "01_phatyp",)
    elif command.name == "Publish canonical lifestyle predictions":
        paths = (config.final_table, config.summary_table)
    else:
        raise ValueError(f"No managed output mapping exists for step: {command.name}")
    for path in paths:
        _remove_managed_path(path, config.output_dir)


def run_lifestyle_prediction(
    config: LifestylePredictionConfig,
    dry_run: bool = False,
    executor: CondaExecutor = None,
    force: bool = False,
    resume: bool = False,
) -> List[CommandSpec]:
    """Run the selected lifestyle predictor and publish canonical results."""
    _validate_config(config)
    commands = build_lifestyle_commands(config)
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
        log,
        "INFO",
        "MetaVirome votus-lifestyle-prediction workflow started.",
        f"Mode: {manifest['mode']}",
        f"Method: {config.method}",
        f"Input vOTUs: {config.input_votus}",
        f"Output directory: {config.output_dir}",
        f"Threads: {config.threads}",
        f"Environment: {config.environment}",
        f"Bundled DeePhage model directory: {config.deephage_model_dir if config.method == 'deephage' else 'not used'}",
        f"PhaBOX2 database: {config.phabox2_database if config.method == 'phatyp' else 'not used'}",
        f"Final lifestyle table: {config.final_table}",
    )
    for index, command in enumerate(commands, 1):
        _append_log(
            log,
            "PLAN",
            f"Step {index}/{len(commands)}: {command.name}",
            f"Environment: {command.environment}",
            f"Step log: {command.log_file}",
            f"Command: {command.display_command()}",
            *(f"Expected output: {path}" for path in command.expected_outputs),
        )

    command_executor = executor or CondaExecutor()
    upstream_reran = False
    try:
        missing = []
        for label, path, kind in required_resource_paths(config):
            exists = (
                path.is_file() and path.stat().st_size > 0
                if kind == "file"
                else path.is_dir()
            )
            _append_log(log, "PREFLIGHT", f"{label}: {'OK' if exists else 'MISSING'}", str(path))
            if not exists:
                missing.append(path)
        if missing:
            raise FileNotFoundError(
                "Required votus-lifestyle-prediction resources are missing: "
                + ", ".join(str(path) for path in missing)
            )
        for command in commands:
            command_executor.validate(command)
        _append_log(log, "PREFLIGHT", "All selected environments and resources passed validation.")

        for command in commands:
            complete = bool(command.expected_outputs) and all(
                path.exists() for path in command.expected_outputs
            )
            if (
                resume
                and not upstream_reran
                and complete
                and completed_step_outputs_are_valid(command)
            ):
                manifest["skipped_steps"].append(command.name)
                _append_log(log, "SKIP", f"Skipping fingerprint-verified step: {command.name}")
                continue
            if resume or upstream_reran:
                _clean_step(command, config)
                _append_log(log, "CLEAN", f"Removed stale outputs before rerun: {command.name}")
            _append_log(log, "RUN", f"Starting step: {command.name}")
            command_executor.run(command)
            manifest["executed_steps"].append(command.name)
            upstream_reran = True
            _append_log(
                log,
                "DONE",
                f"Completed step: {command.name}",
                *(f"Validated output: {path}" for path in command.expected_outputs),
            )

        manifest.update(
            {
                "status": "completed",
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "detailed_log": str(log),
            }
        )
        _write_json(run_manifest_path(config), manifest)
        _append_log(
            log,
            "SUCCESS",
            "MetaVirome votus-lifestyle-prediction completed successfully.",
            f"Canonical lifestyle table: {config.final_table}",
            f"Summary: {config.summary_table}",
        )
    except Exception as error:
        manifest.update(
            {
                "status": "failed",
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "error_type": type(error).__name__,
                "error": str(error),
                "detailed_log": str(log),
            }
        )
        _write_json(run_manifest_path(config), manifest)
        _append_log(
            log,
            "ERROR",
            "MetaVirome votus-lifestyle-prediction failed.",
            f"Exception type: {type(error).__name__}",
            f"Exception message: {error}",
            "Python traceback:",
            traceback.format_exc().rstrip(),
            "Inspect this workflow log and the most recent step .log/.log.json files.",
        )
        raise
    return commands
