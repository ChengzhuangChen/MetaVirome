"""iPHoP backend for vOTU host prediction."""

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import csv
import json
from pathlib import Path
import re
import shutil
import traceback
from typing import Dict, List, Optional, Tuple

from ..config import database_path, environment_path, GTDB_ENVIRONMENT
from ..core.executor import CommandSpec, CondaExecutor, completed_step_outputs_are_valid
from ..core.provenance import file_fingerprint, provenance_record
from ..core.output_safety import validate_cleanup_targets


IPHOP_ENVIRONMENT = "Virome-host_prediction"
RUN_MANIFEST_NAME = "votus_host_prediction_run.json"
FASTA_SUFFIXES = (".fa", ".fna", ".fasta")


@dataclass(frozen=True)
class IphopHostPredictionConfig:
    input_votus: Path
    output_dir: Path
    database_root: Path
    conda_environment_root: Path
    threads: int = 8
    min_score: int = 90
    no_qc: bool = True
    debug: bool = False
    add_tsv_output: bool = False
    max_thread_wish: Optional[int] = None
    single_thread_wish: bool = False
    mag_dir: Optional[Path] = None
    gtdb_dir: Optional[Path] = None
    bacteria_outgroup: str = "p__Patescibacteriota"
    archaea_outgroup: str = "p__Altiarchaeota"

    @property
    def environment(self) -> Path:
        return environment_path(self.conda_environment_root, IPHOP_ENVIRONMENT)

    @property
    def database(self) -> Path:
        return database_path(self.database_root, "iphop")

    @property
    def gtdb_environment(self) -> Path:
        return environment_path(self.conda_environment_root, GTDB_ENVIRONMENT)

    @property
    def gtdb_database(self) -> Path:
        return database_path(self.database_root, "gtdb")

    @property
    def uses_custom_mags(self) -> bool:
        return self.mag_dir is not None

    @property
    def custom_root(self) -> Path:
        return self.output_dir / "01_custom_iphop_database"

    @property
    def prepared_mags(self) -> Path:
        return self.custom_root / "00_MAGs_fasta"

    @property
    def mag_manifest(self) -> Path:
        return self.prepared_mags / "metavirome_mag_manifest.tsv"

    @property
    def generated_gtdb_dir(self) -> Path:
        return self.custom_root / "01_gtdbtk_denovo"

    @property
    def resolved_gtdb_dir(self) -> Optional[Path]:
        return self.gtdb_dir or (self.generated_gtdb_dir if self.uses_custom_mags else None)

    @property
    def gtdb_manifest(self) -> Path:
        return self.generated_gtdb_dir / "metavirome_gtdbtk_denovo.json"

    @property
    def custom_database(self) -> Path:
        return self.custom_root / "02_iphop_custom_db"

    @property
    def custom_database_marker(self) -> Path:
        return self.custom_database / "metavirome_iphop_add_to_db.json"

    @property
    def prediction_database(self) -> Path:
        return self.custom_database if self.uses_custom_mags else self.database

    @property
    def prediction_dir(self) -> Path:
        return self.output_dir / "02_iphop_prediction"

    @property
    def genus_csv(self) -> Path:
        return self.prediction_dir / f"Host_prediction_to_genus_m{self.min_score}.csv"

    @property
    def genome_csv(self) -> Path:
        return self.prediction_dir / f"Host_prediction_to_genome_m{self.min_score}.csv"

    @property
    def detailed_csv(self) -> Path:
        return self.prediction_dir / "Detailed_output_by_tool.csv"

    @property
    def canonical_result(self) -> Path:
        return self.output_dir / "vOTU_host_predictions.tsv"

    @property
    def summary_tsv(self) -> Path:
        return self.output_dir / "votus_host_prediction_summary.tsv"

    @property
    def workflow_log(self) -> Path:
        return self.output_dir / "logs" / "votus_host_prediction.log"


def run_manifest_path(config: IphopHostPredictionConfig) -> Path:
    return config.output_dir / RUN_MANIFEST_NAME


def _mag_fastas(directory: Path) -> Tuple[Path, ...]:
    if not directory.is_dir():
        return ()
    return tuple(
        sorted(
            path.resolve()
            for path in directory.iterdir()
            if path.is_file() and path.suffix.lower() in FASTA_SUFFIXES
        )
    )


