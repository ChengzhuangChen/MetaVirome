"""Orchestrate VirSorter2 preparation and DRAM-v AMG identification."""

from dataclasses import dataclass, fields
from datetime import datetime, timezone
import csv
import json
from pathlib import Path
import shutil
import traceback
from typing import Dict, List, Optional, Tuple

from ..config import database_path, environment_path
from ..core.executor import (
    CommandSpec,
    CondaExecutor,
    completed_step_outputs_are_valid,
)
from ..core.provenance import file_fingerprint, provenance_record
from ..core.output_safety import validate_cleanup_targets


RUN_MANIFEST_NAME = "votus_amg_run.json"
FASTA_SUFFIXES = (".fa", ".fna", ".fasta")
PRODIGAL_MODES = ("train", "meta", "single")

MAIN_RUN_VOTUS_AMG_PROFILE = {
    "virsorter_min_length": 1000,
    "virsorter_min_score": 0.5,
    "virsorter_include_groups": None,
    "virsorter_keep_original_seq": True,
    "virsorter_remove_tmpdir": True,
    "virsorter_viral_gene_enrich_off": False,
    "min_contig_size": 2500,
    "split_contigs": False,
    "prodigal_mode": "meta",
    "translation_table": 11,
    "bit_score_threshold": 60,
    "rbh_bit_score_threshold": 350,
    "kofam_use_dbcan2_thresholds": False,
    "use_uniref": False,
    "low_mem_mode": False,
    "skip_trnascan": False,
    "keep_tmp_dir": False,
    "verbose": False,
    "groupby_column": "scaffold",
    "max_auxiliary_score": 3,
    "remove_transposons": False,
    "remove_fs": False,
}


@dataclass(frozen=True)
class VOTUAMGConfig:
    """Configuration for one vOTU AMG identification run."""

    input_votus: Path
    output_dir: Path
    database_root: Path
    conda_environment_root: Path
    threads: int = 8
    prepared_fasta: Optional[Path] = None
    affi_table: Optional[Path] = None
    dram_config: Optional[Path] = None
    virsorter_min_length: int = 1000
    virsorter_min_score: float = 0.5
    virsorter_include_groups: Optional[str] = None
    virsorter_keep_original_seq: bool = True
    virsorter_remove_tmpdir: bool = True
    virsorter_viral_gene_enrich_off: bool = False
    min_contig_size: int = 2500
    split_contigs: bool = False
    prodigal_mode: str = "meta"
    translation_table: int = 11
    bit_score_threshold: int = 60
    rbh_bit_score_threshold: int = 350
    kofam_use_dbcan2_thresholds: bool = False
    use_uniref: bool = False
    low_mem_mode: bool = False
    skip_trnascan: bool = False
    keep_tmp_dir: bool = False
    verbose: bool = False
    groupby_column: str = "scaffold"
    max_auxiliary_score: int = 3
    remove_transposons: bool = False
    remove_fs: bool = False
    custom_distillate: Optional[Path] = None

    @property
    def environment(self) -> Path:
        return environment_path(self.conda_environment_root, "Virome-DRAM-v")

    @property
    def virsorter_environment(self) -> Path:
        return environment_path(self.conda_environment_root, "Virome-VirSorter2")

    @property
    def dram_database(self) -> Path:
        return database_path(self.database_root, "votus-AMG")

    @property
    def virsorter_database(self) -> Path:
        return database_path(self.database_root, "VirSorter2")

    @property
    def uses_prepared_inputs(self) -> bool:
        return self.prepared_fasta is not None and self.affi_table is not None

    @property
    def virsorter_dir(self) -> Path:
        return self.output_dir / "01_virsorter2_prep_for_dramv"

    @property
    def generated_prepared_fasta(self) -> Path:
        return (
            self.virsorter_dir
            / "pass"
            / "for-dramv"
            / "final-viral-combined-for-dramv.fa"
        )

    @property
    def generated_affi_table(self) -> Path:
        return (
            self.virsorter_dir
            / "pass"
            / "for-dramv"
            / "viral-affi-contigs-for-dramv.tab"
        )

    @property
    def dramv_fasta(self) -> Path:
        return self.prepared_fasta or self.generated_prepared_fasta

    @property
    def dramv_affi_table(self) -> Path:
        return self.affi_table or self.generated_affi_table

    @property
    def annotate_dir(self) -> Path:
        return self.output_dir / "02_dramv_annotate"

    @property
    def annotations(self) -> Path:
        return self.annotate_dir / "annotations.tsv"

    @property
    def distill_dir(self) -> Path:
        return self.output_dir / "03_dramv_distill"

    @property
    def amg_summary(self) -> Path:
        return self.distill_dir / "amg_summary.tsv"

    @property
    def canonical_amg_summary(self) -> Path:
        return self.output_dir / "vOTUs_AMGs.tsv"

    @property
    def run_summary(self) -> Path:
        return self.output_dir / "votus_AMG_summary.tsv"

    @property
    def resolved_dram_config(self) -> Path:
        if self.dram_config is not None:
            return self.dram_config
        direct = (
            self.dram_database / "DRAM_CONFIG.json",
            self.dram_database / "CONFIG",
        )
        for candidate in direct:
            if candidate.is_file():
                return candidate
        if self.dram_database.is_dir():
            matches = sorted(
                {
                    *self.dram_database.rglob("DRAM_CONFIG.json"),
                    *self.dram_database.rglob("CONFIG"),
                    *self.dram_database.rglob("config*.json"),
                },
                key=lambda path: path.as_posix(),
            )
            if len(matches) == 1:
                return matches[0]
            if len(matches) > 1:
                raise RuntimeError(
                    "Multiple DRAM configuration files were found under "
                    f"{self.dram_database}; select one with --dram-config: "
                    + ", ".join(str(path) for path in matches)
                )
        return direct[0]


