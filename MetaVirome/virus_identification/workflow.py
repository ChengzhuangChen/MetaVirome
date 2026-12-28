"""Workflow adapter for VIBRANT, VirSorter2, geNomad, and set selection."""

from dataclasses import dataclass, fields
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import traceback
from typing import Dict, List, Optional, Tuple

from ..config import CORE_ENVIRONMENT, database_path, environment_path
from ..core.executor import (
    CommandSpec,
    CondaExecutor,
    completed_step_outputs_are_valid,
)
from ..core.provenance import provenance_record


METHODS = {
    "all": ("VIBRANT", "VirSorter2", "geNomad"),
    "int": ("VIBRANT", "VirSorter2", "geNomad"),
    "un": ("VIBRANT", "VirSorter2", "geNomad"),
    "vb": ("VIBRANT",),
    "vs2": ("VirSorter2",),
    "gn": ("geNomad",),
}

RUN_MANIFEST_NAME = "virus_identification_run.json"
MANAGED_OUTPUT_NAMES = (
    "input",
    "VIBRANT",
    "VirSorter2",
    "geNomad",
    "consensus",
    "logs",
)

METHOD_ENVIRONMENTS = {
    "VIBRANT": "Virome-VIBRANT",
    "VirSorter2": "Virome-VirSorter2",
    "geNomad": "Virome-geNomad",
}

# main-run retains stable defaults derived from the original scripts while
# adapting removed options to current tool interfaces. The standalone module
# may override these values.
MAIN_RUN_IDENTIFICATION_PROFILE = {
    "VIBRANT": {
        "min_orfs": None,
        "virome": False,
        "no_plot": False,
    },
    "VirSorter2": {
        "min_score": 0.5,
        "include_groups": None,
        "provirus_off": False,
        "max_orf_per_seq": None,
        "prep_for_dramv": False,
        "keep_original_seq": True,
        "remove_tmpdir": True,
    },
    "geNomad": {
        "taxonomy_mode": "current-default",
        "filter_preset": "tool-default",
        "min_score": None,
        "splits": None,
        "sensitivity": None,
        "restart": False,
        "disable_find_proviruses": False,
        "disable_nn_classification": False,
        "verbose": False,
        "keep_intermediate": False,
    },
}


@dataclass(frozen=True)
class VirusIdentificationConfig:
    input_contigs: Path
    output_dir: Path
    database_root: Path
    conda_environment_root: Path
    methods: str = "all"
    min_length: int = 5000
    threads: int = 8
    virsorter_min_score: float = 0.5
    vibrant_min_orfs: Optional[int] = None
    vibrant_virome: bool = False
    vibrant_no_plot: bool = False
    virsorter_include_groups: Optional[str] = None
    virsorter_provirus_off: bool = False
    virsorter_max_orf_per_seq: Optional[int] = None
    virsorter_prep_for_dramv: bool = False
    virsorter_keep_original_seq: bool = True
    virsorter_remove_tmpdir: bool = True
    genomad_splits: Optional[int] = None
    genomad_taxonomy_mode: str = "current-default"
    genomad_filter_preset: str = "tool-default"
    genomad_min_score: Optional[float] = None
    genomad_sensitivity: Optional[float] = None
    genomad_restart: bool = False
    genomad_disable_find_proviruses: bool = False
    genomad_disable_nn_classification: bool = False
    genomad_verbose: bool = False
    genomad_keep_intermediate: bool = False

    @property
    def selected_methods(self) -> Tuple[str, ...]:
        try:
            return METHODS[self.methods]
        except KeyError as error:
            raise ValueError(f"Unknown virus identification method: {self.methods}") from error

    @property
    def minimum_support(self) -> int:
        if self.methods == "int":
            return 3
        if self.methods == "un":
            return 1
        return 2 if self.methods == "all" else 1

    @property
    def result_prefix(self) -> str:
        if self.methods == "int":
            return "intersection_3of3"
        if self.methods == "un":
            return "union_1of3"
        return {
            "all": "consensus_2of3",
            "vb": "vibrant_only",
            "vs2": "virsorter2_only",
            "gn": "genomad_only",
        }[self.methods]

    @property
    def final_fasta(self) -> Path:
        return self.output_dir / "consensus" / "final_virus_contigs.fasta"


def filtered_input_path(config: VirusIdentificationConfig) -> Path:
    return (
        config.output_dir
        / "input"
        / f"contigs_min_{config.min_length}bp.fasta"
    )