def validate_iphop_config(config: IphopHostPredictionConfig) -> None:
    if not config.input_votus.is_file() or config.input_votus.stat().st_size == 0:
        raise FileNotFoundError(f"Input vOTU FASTA is missing or empty: {config.input_votus}")
    if config.input_votus.suffix.lower() not in FASTA_SUFFIXES:
        raise ValueError("Input vOTUs must use .fa, .fna, or .fasta suffix")
    if config.threads < 1:
        raise ValueError("threads must be positive")
    if not 75 <= config.min_score <= 100:
        raise ValueError("iPHoP min_score must be between 75 and 100")
    if config.max_thread_wish is not None and config.max_thread_wish < 1:
        raise ValueError("max_thread_wish must be positive")
    if config.max_thread_wish is not None and config.single_thread_wish:
        raise ValueError("max_thread_wish and single_thread_wish are mutually exclusive")
    if config.gtdb_dir is not None and config.mag_dir is None:
        raise ValueError("gtdb_dir requires mag_dir")
    if config.mag_dir is not None:
        if not config.mag_dir.is_dir():
            raise FileNotFoundError(f"MAG directory does not exist: {config.mag_dir}")
        if not _mag_fastas(config.mag_dir):
            raise ValueError("MAG directory contains no supported FASTA files")
    if config.gtdb_dir is not None and not config.gtdb_dir.is_dir():
        raise FileNotFoundError(f"GTDB-Tk de novo directory does not exist: {config.gtdb_dir}")
    if config.gtdb_dir is not None and not any(
        config.gtdb_dir.rglob("gtdbtk.*.decorated.tree")
    ):
        raise ValueError(
            "The supplied GTDB-Tk directory contains no gtdbtk.*.decorated.tree files"
        )
    if not config.bacteria_outgroup.strip() or not config.archaea_outgroup.strip():
        raise ValueError("GTDB-Tk outgroup taxa cannot be empty")


def required_iphop_resources(config: IphopHostPredictionConfig):
    resources = [
        ("iPHoP Conda environment", config.environment, "directory"),
        ("iPHoP database", config.database, "directory"),
    ]
    if config.uses_custom_mags and config.gtdb_dir is None:
        resources.extend(
            (
                ("GTDB-Tk Conda environment", config.gtdb_environment, "directory"),
                ("GTDB-Tk database", config.gtdb_database, "directory"),
            )
        )
    if config.gtdb_dir is not None:
        resources.append(("Supplied GTDB-Tk de novo directory", config.gtdb_dir, "directory"))
    return tuple(resources)


def preflight_iphop_runtime(config: IphopHostPredictionConfig) -> None:
    validate_iphop_config(config)
    if config.max_thread_wish is not None:
        for record_path in (config.environment / "conda-meta").glob("iphop-*.json"):
            package = json.loads(record_path.read_text(encoding="utf-8"))
            version = tuple(int(value) for value in re.findall(r"\d+", str(package.get("version", "")))[:3])
            if package.get("name") == "iphop" and version and version < (1, 4, 2):
                raise ValueError(
                    "--iphop-max-thread-wish requires iPHoP >= 1.4.2; "
                    f"the selected environment contains {package['version']}. "
                    "Use --iphop-single-thread-wish with iPHoP 1.4.1."
                )
    missing = []
    for label, path, kind in required_iphop_resources(config):
        valid = path.is_file() if kind == "file" else path.is_dir()
        if not valid:
            missing.append(f"{label}: {path}")
    if missing:
        raise FileNotFoundError("Missing iPHoP resources: " + "; ".join(missing))


