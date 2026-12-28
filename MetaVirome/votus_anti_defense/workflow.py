"""Run AntiDefenseFinder on final vOTUs and publish mapped summaries."""

from __future__ import annotations

from dataclasses import dataclass, fields
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import traceback
from typing import Dict, List, Optional

from ..config import database_path, environment_path
from ..core.executor import CommandSpec, CondaExecutor, completed_step_outputs_are_valid
from ..core.provenance import file_fingerprint, provenance_record


RUN_MANIFEST_NAME = "votus_anti_defense_run.json"
FASTA_SUFFIXES = (".fa", ".fna", ".fasta")
DATABASE_TYPES = ("ordered_replicon", "gembase", "unordered")
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
MAIN_RUN_VOTUS_ANTI_DEFENSE_PROFILE = {
    "coverage": 0.4,
    "db_type": "gembase",
    "preserve_raw": True,
    "skip_model_version_check": True,
    "no_cut_ga": False,
    "log_level": "INFO",
}
MANAGED_OUTPUT_NAMES = (
    "00_preflight",
    "00_input",
    "01_antidefensefinder",
    "02_summary",
    "logs",
)


@dataclass(frozen=True)
class AntiDefenseConfig:
    """Configuration for one standalone vOTU anti-defense prediction run."""

    input_votus: Path
    output_dir: Path
    database_root: Path
    conda_environment_root: Path
    threads: int = 8
    coverage: float = 0.4
    db_type: str = "gembase"
    preserve_raw: bool = True
    skip_model_version_check: bool = True
    no_cut_ga: bool = False
    log_level: str = "INFO"
    index_dir: Optional[Path] = None

    @property
    def environment(self) -> Path:
        return environment_path(self.conda_environment_root, "Virome-AntiDefenseFinder")

    @property
    def model_database(self) -> Path:
        return database_path(self.database_root, "votus-anti-defense")

    @property
    def input_dir(self) -> Path:
        return self.output_dir / "00_input"

    @property
    def preflight_dir(self) -> Path:
        return self.output_dir / "00_preflight"

    @property
    def runtime_report(self) -> Path:
        return self.preflight_dir / "runtime.json"

    @property
    def clean_fasta(self) -> Path:
        return self.input_dir / "vOTUs.fasta"

    @property
    def id_map(self) -> Path:
        return self.input_dir / "vOTU_id_map.tsv"

    @property
    def result_dir(self) -> Path:
        return self.output_dir / "01_antidefensefinder"

    @property
    def summary_dir(self) -> Path:
        return self.output_dir / "02_summary"

    @property
    def resolved_index_dir(self) -> Path:
        return self.index_dir or (self.result_dir / "index")

    @property
    def output_prefix(self) -> str:
        return self.clean_fasta.stem

    @property
    def predicted_proteins(self) -> Path:
        return self.result_dir / f"{self.output_prefix}.prt"

    @property
    def raw_systems(self) -> Path:
        return self.result_dir / f"{self.output_prefix}_defense_finder_systems.tsv"

    @property
    def raw_genes(self) -> Path:
        return self.result_dir / f"{self.output_prefix}_defense_finder_genes.tsv"

    @property
    def raw_hmmer(self) -> Path:
        return self.result_dir / f"{self.output_prefix}_defense_finder_hmmer.tsv"

    @property
    def canonical_summary(self) -> Path:
        return self.summary_dir / "vOTU_antidefense_summary.tsv"

    @property
    def run_summary(self) -> Path:
        return self.summary_dir / "run_summary.tsv"


def run_manifest_path(config: AntiDefenseConfig) -> Path:
    return config.output_dir / RUN_MANIFEST_NAME


def workflow_log_path(config: AntiDefenseConfig) -> Path:
    return config.output_dir / "logs" / "votus_anti_defense.log"


def _append_log(path: Path, level: str, message: str, *details: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).isoformat()
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"[{timestamp}] [{level}] {message}\n")
        for detail in details:
            for line in str(detail).splitlines() or [""]:
                handle.write(f"    {line}\n")