def run_manifest_path(config: VOTUAMGConfig) -> Path:
    return config.output_dir / RUN_MANIFEST_NAME


def workflow_log_path(config: VOTUAMGConfig) -> Path:
    return config.output_dir / "logs" / "votus_AMG.log"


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
        json.dumps(content, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _configuration_record(config: VOTUAMGConfig) -> Dict[str, object]:
    record: Dict[str, object] = {}
    for item in fields(config):
        value = getattr(config, item.name)
        record[item.name] = str(value) if isinstance(value, Path) else value
    record["input_votus_signature"] = file_fingerprint(config.input_votus)
    record["prepared_fasta_signature"] = (
        file_fingerprint(config.prepared_fasta)
        if config.prepared_fasta is not None
        else None
    )
    record["affi_table_signature"] = (
        file_fingerprint(config.affi_table)
        if config.affi_table is not None
        else None
    )
    record["dram_config_signature"] = file_fingerprint(config.resolved_dram_config)
    environments = {"dramv": config.environment}
    databases = {"dramv": config.dram_database}
    if not config.uses_prepared_inputs:
        environments["VirSorter2"] = config.virsorter_environment
        databases["VirSorter2"] = config.virsorter_database
    record["resource_fingerprints"] = provenance_record(
        databases=databases,
        environments=environments,
        model_files=(
            {"custom_distillate": config.custom_distillate}
            if config.custom_distillate is not None
            else None
        ),
    )
    return record


def _validate_config(config: VOTUAMGConfig) -> None:
    if not config.input_votus.is_file() or config.input_votus.stat().st_size == 0:
        raise FileNotFoundError(f"Input vOTU FASTA is missing or empty: {config.input_votus}")
    if config.input_votus.suffix.lower() not in FASTA_SUFFIXES:
        raise ValueError("Input vOTUs must use a .fa, .fna, or .fasta suffix")
    if (config.prepared_fasta is None) != (config.affi_table is None):
        raise ValueError("prepared_fasta and affi_table must be supplied together")
    for label, path in (
        ("prepared DRAM-v FASTA", config.prepared_fasta),
        ("VirSorter2 affi-contigs table", config.affi_table),
        ("custom distillate", config.custom_distillate),
    ):
        if path is not None and (not path.is_file() or path.stat().st_size == 0):
            raise FileNotFoundError(f"{label} is missing or empty: {path}")
    if config.threads < 1:
        raise ValueError("threads must be positive")
    if config.virsorter_min_length < 1000:
        raise ValueError("virsorter_min_length must be at least 1000 bp")
    if not 0 <= config.virsorter_min_score <= 1:
        raise ValueError("virsorter_min_score must be between 0 and 1")
    if config.min_contig_size < 1:
        raise ValueError("min_contig_size must be positive")
    if config.prodigal_mode not in PRODIGAL_MODES:
        raise ValueError("prodigal_mode must be train, meta, or single")
    if not 1 <= config.translation_table <= 25:
        raise ValueError("translation_table must be between 1 and 25")
    if config.bit_score_threshold < 0 or config.rbh_bit_score_threshold < 0:
        raise ValueError("DRAM-v bit-score thresholds cannot be negative")
    if config.max_auxiliary_score < 1:
        raise ValueError("max_auxiliary_score must be positive")
    if not config.groupby_column.strip():
        raise ValueError("groupby_column cannot be empty")
    if config.use_uniref and config.low_mem_mode:
        raise ValueError("use_uniref and low_mem_mode are mutually exclusive")


def required_resource_paths(config: VOTUAMGConfig):
    resources = [
        ("DRAM-v Conda environment", config.environment, "directory"),
        ("DRAM-v database directory", config.dram_database, "directory"),
        ("DRAM-v configuration file", config.resolved_dram_config, "file"),
    ]
    if not config.uses_prepared_inputs:
        resources.extend(
            (
                ("VirSorter2 Conda environment", config.virsorter_environment, "directory"),
                ("VirSorter2 database", config.virsorter_database, "directory"),
            )
        )
    return tuple(resources)


def build_votus_amg_commands(config: VOTUAMGConfig) -> List[CommandSpec]:
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    logs = config.output_dir / "logs"
    commands: List[CommandSpec] = []
    if not config.uses_prepared_inputs:
        virsorter_argv = [
            "python",
            str(scripts / "run_virsorter2.py"),
            "--input",
            str(config.input_votus),
            "--out-dir",
            str(config.virsorter_dir),
            "--db-dir",
            str(config.virsorter_database),
            "--threads",
            str(config.threads),
            "--min-length",
            str(config.virsorter_min_length),
            "--min-score",
            str(config.virsorter_min_score),
            "--prep-for-dramv",
            "--keep-original-seq" if config.virsorter_keep_original_seq else "--trim-original-seq",
            "--remove-tmpdir" if config.virsorter_remove_tmpdir else "--keep-tmpdir",
        ]
        if config.virsorter_include_groups:
            virsorter_argv.extend(("--include-groups", config.virsorter_include_groups))
        if config.virsorter_viral_gene_enrich_off:
            virsorter_argv.append("--viral-gene-enrich-off")
        commands.append(
            CommandSpec(
                name="Prepare final vOTUs for DRAM-v with VirSorter2",
                environment=config.virsorter_environment,
                argv=tuple(virsorter_argv),
                work_dir=config.output_dir,
                log_file=logs / "01_virsorter2_prep_for_dramv.log",
                expected_outputs=(config.generated_prepared_fasta, config.generated_affi_table),
                hash_expected_output_contents=False,
            )
        )

    annotate_argv = [
        "python",
        str(scripts / "run_dramv.py"),
        "annotate",
        "--input-fasta",
        str(config.dramv_fasta),
        "--affi-table",
        str(config.dramv_affi_table),
        "--output-dir",
        str(config.annotate_dir),
        "--config",
        str(config.resolved_dram_config),
        "--threads",
        str(config.threads),
        "--min-contig-size",
        str(config.min_contig_size),
        "--prodigal-mode",
        config.prodigal_mode,
        "--translation-table",
        str(config.translation_table),
        "--bit-score-threshold",
        str(config.bit_score_threshold),
        "--rbh-bit-score-threshold",
        str(config.rbh_bit_score_threshold),
    ]
    for enabled, flag in (
        (config.kofam_use_dbcan2_thresholds, "--kofam-use-dbcan2-thresholds"),
        (config.split_contigs, "--split-contigs"),
        (config.use_uniref, "--use-uniref"),
        (config.low_mem_mode, "--low-mem-mode"),
        (config.skip_trnascan, "--skip-trnascan"),
        (config.keep_tmp_dir, "--keep-tmp-dir"),
        (config.verbose, "--verbose"),
    ):
        if enabled:
            annotate_argv.append(flag)
    commands.append(
        CommandSpec(
            name="Annotate vOTUs with DRAM-v",
            environment=config.environment,
            argv=tuple(annotate_argv),
            work_dir=config.output_dir,
            log_file=logs / "02_dramv_annotate.log",
            expected_outputs=(config.annotations,),
            hash_expected_output_contents=False,
        )
    )

    distill_argv = [
        "python",
        str(scripts / "run_dramv.py"),
        "distill",
        "--annotations",
        str(config.annotations),
        "--output-dir",
        str(config.distill_dir),
        "--config",
        str(config.resolved_dram_config),
        "--groupby-column",
        config.groupby_column,
        "--max-auxiliary-score",
        str(config.max_auxiliary_score),
    ]
    for enabled, flag in (
        (config.remove_transposons, "--remove-transposons"),
        (config.remove_fs, "--remove-fs"),
    ):
        if enabled:
            distill_argv.append(flag)
    if config.custom_distillate is not None:
        distill_argv.extend(("--custom-distillate", str(config.custom_distillate)))
    commands.append(
        CommandSpec(
            name="Distill DRAM-v auxiliary metabolic genes",
            environment=config.environment,
            argv=tuple(distill_argv),
            work_dir=config.output_dir,
            log_file=logs / "03_dramv_distill.log",
            expected_outputs=(config.amg_summary,),
            hash_expected_output_contents=False,
        )
    )
    return commands


def _remove_managed_path(path: Path, root: Path) -> None:
    resolved_root = root.resolve()
    resolved_path = path.resolve()
    if resolved_path.parent != resolved_root:
        raise ValueError(f"Refusing to remove a path outside vOTU AMG output: {path}")
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def prepare_output_directory(
    config: VOTUAMGConfig,
    *,
    force: bool,
    resume: bool,
    dry_run: bool,
) -> Dict[str, object]:
    if force and resume:
        raise ValueError("force and resume cannot be enabled together")
    root = config.output_dir
    manifest_path = run_manifest_path(config)
    managed = (
        config.virsorter_dir,
        config.annotate_dir,
        config.distill_dir,
        root / "logs",
        config.canonical_amg_summary,
        config.run_summary,
    )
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
                "Cannot resume because an input, parameter, database, or Conda "
                "environment changed; use --force or a new output directory."
            )
    elif previous and not force:
        raise FileExistsError(
            "The output directory already contains votus-AMG results; use "
            "--resume for an identical run or --force to restart."
        )
    if dry_run:
        return {"status": "dry-run", "configuration": configuration, "mode": "dry-run"}
    if force:
        validate_cleanup_targets(root, (*managed, manifest_path), (
            config.input_votus, config.prepared_fasta, config.affi_table,
            config.dram_config, config.custom_distillate,
            config.database_root, config.conda_environment_root,
        ))
    root.mkdir(parents=True, exist_ok=True)
    if force:
        for path in managed:
            if path.exists() or path.is_symlink():
                _remove_managed_path(path, root)
        if manifest_path.exists():
            manifest_path.unlink()
    manifest: Dict[str, object] = {
        "status": "running",
        "mode": "force" if force else "resume" if resume else "new",
        "previous_status": previous_status,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "configuration": configuration,
        "executed_steps": [],
        "skipped_steps": [],
    }
    _write_json(manifest_path, manifest)
    return manifest