def build_iphop_commands(config: IphopHostPredictionConfig) -> List[CommandSpec]:
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    logs = config.output_dir / "logs"
    commands: List[CommandSpec] = []
    if config.uses_custom_mags:
        commands.append(
            CommandSpec(
                name="Prepare custom MAG FASTA files for iPHoP",
                environment=config.environment,
                argv=(
                    "python", str(scripts / "prepare_iphop_mags.py"),
                    "--input-dir", str(config.mag_dir),
                    "--output-dir", str(config.prepared_mags),
                ),
                work_dir=config.output_dir,
                log_file=logs / "01_prepare_iphop_mags.log",
                expected_outputs=(config.mag_manifest,),
            )
        )
        if config.gtdb_dir is None:
            commands.append(
                CommandSpec(
                    name="Build GTDB-Tk de novo trees for iPHoP",
                    environment=config.gtdb_environment,
                    argv=(
                        "python", str(scripts / "run_gtdbtk_denovo.py"),
                        "--genome-dir", str(config.prepared_mags),
                        "--out-dir", str(config.generated_gtdb_dir),
                        "--db-dir", str(config.gtdb_database),
                        "--cpus", str(config.threads),
                        "--bacteria-outgroup", config.bacteria_outgroup,
                        "--archaea-outgroup", config.archaea_outgroup,
                    ),
                    work_dir=config.output_dir,
                    log_file=logs / "02_gtdbtk_denovo.log",
                    expected_outputs=(config.gtdb_manifest,),
                    hash_expected_output_contents=False,
                )
            )
        commands.append(
            CommandSpec(
                name="Add custom MAGs to the iPHoP database",
                environment=config.environment,
                argv=(
                    "python", str(scripts / "run_iphop.py"), "add-to-db",
                    "--fna-dir", str(config.prepared_mags),
                    "--gtdb-dir", str(config.resolved_gtdb_dir),
                    "--db-dir", str(config.database),
                    "--out-dir", str(config.custom_database),
                    "--threads", str(config.threads),
                ),
                work_dir=config.output_dir,
                log_file=logs / "03_iphop_add_to_db.log",
                expected_outputs=(config.custom_database_marker,),
                hash_expected_output_contents=False,
            )
        )
    prediction_argv = [
        "python", str(scripts / "run_iphop.py"), "predict",
        "--input", str(config.input_votus),
        "--db-dir", str(config.prediction_database),
        "--out-dir", str(config.prediction_dir),
        "--threads", str(config.threads),
        "--min-score", str(config.min_score),
    ]
    for enabled, flag in (
        (config.no_qc, "--no-qc"),
        (config.debug, "--debug"),
        (config.add_tsv_output, "--add-tsv-output"),
        (config.single_thread_wish, "--single-thread-wish"),
    ):
        if enabled:
            prediction_argv.append(flag)
    if config.max_thread_wish is not None:
        prediction_argv.extend(("--max-thread-wish", str(config.max_thread_wish)))
    commands.append(
        CommandSpec(
            name="Predict vOTU hosts with iPHoP",
            environment=config.environment,
            argv=tuple(prediction_argv),
            work_dir=config.output_dir,
            log_file=logs / "04_iphop_predict.log",
            expected_outputs=(config.genus_csv, config.genome_csv, config.detailed_csv),
            hash_expected_output_contents=False,
            extra_environment={"PYTHONNOUSERSITE": "1"},
        )
    )
    return commands


def _append_log(config, level: str, message: str) -> None:
    config.workflow_log.parent.mkdir(parents=True, exist_ok=True)
    with config.workflow_log.open("a", encoding="utf-8") as handle:
        handle.write(f"[{datetime.now(timezone.utc).isoformat()}] [{level}] {message}\n")


def _configuration_record(config: IphopHostPredictionConfig) -> Dict[str, object]:
    record = {
        key: str(value) if isinstance(value, Path) else value
        for key, value in asdict(config).items()
    }
    record["input_signature"] = file_fingerprint(config.input_votus)
    record["host_workflow_revision"] = 2
    record["mag_signatures"] = [
        file_fingerprint(path, hash_content=False) for path in _mag_fastas(config.mag_dir)
    ] if config.mag_dir is not None else []
    databases = {"iPHoP": config.database}
    environments = {"iPHoP": config.environment}
    if config.uses_custom_mags and config.gtdb_dir is None:
        databases["GTDB-Tk"] = config.gtdb_database
        environments["GTDB-Tk"] = config.gtdb_environment
    elif config.gtdb_dir is not None:
        databases["Supplied GTDB-Tk de novo output"] = config.gtdb_dir
    record["resources"] = provenance_record(databases=databases, environments=environments)
    return record