def _write_json(path: Path, content: Dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def _configuration_record(config: AntiDefenseConfig) -> Dict[str, object]:
    record: Dict[str, object] = {}
    for item in fields(config):
        value = getattr(config, item.name)
        record[item.name] = str(value) if isinstance(value, Path) else value
    record["input_votus_signature"] = file_fingerprint(config.input_votus)
    record["resource_fingerprints"] = provenance_record(
        databases={"AntiDefenseFinder models": config.model_database},
        environments={"antidefense": config.environment},
    )
    return record


def _validate_config(config: AntiDefenseConfig) -> None:
    if not config.input_votus.is_file() or config.input_votus.stat().st_size == 0:
        raise FileNotFoundError(f"Input vOTU FASTA is missing or empty: {config.input_votus}")
    if config.input_votus.suffix.lower() not in FASTA_SUFFIXES:
        raise ValueError("Input vOTUs must use a .fa, .fna, or .fasta suffix")
    if config.threads < 1:
        raise ValueError("threads must be positive")
    if not 0 < config.coverage <= 1:
        raise ValueError("coverage must be greater than 0 and at most 1")
    if config.db_type not in DATABASE_TYPES:
        raise ValueError(f"db_type must be one of: {', '.join(DATABASE_TYPES)}")
    if config.log_level not in LOG_LEVELS:
        raise ValueError(f"log_level must be one of: {', '.join(LOG_LEVELS)}")
    if config.index_dir is not None and config.index_dir.exists() and not config.index_dir.is_dir():
        raise ValueError(f"index_dir exists but is not a directory: {config.index_dir}")


def required_resource_paths(config: AntiDefenseConfig):
    return (
        ("AntiDefenseFinder Conda environment", config.environment),
        ("AntiDefenseFinder model database", config.model_database),
        (
            "DefenseFinder models",
            config.model_database / "defense-finder-models",
        ),
        ("CasFinder models", config.model_database / "CasFinder"),
    )


def validate_adf_models(config: AntiDefenseConfig) -> None:
    """Require the AntiDefenseFinder XML definitions used by the workflow."""
    models = config.model_database / "defense-finder-models"
    if not any(
        path.is_file() and "ADF" in path.parts
        for path in models.rglob("*.xml")
    ):
        raise FileNotFoundError(
            "AntiDefenseFinder XML definitions were not found below "
            f"{models}; reinstall the antidefense database."
        )


def build_antidefense_commands(config: AntiDefenseConfig) -> List[CommandSpec]:
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    logs = config.output_dir / "logs"
    runtime_argv = (
        "python",
        str(scripts / "check_antidefense_runtime.py"),
        "--output",
        str(config.runtime_report),
    )
    prepare_argv = (
        "python",
        str(scripts / "prepare_antidefense_input.py"),
        "--input",
        str(config.input_votus),
        "--output-fasta",
        str(config.clean_fasta),
        "--id-map",
        str(config.id_map),
    )
    defense_argv = [
        "defense-finder",
        "run",
        str(config.clean_fasta),
        "--antidefensefinder-only",
        "--models-dir",
        str(config.model_database),
        "--db-type",
        config.db_type,
        "--workers",
        str(config.threads),
        "--coverage",
        str(config.coverage),
        "--log-level",
        config.log_level,
        "--index-dir",
        str(config.resolved_index_dir),
        "--out-dir",
        str(config.result_dir),
    ]
    if config.preserve_raw:
        defense_argv.append("--preserve-raw")
    if config.skip_model_version_check:
        defense_argv.append("--skip-model-version-check")
    if config.no_cut_ga:
        defense_argv.append("--no-cut-ga")

    summarize_argv = (
        "python",
        str(scripts / "summarize_antidefense.py"),
        "--id-map",
        str(config.id_map),
        "--result-dir",
        str(config.result_dir),
        "--output-dir",
        str(config.summary_dir),
        "--prefix",
        config.output_prefix,
    )
    return [
        CommandSpec(
            name="Validate AntiDefenseFinder runtime compatibility",
            environment=config.environment,
            argv=runtime_argv,
            work_dir=config.output_dir,
            log_file=logs / "antidefense_runtime.log",
            expected_outputs=(config.runtime_report,),
        ),
        CommandSpec(
            name="Prepare vOTU nucleotide input for AntiDefenseFinder",
            environment=config.environment,
            argv=prepare_argv,
            work_dir=config.output_dir,
            log_file=logs / "prepare_antidefense_input.log",
            expected_outputs=(config.clean_fasta, config.id_map),
        ),
        CommandSpec(
            name="Predict vOTU anti-defense systems with AntiDefenseFinder",
            environment=config.environment,
            argv=tuple(defense_argv),
            work_dir=config.output_dir,
            log_file=logs / "antidefensefinder.log",
            expected_outputs=(
                config.predicted_proteins,
                config.raw_systems,
                config.raw_genes,
                config.raw_hmmer,
            ),
            hash_expected_output_contents=False,
        ),
        CommandSpec(
            name="Map and summarize vOTU anti-defense predictions",
            environment=config.environment,
            argv=summarize_argv,
            work_dir=config.output_dir,
            log_file=logs / "summarize_antidefense.log",
            expected_outputs=(
                config.summary_dir / "protein_to_vOTU.tsv",
                config.summary_dir / "antidefense_systems.with_vOTU.tsv",
                config.summary_dir / "antidefense_genes.with_vOTU.tsv",
                config.summary_dir / "antidefense_hmmer.with_vOTU.tsv",
                config.canonical_summary,
                config.summary_dir / "antidefense_type_summary.tsv",
                config.run_summary,
            ),
        ),
    ]


def _remove_managed_path(path: Path, root: Path) -> None:
    if path.parent.resolve() != root.resolve():
        raise ValueError(f"Refusing to remove path outside anti-defense output: {path}")
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def prepare_output_directory(
    config: AntiDefenseConfig, *, force: bool, resume: bool, dry_run: bool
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
                "Cannot resume because the input, parameters, environment, or model "
                "database changed; use --force or a new output directory."
            )
    elif previous and not force:
        raise FileExistsError(
            "The output directory already contains votus-anti-defense results; "
            "use --resume for an identical run or --force to restart."
        )
    if dry_run:
        return {"status": "dry-run", "mode": "dry-run", "configuration": configuration}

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
                raise ValueError(f"Input vOTU FASTA is inside a managed output path: {input_path}")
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


def _clean_step(command: CommandSpec, config: AntiDefenseConfig) -> None:
    mapping = {
        "Validate AntiDefenseFinder runtime compatibility": config.preflight_dir,
        "Prepare vOTU nucleotide input for AntiDefenseFinder": config.input_dir,
        "Predict vOTU anti-defense systems with AntiDefenseFinder": config.result_dir,
        "Map and summarize vOTU anti-defense predictions": config.summary_dir,
    }
    _remove_managed_path(mapping[command.name], config.output_dir)


def run_votus_anti_defense(
    config: AntiDefenseConfig,
    dry_run: bool = False,
    executor: Optional[CondaExecutor] = None,
    force: bool = False,
    resume: bool = False,
) -> List[CommandSpec]:
    """Execute AntiDefenseFinder and publish original-ID-aware vOTU summaries."""
    _validate_config(config)
    commands = build_antidefense_commands(config)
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
        "MetaVirome votus-anti-defense workflow started.",
        f"Mode: {manifest['mode']}",
        f"Input vOTUs: {config.input_votus}",
        f"Output directory: {config.output_dir}",
        f"Environment: {config.environment}",
        f"Model database: {config.model_database}",
        f"Threads: {config.threads}",
        f"Coverage: {config.coverage}",
        f"Database type: {config.db_type}",
        f"Preserve raw output: {config.preserve_raw}",
        f"Skip model version check: {config.skip_model_version_check}",
        f"No-cut-GA mode: {config.no_cut_ga}",
        f"Canonical summary: {config.canonical_summary}",
    )
    for index, command in enumerate(commands, 1):
        _append_log(
            log,
            "PLAN",
            f"Step {index}/{len(commands)}: {command.name}",
            f"Step log: {command.log_file}",
            f"Command: {command.display_command()}",
            *(f"Expected output: {path}" for path in command.expected_outputs),
        )

    command_executor = executor or CondaExecutor()
    upstream_reran = False
    try:
        missing = []
        for label, path in required_resource_paths(config):
            exists = path.is_dir()
            _append_log(log, "PREFLIGHT", f"{label}: {'OK' if exists else 'MISSING'}", str(path))
            if not exists:
                missing.append(path)
        if missing:
            raise FileNotFoundError(
                "Required votus-anti-defense resources are missing: "
                + ", ".join(str(path) for path in missing)
            )
        validate_adf_models(config)
        _append_log(log, "PREFLIGHT", "AntiDefenseFinder ADF XML models: OK")
        if config.index_dir is not None:
            config.index_dir.mkdir(parents=True, exist_ok=True)
        for command in commands:
            command.work_dir.mkdir(parents=True, exist_ok=True)
            command_executor.validate(command)
        _append_log(log, "PREFLIGHT", "All selected environments and resources passed validation.")

        for command in commands:
            complete = bool(command.expected_outputs) and all(
                path.exists() for path in command.expected_outputs
            )
            if resume and not upstream_reran and complete and completed_step_outputs_are_valid(command):
                manifest["skipped_steps"].append(command.name)
                _append_log(log, "SKIP", f"Skipping fingerprint-verified step: {command.name}")
                continue
            if resume or upstream_reran:
                _clean_step(command, config)
                _append_log(log, "CLEAN", f"Removed stale outputs before rerun: {command.name}")
            command.work_dir.mkdir(parents=True, exist_ok=True)
            _append_log(log, "RUN", f"Starting step: {command.name}")
            if command.name == "Predict vOTU anti-defense systems with AntiDefenseFinder":
                config.result_dir.mkdir(parents=True, exist_ok=True)
                config.resolved_index_dir.mkdir(parents=True, exist_ok=True)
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
            "MetaVirome votus-anti-defense completed successfully.",
            f"Canonical vOTU summary: {config.canonical_summary}",
            f"Run summary: {config.run_summary}",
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
            "MetaVirome votus-anti-defense failed.",
            f"Exception type: {type(error).__name__}",
            f"Exception message: {error}",
            "Python traceback:",
            traceback.format_exc().rstrip(),
            "Inspect this workflow log and the most recent step .log/.log.json files.",
        )
        raise
    return commands