def length_filter_summary_path(config: VirusIdentificationConfig) -> Path:
    return config.output_dir / "input" / "length_filter_summary.tsv"


def run_manifest_path(config: VirusIdentificationConfig) -> Path:
    return config.output_dir / RUN_MANIFEST_NAME


def workflow_log_path(config: VirusIdentificationConfig) -> Path:
    return config.output_dir / "logs" / "virus_identification.log"


def _append_workflow_log(
    path: Path,
    level: str,
    message: str,
    *details: str,
) -> None:
    timestamp = datetime.now(timezone.utc).isoformat()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"[{timestamp}] [{level}] {message}\n")
        for detail in details:
            for line in str(detail).splitlines() or [""]:
                handle.write(f"    {line}\n")


def _configuration_record(config: VirusIdentificationConfig) -> Dict[str, object]:
    record: Dict[str, object] = {}
    for item in fields(config):
        value = getattr(config, item.name)
        record[item.name] = str(value) if isinstance(value, Path) else value
    stat = config.input_contigs.stat()
    digest = hashlib.sha256()
    with config.input_contigs.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    record["input_signature"] = {
        "size": stat.st_size,
        "modified_time_ns": stat.st_mtime_ns,
        "sha256": digest.hexdigest(),
    }
    database_names = {
        "VIBRANT": "VIBRANT",
        "VirSorter2": "VirSorter2",
        "geNomad": "genomad",
    }
    record["resource_fingerprints"] = provenance_record(
        databases={
            method: database_path(config.database_root, database_names[method])
            for method in config.selected_methods
        },
        environments={
            "MetaVirome": environment_path(
                config.conda_environment_root, CORE_ENVIRONMENT
            ),
            **{
                method: environment_path(
                    config.conda_environment_root, METHOD_ENVIRONMENTS[method]
                )
                for method in config.selected_methods
            },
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
    config: VirusIdentificationConfig,
    *,
    force: bool,
    resume: bool,
    dry_run: bool,
) -> Dict[str, object]:
    """Validate the output policy and prepare module-owned paths and metadata."""
    if force and resume:
        raise ValueError("force and resume cannot be enabled together")

    output_root = config.output_dir
    manifest_path = run_manifest_path(config)
    managed_paths = [output_root / name for name in MANAGED_OUTPUT_NAMES]
    previous_results = manifest_path.exists() or any(
        path.exists() or path.is_symlink() for path in managed_paths
    )
    configuration = _configuration_record(config)
    previous_status = None

    if resume and previous_results:
        if not manifest_path.is_file():
            raise RuntimeError(
                "Cannot safely resume: the output contains module results but "
                f"{RUN_MANIFEST_NAME} is missing; use --force to restart."
            )
        previous_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        previous_status = previous_manifest.get("status")
        if previous_manifest.get("configuration") != configuration:
            raise RuntimeError(
                "Cannot resume because the analysis configuration or input file "
                "has changed; use --force or choose a new output directory."
            )
    elif previous_results and not force:
        raise FileExistsError(
            "The output directory already contains virus-identification results; "
            "use --resume for the same configuration or --force to restart."
        )

    if dry_run:
        return {
            "status": "dry-run",
            "configuration": configuration,
        }

    output_root.mkdir(parents=True, exist_ok=True)
    if force:
        from ..core.output_safety import validate_config_cleanup
        validate_config_cleanup(config, (*managed_paths, manifest_path))
        resolved_root = output_root.resolve()
        filesystem_root = Path(resolved_root.anchor).resolve()
        if resolved_root in (filesystem_root, Path.home().resolve()):
            raise ValueError(
                f"Refusing to force-clean an unsafe output directory: {resolved_root}"
            )
        resolved_input = config.input_contigs.resolve()
        for managed_path in managed_paths:
            if resolved_input.is_relative_to(managed_path.resolve()):
                raise ValueError(
                    "Refusing to force-clean because the input FASTA is inside "
                    f"a managed output directory: {resolved_input}"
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


def _clean_step_outputs(
    command: CommandSpec,
    config: VirusIdentificationConfig,
) -> None:
    """Remove only outputs owned by one virus-identification step."""
    directory_by_name = {
        "Filter input contigs by length": config.output_dir / "input",
        "VIBRANT virus identification": config.output_dir / "VIBRANT",
        "VirSorter2 virus identification": config.output_dir / "VirSorter2",
        "geNomad virus identification": config.output_dir / "geNomad",
        "Virus identification consensus": config.output_dir / "consensus",
        "Virus identification three-tool intersection": config.output_dir
        / "consensus",
        "Virus identification three-tool union": config.output_dir / "consensus",
    }
    directory = directory_by_name.get(command.name)
    if directory is None:
        raise ValueError(f"No managed output mapping exists for step: {command.name}")
    _remove_managed_path(directory, config.output_dir)


def vibrant_result_path(config: VirusIdentificationConfig) -> Path:
    stem = filtered_input_path(config).stem
    return (
        config.output_dir
        / "VIBRANT"
        / f"VIBRANT_{stem}"
        / f"VIBRANT_phages_{stem}"
        / f"{stem}.phages_combined.fna"
    )


def virsorter2_result_path(config: VirusIdentificationConfig) -> Path:
    return config.output_dir / "VirSorter2" / "pass" / "final-viral-combined.fa"


def virsorter2_dramv_result_paths(
    config: VirusIdentificationConfig,
) -> Tuple[Path, Path]:
    dramv_dir = config.output_dir / "VirSorter2" / "pass" / "for-dramv"
    return (
        dramv_dir / "final-viral-combined-for-dramv.fa",
        dramv_dir / "viral-affi-contigs-for-dramv.tab",
    )


def genomad_result_path(config: VirusIdentificationConfig) -> Path:
    stem = filtered_input_path(config).stem
    return config.output_dir / "geNomad" / f"{stem}_summary" / f"{stem}_virus.fna"


def required_database_paths(
    config: VirusIdentificationConfig,
) -> Dict[str, Tuple[Path, ...]]:
    """Return database directories required by the selected tools."""
    requirements: Dict[str, Tuple[Path, ...]] = {}
    if "VIBRANT" in config.selected_methods:
        vibrant_root = database_path(config.database_root, "VIBRANT")
        requirements["VIBRANT"] = (
            vibrant_root / "databases",
            vibrant_root / "files",
        )
    if "VirSorter2" in config.selected_methods:
        requirements["VirSorter2"] = (
            database_path(config.database_root, "VirSorter2"),
        )
    if "geNomad" in config.selected_methods:
        requirements["geNomad"] = (
            database_path(config.database_root, "genomad"),
        )
    return requirements


def build_virus_identification_commands(
    config: VirusIdentificationConfig,
) -> List[CommandSpec]:
    """Build tool and set-selection commands without executing them."""
    script_dir = Path(__file__).resolve().parents[1] / "scripts"
    logs_dir = config.output_dir / "logs"
    method_results: Dict[str, Path] = {}
    filtered_input = filtered_input_path(config)
    filter_summary = length_filter_summary_path(config)
    commands: List[CommandSpec] = [
        CommandSpec(
            name="Filter input contigs by length",
            environment=environment_path(
                config.conda_environment_root, CORE_ENVIRONMENT
            ),
            argv=(
                "python",
                str(script_dir / "filter_contigs_by_length.py"),
                "--input",
                str(config.input_contigs),
                "--output",
                str(filtered_input),
                "--summary",
                str(filter_summary),
                "--minimum-length",
                str(config.min_length),
            ),
            work_dir=config.output_dir,
            log_file=logs_dir / "length_filter.log",
            expected_outputs=(filtered_input, filter_summary),
        )
    ]

    if "VIBRANT" in config.selected_methods:
        output_dir = config.output_dir / "VIBRANT"
        result_path = vibrant_result_path(config)
        method_results["VIBRANT"] = result_path
        wrapper_argv = [
            "python",
            str(script_dir / "run_vibrant.py"),
            "--input",
            str(filtered_input),
            "--out-dir",
            str(output_dir),
            "--db-dir",
            str(database_path(config.database_root, "VIBRANT")),
            "--threads",
            str(config.threads),
            "--min-length",
            str(config.min_length),
        ]
        if config.vibrant_min_orfs is not None:
            wrapper_argv.extend(["--min-orfs", str(config.vibrant_min_orfs)])
        if config.vibrant_virome:
            wrapper_argv.append("--virome")
        if config.vibrant_no_plot:
            wrapper_argv.append("--no-plot")
        commands.append(
            CommandSpec(
                name="VIBRANT virus identification",
                environment=environment_path(
                    config.conda_environment_root, METHOD_ENVIRONMENTS["VIBRANT"]
                ),
                argv=tuple(wrapper_argv),
                work_dir=config.output_dir,
                log_file=logs_dir / "VIBRANT.log",
                expected_outputs=(result_path,),
            )
        )

    if "VirSorter2" in config.selected_methods:
        output_dir = config.output_dir / "VirSorter2"
        result_path = virsorter2_result_path(config)
        method_results["VirSorter2"] = result_path
        wrapper_argv = [
            "python",
            str(script_dir / "run_virsorter2.py"),
            "--input",
            str(filtered_input),
            "--out-dir",
            str(output_dir),
            "--db-dir",
            str(database_path(config.database_root, "VirSorter2")),
            "--threads",
            str(config.threads),
            "--min-length",
            str(config.min_length),
            "--min-score",
            str(config.virsorter_min_score),
            (
                "--keep-original-seq"
                if config.virsorter_keep_original_seq
                else "--trim-original-seq"
            ),
            (
                "--remove-tmpdir"
                if config.virsorter_remove_tmpdir
                else "--keep-tmpdir"
            ),
        ]
        if config.virsorter_include_groups:
            wrapper_argv.extend(
                ["--include-groups", config.virsorter_include_groups]
            )
        if config.virsorter_provirus_off:
            wrapper_argv.append("--provirus-off")
        if config.virsorter_max_orf_per_seq is not None:
            wrapper_argv.extend(
                ["--max-orf-per-seq", str(config.virsorter_max_orf_per_seq)]
            )
        if config.virsorter_prep_for_dramv:
            wrapper_argv.append("--prep-for-dramv")
        virsorter_expected_outputs = [result_path]
        if config.virsorter_prep_for_dramv:
            virsorter_expected_outputs.extend(
                virsorter2_dramv_result_paths(config)
            )
        commands.append(
            CommandSpec(
                name="VirSorter2 virus identification",
                environment=environment_path(
                    config.conda_environment_root,
                    METHOD_ENVIRONMENTS["VirSorter2"],
                ),
                argv=tuple(wrapper_argv),
                work_dir=config.output_dir,
                log_file=logs_dir / "VirSorter2.log",
                expected_outputs=tuple(virsorter_expected_outputs),
            )
        )

    if "geNomad" in config.selected_methods:
        output_dir = config.output_dir / "geNomad"
        result_path = genomad_result_path(config)
        method_results["geNomad"] = result_path
        wrapper_argv = [
            "python",
            str(script_dir / "run_genomad.py"),
            "--input",
            str(filtered_input),
            "--out-dir",
            str(output_dir),
            "--db-dir",
            str(database_path(config.database_root, "genomad")),
            "--threads",
            str(config.threads),
            "--taxonomy-mode",
            config.genomad_taxonomy_mode,
            "--filter-preset",
            config.genomad_filter_preset,
        ]
        if config.genomad_splits is not None:
            wrapper_argv.extend(["--splits", str(config.genomad_splits)])
        if config.genomad_min_score is not None:
            wrapper_argv.extend(["--min-score", str(config.genomad_min_score)])
        if config.genomad_sensitivity is not None:
            wrapper_argv.extend(
                ["--sensitivity", str(config.genomad_sensitivity)]
            )
        for enabled, option in (
            (config.genomad_restart, "--restart"),
            (
                config.genomad_disable_find_proviruses,
                "--disable-find-proviruses",
            ),
            (
                config.genomad_disable_nn_classification,
                "--disable-nn-classification",
            ),
            (config.genomad_verbose, "--verbose"),
            (config.genomad_keep_intermediate, "--keep-intermediate"),
        ):
            if enabled:
                wrapper_argv.append(option)
        commands.append(
            CommandSpec(
                name="geNomad virus identification",
                environment=environment_path(
                    config.conda_environment_root, METHOD_ENVIRONMENTS["geNomad"]
                ),
                argv=tuple(wrapper_argv),
                work_dir=config.output_dir,
                log_file=logs_dir / "geNomad.log",
                expected_outputs=(result_path,),
            )
        )

    consensus_dir = config.output_dir / "consensus"
    if config.methods == "int":
        consensus_script = script_dir / "build_virus_intersection.py"
        consensus_name = "Virus identification three-tool intersection"
        consensus_argv = [
            "python",
            str(consensus_script),
            "--input",
            str(filtered_input),
            "--out-dir",
            str(consensus_dir),
        ]
    elif config.methods == "un":
        consensus_script = script_dir / "build_virus_union.py"
        consensus_name = "Virus identification three-tool union"
        consensus_argv = [
            "python",
            str(consensus_script),
            "--input",
            str(filtered_input),
            "--out-dir",
            str(consensus_dir),
        ]
    else:
        consensus_script = script_dir / "build_virus_consensus.py"
        consensus_name = "Virus identification consensus"
        consensus_argv = [
            "python",
            str(consensus_script),
            "--input",
            str(filtered_input),
            "--out-dir",
            str(consensus_dir),
            "--minimum-support",
            str(config.minimum_support),
            "--result-prefix",
            config.result_prefix,
            "--summary-label",
            config.result_prefix,
        ]
    for method_name in config.selected_methods:
        consensus_argv.extend(
            ["--method", f"{method_name}={method_results[method_name]}"]
        )
    consensus_outputs = (
        consensus_dir / "final_virus_contigs.fasta",
        consensus_dir / f"{config.result_prefix}.fasta",
        consensus_dir / f"{config.result_prefix}.ids.txt",
        consensus_dir / "virus_method_support.tsv",
        consensus_dir / "set_relationship_summary.tsv",
        consensus_dir / "unmatched_prediction_headers.tsv",
    )
    commands.append(
        CommandSpec(
            name=consensus_name,
            environment=environment_path(
                config.conda_environment_root, CORE_ENVIRONMENT
            ),
            argv=tuple(consensus_argv),
            work_dir=config.output_dir,
            log_file=logs_dir / "consensus.log",
            expected_outputs=consensus_outputs,
        )
    )
    return commands


def run_virus_identification(
    config: VirusIdentificationConfig,
    dry_run: bool = False,
    executor: CondaExecutor = None,
    force: bool = False,
    resume: bool = False,
) -> List[CommandSpec]:
    """Run selected identification tools and build the final selected FASTA."""
    if not config.input_contigs.is_file():
        raise FileNotFoundError(f"Input contigs do not exist: {config.input_contigs}")
    if config.input_contigs.suffix.lower() not in (".fa", ".fasta"):
        raise ValueError("Input contigs must use .fa or .fasta suffix")
    if config.min_length < 1000:
        raise ValueError("min_length must be at least 1000 bp")
    if config.threads < 1:
        raise ValueError("threads must be positive")
    if not 0 <= config.virsorter_min_score <= 1:
        raise ValueError("virsorter_min_score must be between 0 and 1")
    if config.vibrant_min_orfs is not None and config.vibrant_min_orfs < 4:
        raise ValueError("vibrant_min_orfs must be at least 4")
    if (
        config.virsorter_max_orf_per_seq is not None
        and not config.virsorter_provirus_off
    ):
        raise ValueError("virsorter_max_orf_per_seq requires virsorter_provirus_off")
    if (
        config.virsorter_max_orf_per_seq is not None
        and config.virsorter_max_orf_per_seq < 1
    ):
        raise ValueError("virsorter_max_orf_per_seq must be positive")
    if config.genomad_splits is not None and config.genomad_splits < 0:
        raise ValueError("genomad_splits cannot be negative")
    if config.genomad_min_score is not None and not 0 <= config.genomad_min_score <= 1:
        raise ValueError("genomad_min_score must be between 0 and 1")
    if config.genomad_sensitivity is not None and config.genomad_sensitivity < 0:
        raise ValueError("genomad_sensitivity cannot be negative")
    if (
        config.genomad_filter_preset != "tool-default"
        and config.genomad_min_score is not None
    ):
        raise ValueError("geNomad filter presets cannot be combined with min_score")
    if config.genomad_taxonomy_mode not in (
        "current-default",
        "lenient",
    ):
        raise ValueError("Unknown geNomad taxonomy mode")
    if config.genomad_filter_preset not in (
        "tool-default",
        "conservative",
        "relaxed",
    ):
        raise ValueError("Unknown geNomad filter preset")
    commands = build_virus_identification_commands(config)
    command_executor = executor or CondaExecutor()
    run_manifest = prepare_output_directory(
        config,
        force=force,
        resume=resume,
        dry_run=dry_run,
    )
    if dry_run:
        return commands

    detailed_log = workflow_log_path(config)
    detailed_log.parent.mkdir(parents=True, exist_ok=True)
    if not resume:
        detailed_log.write_text("", encoding="utf-8")
    _append_workflow_log(
        detailed_log,
        "INFO",
        "MetaVirome virus-identification workflow started.",
        f"Mode: {run_manifest['mode']}",
        f"Input contigs: {config.input_contigs}",
        f"Output directory: {config.output_dir}",
        f"Method mode: {config.methods}",
        f"Selected tools: {', '.join(config.selected_methods)}",
        f"Minimum support: {config.minimum_support}",
        f"Minimum contig length: {config.min_length} bp",
        f"Threads: {config.threads}",
        f"Database root: {config.database_root}",
        f"Conda environment root: {config.conda_environment_root}",
        f"Final FASTA: {config.final_fasta}",
        f"Run manifest: {run_manifest_path(config)}",
    )
    _append_workflow_log(
        detailed_log,
        "INFO",
        "Saved configuration and input signature.",
        json.dumps(run_manifest["configuration"], ensure_ascii=False, sort_keys=True),
    )
    for index, command in enumerate(commands, start=1):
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
        database_requirements = required_database_paths(config)
        missing_databases = [
            path
            for paths in database_requirements.values()
            for path in paths
            if not path.is_dir()
        ]
        for tool_name, paths in database_requirements.items():
            for path in paths:
                _append_workflow_log(
                    detailed_log,
                    "PREFLIGHT",
                    f"Database check for {tool_name}: {'OK' if path.is_dir() else 'MISSING'}",
                    str(path),
                )
        if missing_databases:
            missing_text = ", ".join(str(path) for path in missing_databases)
            raise FileNotFoundError(
                "Required virus identification database directories are missing: "
                f"{missing_text}"
            )

        required_environments = sorted(
            {command.environment for command in commands},
            key=str,
        )
        missing_environments = [
            path for path in required_environments if not path.is_dir()
        ]
        for path in required_environments:
            _append_workflow_log(
                detailed_log,
                "PREFLIGHT",
                f"Conda environment check: {'OK' if path.is_dir() else 'MISSING'}",
                str(path),
            )
        if missing_environments:
            missing_text = ", ".join(str(path) for path in missing_environments)
            raise FileNotFoundError(
                f"Required Conda environments are missing: {missing_text}"
            )

        for command in commands:
            command_executor.validate(command)
        _append_workflow_log(
            detailed_log,
            "PREFLIGHT",
            "All required databases, Conda environments, and working directories passed validation.",
        )

        for command in commands:
            outputs_complete = bool(command.expected_outputs) and all(
                path.exists() for path in command.expected_outputs
            )
            safely_completed = _step_manifest_is_completed(command)
            if (
                resume
                and not upstream_reran
                and outputs_complete
                and safely_completed
            ):
                run_manifest["skipped_steps"].append(command.name)
                _append_workflow_log(
                    detailed_log,
                    "SKIP",
                    f"Skipping verified completed step: {command.name}",
                    "Reason: --resume was requested, configuration matched, and all expected outputs exist.",
                )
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
            run_manifest["executed_steps"].append(command.name)
            upstream_reran = True
            _append_workflow_log(
                detailed_log,
                "DONE",
                f"Completed step: {command.name}",
                *(f"Validated output: {path}" for path in command.expected_outputs),
            )
        run_manifest.update(
            {
                "status": "completed-no-viruses" if config.final_fasta.stat().st_size == 0 else "completed",
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "detailed_log": str(detailed_log),
            }
        )
        _write_json(run_manifest_path(config), run_manifest)
        _append_workflow_log(
            detailed_log,
            "SUCCESS",
            "MetaVirome virus-identification workflow completed successfully.",
            f"Final FASTA: {config.final_fasta}",
            f"Executed steps: {len(run_manifest['executed_steps'])}",
            f"Skipped steps: {len(run_manifest['skipped_steps'])}",
        )
        if run_manifest["status"] == "completed-no-viruses":
            _append_workflow_log(detailed_log, "NO_RESULTS",
                                 "No viral contigs met the selected support threshold. This is a valid zero-hit outcome.")
    except Exception as error:
        run_manifest.update(
            {
                "status": "failed",
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "error_type": type(error).__name__,
                "error": str(error),
                "detailed_log": str(detailed_log),
            }
        )
        _write_json(run_manifest_path(config), run_manifest)
        _append_workflow_log(
            detailed_log,
            "ERROR",
            "MetaVirome virus-identification workflow failed.",
            f"Exception type: {type(error).__name__}",
            f"Exception message: {error}",
            "Python traceback:",
            traceback.format_exc().rstrip(),
            "Troubleshooting: inspect this workflow log, then inspect the most recent step log and its JSON manifest.",
            "After correcting the cause, use --resume only with the identical input and configuration; otherwise use --force or a new output directory.",
        )
        raise
    return commands