def _clean_step(command: CommandSpec, config: VOTUAMGConfig) -> None:
    if command.name.startswith("Prepare"):
        target = config.virsorter_dir
    elif command.name.startswith("Annotate"):
        target = config.annotate_dir
    else:
        target = config.distill_dir
    if target.exists() or target.is_symlink():
        _remove_managed_path(target, config.output_dir)


def _count_tsv_rows(path: Path) -> int:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, delimiter="\t")
        return max(sum(1 for row in reader if row) - 1, 0)


def _count_fasta_records(path: Path) -> int:
    with path.open("r", encoding="utf-8") as handle:
        return sum(1 for line in handle if line.startswith(">"))


def _publish_results(config: VOTUAMGConfig) -> Dict[str, int]:
    if not config.annotations.is_file() or config.annotations.stat().st_size == 0:
        raise RuntimeError(f"DRAM-v annotations are missing or empty: {config.annotations}")
    if not config.amg_summary.is_file() or config.amg_summary.stat().st_size == 0:
        raise RuntimeError(f"DRAM-v AMG summary is missing or empty: {config.amg_summary}")
    temporary = config.canonical_amg_summary.with_suffix(".tsv.tmp")
    shutil.copyfile(config.amg_summary, temporary)
    temporary.replace(config.canonical_amg_summary)
    counts = {
        "input_votus": _count_fasta_records(config.input_votus),
        "dramv_sequences": _count_fasta_records(config.dramv_fasta),
        "annotated_genes": _count_tsv_rows(config.annotations),
        "amg_rows": _count_tsv_rows(config.amg_summary),
    }
    summary_tmp = config.run_summary.with_suffix(".tsv.tmp")
    with summary_tmp.open("w", encoding="utf-8", newline="") as handle:
        handle.write("metric\tvalue\n")
        for name, value in counts.items():
            handle.write(f"{name}\t{value}\n")
        handle.write(f"annotations\t{config.annotations}\n")
        handle.write(f"amg_summary\t{config.canonical_amg_summary}\n")
    summary_tmp.replace(config.run_summary)
    return counts