def _write_json(path: Path, content: Dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _managed_paths(config: IphopHostPredictionConfig):
    return (
        config.custom_root,
        config.prediction_dir,
        config.output_dir / "logs",
        config.canonical_result,
        config.summary_tsv,
    )


def _remove_managed(path: Path, root: Path) -> None:
    if path.resolve().parent != root.resolve():
        raise ValueError(f"Refusing to remove a path outside the output directory: {path}")
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def prepare_iphop_output(config, *, resume: bool, force: bool, dry_run: bool):
    if resume and force:
        raise ValueError("resume and force cannot be used together")
    output_root = config.output_dir.resolve()
    if force and output_root in (Path(output_root.anchor).resolve(), Path.home().resolve()):
        raise ValueError(f"Refusing to force-clean unsafe output directory: {output_root}")
    manifest_path = run_manifest_path(config)
    previous = manifest_path.exists() or any(path.exists() for path in _managed_paths(config))
    configuration = _configuration_record(config)
    if resume and not previous:
        raise RuntimeError("Cannot resume because no previous iPHoP run was found")
    if resume and previous:
        if not manifest_path.is_file():
            raise RuntimeError("Cannot resume without the iPHoP run manifest")
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        if old.get("configuration") != configuration:
            raise RuntimeError("Cannot resume because inputs, parameters, or resources changed")
    elif previous and not force:
        raise FileExistsError(
            "The output directory contains vOTU host-prediction results; use --resume or --force"
        )
    if dry_run:
        return {"status": "dry-run", "configuration": configuration}
    if force:
        validate_cleanup_targets(config.output_dir, (*_managed_paths(config), manifest_path), (
            config.input_votus, config.mag_dir, config.gtdb_dir,
            config.database_root, config.conda_environment_root,
        ))
    config.output_dir.mkdir(parents=True, exist_ok=True)
    if force:
        for path in _managed_paths(config):
            if path.exists() or path.is_symlink():
                _remove_managed(path, config.output_dir)
        if manifest_path.exists():
            manifest_path.unlink()
    manifest = {
        "status": "running",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "configuration": configuration,
        "executed_steps": [],
        "skipped_steps": [],
    }
    _write_json(manifest_path, manifest)
    return manifest


def _clean_step(command: CommandSpec, config: IphopHostPredictionConfig) -> None:
    mapping = {
        "Prepare custom MAG FASTA files for iPHoP": config.prepared_mags,
        "Build GTDB-Tk de novo trees for iPHoP": config.generated_gtdb_dir,
        "Add custom MAGs to the iPHoP database": config.custom_database,
        "Predict vOTU hosts with iPHoP": config.prediction_dir,
    }
    target = mapping[command.name]
    if target.exists() or target.is_symlink():
        parent = config.output_dir if target.parent == config.output_dir else target.parent
        if target.resolve().parent != parent.resolve():
            raise ValueError(f"Unsafe step output path: {target}")
        if target.is_symlink() or target.is_file():
            target.unlink()
        else:
            shutil.rmtree(target)


def _csv_rows(path: Path) -> int:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return max(sum(1 for row in csv.reader(handle) if row) - 1, 0)


def _publish_iphop_results(config: IphopHostPredictionConfig) -> Dict[str, int]:
    temporary = config.canonical_result.with_suffix(".tsv.tmp")
    with config.genus_csv.open("r", encoding="utf-8-sig", newline="") as source:
        with temporary.open("w", encoding="utf-8", newline="") as target:
            writer = csv.writer(target, delimiter="\t", lineterminator="\n")
            writer.writerows(csv.reader(source))
    temporary.replace(config.canonical_result)
    counts = {
        "genus_predictions": _csv_rows(config.genus_csv),
        "genome_predictions": _csv_rows(config.genome_csv),
        "detailed_rows": _csv_rows(config.detailed_csv),
    }
    summary_tmp = config.summary_tsv.with_suffix(".tsv.tmp")
    with summary_tmp.open("w", encoding="utf-8") as handle:
        handle.write("metric\tvalue\n")
        for name, value in counts.items():
            handle.write(f"{name}\t{value}\n")
        handle.write(f"canonical_result\t{config.canonical_result}\n")
    summary_tmp.replace(config.summary_tsv)
    return counts


def run_iphop_host_prediction(
    config: IphopHostPredictionConfig,
    *,
    dry_run: bool = False,
    resume: bool = False,
    force: bool = False,
    executor=None,
) -> List[CommandSpec]:
    try:
        preflight_iphop_runtime(config)
    except Exception as error:
        if not dry_run:
            _append_log(
                config,
                "PREFLIGHT-ERROR",
                f"{type(error).__name__}: {error}\n{traceback.format_exc()}",
            )
        raise
    commands = build_iphop_commands(config)
    manifest = prepare_iphop_output(config, resume=resume, force=force, dry_run=dry_run)
    if dry_run:
        return commands
    config.workflow_log.parent.mkdir(parents=True, exist_ok=True)
    if not resume:
        config.workflow_log.write_text("", encoding="utf-8")
    command_executor = executor or CondaExecutor()
    upstream_reran = False
    try:
        for command in commands:
            command_executor.validate(command)
        _append_log(config, "PREFLIGHT", "All selected iPHoP resources passed validation.")
        for command in commands:
            _append_log(config, "PLAN", command.display_command())
            if resume and not upstream_reran and completed_step_outputs_are_valid(command):
                manifest["skipped_steps"].append(command.name)
                _append_log(config, "SKIP", command.name)
                continue
            if resume or upstream_reran:
                _clean_step(command, config)
            _append_log(config, "RUN", command.name)
            command_executor.run(command)
            manifest["executed_steps"].append(command.name)
            upstream_reran = True
            _append_log(config, "DONE", command.name)
        counts = _publish_iphop_results(config)
        manifest.update(
            {
                "status": "completed",
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "counts": counts,
                "canonical_result": str(config.canonical_result),
            }
        )
        _write_json(run_manifest_path(config), manifest)
        _append_log(config, "SUCCESS", f"Canonical result: {config.canonical_result}")
        return commands
    except Exception as error:
        manifest.update(
            {
                "status": "failed",
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "error_type": type(error).__name__,
                "error": str(error),
                "traceback": traceback.format_exc(),
            }
        )
        _write_json(run_manifest_path(config), manifest)
        _append_log(config, "ERROR", f"{type(error).__name__}: {error}\n{traceback.format_exc()}")
        raise