def run_votus_amg(
    config: VOTUAMGConfig,
    *,
    dry_run: bool = False,
    resume: bool = False,
    force: bool = False,
    executor=None,
) -> List[CommandSpec]:
    """Run VirSorter2-compatible preparation followed by DRAM-v."""
    _validate_config(config)
    commands = build_votus_amg_commands(config)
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
        "MetaVirome votus-AMG workflow started.",
        f"Input vOTUs: {config.input_votus}",
        f"DRAM-v input mode: {'prepared files' if config.uses_prepared_inputs else 'automatic VirSorter2 preparation'}",
        f"DRAM-v FASTA: {config.dramv_fasta}",
        f"VirSorter2 affi table: {config.dramv_affi_table}",
        f"DRAM-v config: {config.resolved_dram_config}",
        f"Output directory: {config.output_dir}",
        f"Threads: {config.threads}",
        f"Distill filters: max_auxiliary_score={config.max_auxiliary_score}, remove_transposons={config.remove_transposons}, remove_fs={config.remove_fs}",
    )
    command_executor = executor or CondaExecutor()
    upstream_reran = False
    try:
        for label, path, kind in required_resource_paths(config):
            valid = (
                path.is_file() and path.stat().st_size > 0
                if kind == "file"
                else path.is_dir()
            )
            _append_log(log, "PREFLIGHT", f"{label}: {'OK' if valid else 'MISSING'}", str(path))
            if not valid:
                raise FileNotFoundError(f"{label} is missing: {path}")
        for command in commands:
            command_executor.validate(command)
        _append_log(log, "PREFLIGHT", "All vOTU AMG resources passed validation.")

        for command in commands:
            _append_log(
                log,
                "PLAN",
                command.name,
                f"Environment: {command.environment}",
                f"Command: {command.display_command()}",
                f"Step log: {command.log_file}",
            )
            if resume and not upstream_reran and completed_step_outputs_are_valid(command):
                manifest["skipped_steps"].append(command.name)
                _append_log(log, "SKIP", f"Skipping fingerprint-verified step: {command.name}")
                continue
            if resume or upstream_reran:
                _clean_step(command, config)
            _append_log(log, "RUN", f"Starting step: {command.name}")
            command_executor.run(command)
            manifest["executed_steps"].append(command.name)
            upstream_reran = True
            _append_log(log, "DONE", f"Completed step: {command.name}")

        counts = _publish_results(config)
        manifest.update(
            {
                "status": "completed",
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "counts": counts,
                "canonical_amg_summary": str(config.canonical_amg_summary),
                "detailed_log": str(log),
            }
        )
        _write_json(run_manifest_path(config), manifest)
        _append_log(
            log,
            "SUCCESS",
            "MetaVirome votus-AMG completed successfully.",
            *(f"{name}: {value}" for name, value in counts.items()),
            f"Canonical AMG summary: {config.canonical_amg_summary}",
        )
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
        _append_log(log, "ERROR", f"{type(error).__name__}: {error}", traceback.format_exc())
        raise
