"""fastp quality control and per-sample metagenome assembly orchestration."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, fields
from datetime import datetime, timezone
import csv
import json
from pathlib import Path
import shutil
import traceback
from typing import Dict, List, Optional, Tuple

from ..config import environment_path
from ..core.executor import (
    CommandSpec,
    CondaExecutor,
    completed_step_outputs_are_valid,
)
from ..core.provenance import file_fingerprint, provenance_record
from ..votus_mapping.workflow import ReadPair


RUN_MANIFEST_NAME = "qc_assembly_run.json"
MANAGED_OUTPUT_NAMES = (
    "clean_reads",
    "fastp_reports",
    "assembly_work",
    "assembled_contigs",
    "logs",
    "samples.tsv",
)
ASSEMBLERS = ("megahit", "metaspades")


@dataclass(frozen=True)
class QCAssemblyConfig:
    """Configuration for paired-end read QC and metagenome assembly."""

    read_pairs: Tuple[ReadPair, ...]
    output_dir: Path
    conda_environment_root: Path
    assembler: str = "megahit"
    threads: int = 20
    sample_jobs: Optional[int] = None
    fastp_qualified_quality_phred: int = 20
    fastp_length_required: int = 50
    fastp_unqualified_percent_limit: Optional[int] = None
    fastp_n_base_limit: Optional[int] = None
    fastp_average_qual: Optional[int] = None
    fastp_detect_adapter_for_pe: bool = False
    fastp_correction: bool = False
    fastp_low_complexity_filter: bool = False
    fastp_complexity_threshold: int = 30
    fastp_trim_front1: int = 0
    fastp_trim_front2: int = 0
    fastp_trim_tail1: int = 0
    fastp_trim_tail2: int = 0
    megahit_memory: str = "0.9"
    megahit_min_contig_len: int = 200
    megahit_preset: Optional[str] = None
    megahit_k_list: Optional[str] = None
    megahit_min_count: Optional[int] = None
    megahit_kmin_1pass: bool = False
    megahit_no_mercy: bool = False
    keep_assembler_tmp: bool = False
    metaspades_k: str = "21,33,55,77"
    metaspades_memory_gb: int = 300
    metaspades_only_assembler: bool = True

    @property
    def environment(self) -> Path:
        return environment_path(self.conda_environment_root, "Virome-qc_assembly")

    @property
    def clean_reads_dir(self) -> Path:
        return self.output_dir / "clean_reads"

    @property
    def reports_dir(self) -> Path:
        return self.output_dir / "fastp_reports"

    @property
    def assembly_work_dir(self) -> Path:
        return self.output_dir / "assembly_work"

    @property
    def assembled_contigs_dir(self) -> Path:
        return self.output_dir / "assembled_contigs"

    @property
    def allocated_sample_jobs(self) -> int:
        if self.sample_jobs is not None:
            return min(self.sample_jobs, len(self.read_pairs), self.threads)
        return 1

    @property
    def per_sample_threads(self) -> int:
        return max(1, self.threads // self.allocated_sample_jobs)

    @property
    def fastp_threads(self) -> int:
        return min(16, self.per_sample_threads)

    def clean_read1(self, pair: ReadPair) -> Path:
        return self.clean_reads_dir / f"{pair.sample_id}_R1.fastq.gz"

    def clean_read2(self, pair: ReadPair) -> Path:
        return self.clean_reads_dir / f"{pair.sample_id}_R2.fastq.gz"

    def canonical_contigs(self, pair: ReadPair) -> Path:
        return self.assembled_contigs_dir / f"{pair.sample_id}.contigs.fasta"

    def assembler_output_dir(self, pair: ReadPair) -> Path:
        return self.assembly_work_dir / pair.sample_id

    def raw_contigs(self, pair: ReadPair) -> Path:
        filename = "final.contigs.fa" if self.assembler == "megahit" else "contigs.fasta"
        return self.assembler_output_dir(pair) / filename


def run_manifest_path(config: QCAssemblyConfig) -> Path:
    return config.output_dir / RUN_MANIFEST_NAME


def workflow_log_path(config: QCAssemblyConfig) -> Path:
    return config.output_dir / "logs" / "qc_assembly.log"


def _append_log(path: Path, level: str, message: str, *details: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).isoformat()
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"[{timestamp}] [{level}] {message}\n")
        for detail in details:
            for line in str(detail).splitlines() or [""]:
                handle.write(f"    {line}\n")


def _configuration_record(config: QCAssemblyConfig) -> Dict[str, object]:
    record: Dict[str, object] = {}
    for item in fields(config):
        value = getattr(config, item.name)
        if item.name == "read_pairs":
            record[item.name] = [
                {
                    "sample_id": pair.sample_id,
                    "read1": str(pair.read1),
                    "read2": str(pair.read2),
                }
                for pair in config.read_pairs
            ]
        else:
            record[item.name] = str(value) if isinstance(value, Path) else value
    record["read_signatures"] = {
        pair.sample_id: {
            "read1": file_fingerprint(pair.read1, hash_content=False),
            "read2": file_fingerprint(pair.read2, hash_content=False),
        }
        for pair in config.read_pairs
    }
    record["resource_fingerprints"] = provenance_record(
        environments={"qc_assembly": config.environment}
    )
    record["allocated_threads"] = {
        "total": config.threads,
        "concurrent_samples": config.allocated_sample_jobs,
        "per_sample": config.per_sample_threads,
        "fastp_per_sample": config.fastp_threads,
    }
    return record


def _write_json(path: Path, content: Dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(content, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _remove_managed_path(path: Path, root: Path) -> None:
    resolved_root = root.resolve()
    resolved_path = path.resolve()
    if resolved_path == resolved_root or not resolved_path.is_relative_to(resolved_root):
        raise ValueError(f"Refusing to remove unsafe qc_assembly path: {path}")
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def _write_sample_table(config: QCAssemblyConfig) -> None:
    path = config.output_dir / "samples.tsv"
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(
            ("sample_id", "input_read1", "input_read2", "clean_read1", "clean_read2", "contigs")
        )
        for pair in config.read_pairs:
            writer.writerow(
                (
                    pair.sample_id,
                    pair.read1,
                    pair.read2,
                    config.clean_read1(pair),
                    config.clean_read2(pair),
                    config.canonical_contigs(pair),
                )
            )
    temporary.replace(path)


def prepare_output_directory(
    config: QCAssemblyConfig,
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
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        previous_status = old.get("status")
        if old.get("configuration") != configuration:
            raise RuntimeError(
                "Cannot resume because an input, environment, or qc_assembly parameter "
                "changed; use --force or a new output directory."
            )
    elif previous and not force:
        raise FileExistsError(
            "The output directory already contains qc_assembly results; use --resume "
            "for an identical run or --force to restart."
        )
    if dry_run:
        return {"status": "dry-run", "configuration": configuration, "mode": "dry-run"}

    root.mkdir(parents=True, exist_ok=True)
    if force:
        from ..core.output_safety import validate_config_cleanup
        validate_config_cleanup(config, (*managed, manifest_path))
        resolved_root = root.resolve()
        filesystem_root = Path(resolved_root.anchor).resolve()
        if resolved_root in (filesystem_root, Path.home().resolve()):
            raise ValueError(f"Refusing to force-clean unsafe output: {resolved_root}")
        protected = [pair.read1.resolve() for pair in config.read_pairs]
        protected.extend(pair.read2.resolve() for pair in config.read_pairs)
        for path in managed:
            resolved_managed = path.resolve()
            if any(item.is_relative_to(resolved_managed) for item in protected):
                raise ValueError(f"An input read is inside a managed output path: {path}")
        for path in managed:
            if path.exists() or path.is_symlink():
                _remove_managed_path(path, root)
        if manifest_path.exists() or manifest_path.is_symlink():
            _remove_managed_path(manifest_path, root)

    for directory in (
        config.clean_reads_dir,
        config.reports_dir,
        config.assembly_work_dir,
        config.assembled_contigs_dir,
        config.output_dir / "logs",
    ):
        directory.mkdir(parents=True, exist_ok=True)
    _write_sample_table(config)
    manifest: Dict[str, object] = {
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


def _fastp_argv(config: QCAssemblyConfig, pair: ReadPair) -> Tuple[str, ...]:
    argv = [
        "fastp",
        "--in1", str(pair.read1),
        "--in2", str(pair.read2),
        "--out1", str(config.clean_read1(pair)),
        "--out2", str(config.clean_read2(pair)),
        "--html", str(config.reports_dir / f"{pair.sample_id}.fastp.html"),
        "--json", str(config.reports_dir / f"{pair.sample_id}.fastp.json"),
        "--thread", str(config.fastp_threads),
        "--qualified_quality_phred", str(config.fastp_qualified_quality_phred),
        "--length_required", str(config.fastp_length_required),
    ]
    optional_values = (
        ("--unqualified_percent_limit", config.fastp_unqualified_percent_limit),
        ("--n_base_limit", config.fastp_n_base_limit),
        ("--average_qual", config.fastp_average_qual),
        ("--trim_front1", config.fastp_trim_front1 or None),
        ("--trim_front2", config.fastp_trim_front2 or None),
        ("--trim_tail1", config.fastp_trim_tail1 or None),
        ("--trim_tail2", config.fastp_trim_tail2 or None),
    )
    for option, value in optional_values:
        if value is not None:
            argv.extend((option, str(value)))
    if config.fastp_detect_adapter_for_pe:
        argv.append("--detect_adapter_for_pe")
    if config.fastp_correction:
        argv.append("--correction")
    if config.fastp_low_complexity_filter:
        argv.extend(("--low_complexity_filter", "--complexity_threshold", str(config.fastp_complexity_threshold)))
    return tuple(argv)


def _assembly_argv(config: QCAssemblyConfig, pair: ReadPair) -> Tuple[str, ...]:
    output_dir = config.assembler_output_dir(pair)
    if config.assembler == "megahit":
        argv = [
            "megahit",
            "-1", str(config.clean_read1(pair)),
            "-2", str(config.clean_read2(pair)),
            "--out-dir", str(output_dir),
            "--num-cpu-threads", str(config.per_sample_threads),
            "--memory", config.megahit_memory,
            "--min-contig-len", str(config.megahit_min_contig_len),
        ]
        if config.megahit_preset is not None:
            argv.extend(("--presets", config.megahit_preset))
        if config.megahit_k_list is not None:
            argv.extend(("--k-list", config.megahit_k_list))
        if config.megahit_min_count is not None:
            argv.extend(("--min-count", str(config.megahit_min_count)))
        if config.megahit_kmin_1pass:
            argv.append("--kmin-1pass")
        if config.megahit_no_mercy:
            argv.append("--no-mercy")
        if config.keep_assembler_tmp:
            argv.append("--keep-tmp-files")
        return tuple(argv)

    argv = [
        "spades.py",
        "--meta",
        "-1", str(config.clean_read1(pair)),
        "-2", str(config.clean_read2(pair)),
        "-o", str(output_dir),
        "-t", str(config.per_sample_threads),
        "--memory", str(config.metaspades_memory_gb),
        "-k", config.metaspades_k,
    ]
    if config.metaspades_only_assembler:
        argv.append("--only-assembler")
    return tuple(argv)


def build_qc_assembly_commands(config: QCAssemblyConfig) -> List[CommandSpec]:
    """Build fastp, assembler, and canonical FASTA publication commands."""
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    logs = config.output_dir / "logs"
    commands: List[CommandSpec] = []
    for pair in config.read_pairs:
        fastp_outputs = (
            config.clean_read1(pair),
            config.clean_read2(pair),
            config.reports_dir / f"{pair.sample_id}.fastp.html",
            config.reports_dir / f"{pair.sample_id}.fastp.json",
        )
        commands.append(
            CommandSpec(
                name=f"fastp quality control: {pair.sample_id}",
                environment=config.environment,
                argv=_fastp_argv(config, pair),
                work_dir=config.output_dir,
                log_file=logs / f"{pair.sample_id}.fastp.log",
                expected_outputs=fastp_outputs,
                hash_expected_output_contents=False,
            )
        )
        commands.append(
            CommandSpec(
                name=f"{config.assembler} assembly: {pair.sample_id}",
                environment=config.environment,
                argv=_assembly_argv(config, pair),
                work_dir=config.output_dir,
                log_file=logs / f"{pair.sample_id}.{config.assembler}.log",
                expected_outputs=(config.raw_contigs(pair),),
                hash_expected_output_contents=False,
            )
        )
        commands.append(
            CommandSpec(
                name=f"Publish assembled contigs: {pair.sample_id}",
                environment=config.environment,
                argv=(
                    "python", str(scripts / "publish_assembly.py"),
                    "--input", str(config.raw_contigs(pair)),
                    "--output", str(config.canonical_contigs(pair)),
                    "--sample-id", pair.sample_id,
                ),
                work_dir=config.output_dir,
                log_file=logs / f"{pair.sample_id}.publish.log",
                expected_outputs=(config.canonical_contigs(pair),),
            )
        )
    return commands


def _validate_k_list(value: str, label: str) -> None:
    try:
        values = [int(item) for item in value.split(",")]
    except ValueError as error:
        raise ValueError(f"{label} must be a comma-separated list of odd integers") from error
    if not values or any(item < 15 or item % 2 == 0 for item in values):
        raise ValueError(f"{label} must contain odd k-mer values of at least 15")
    if values != sorted(set(values)):
        raise ValueError(f"{label} must contain unique values in increasing order")


def _validate_config(config: QCAssemblyConfig) -> None:
    if not config.read_pairs:
        raise ValueError("At least one paired-end sample is required")
    if config.assembler not in ASSEMBLERS:
        raise ValueError("assembler must be megahit or metaspades")
    if config.threads < 1:
        raise ValueError("threads must be positive")
    if config.sample_jobs is not None and config.sample_jobs < 1:
        raise ValueError("sample_jobs must be positive")
    for pair in config.read_pairs:
        for read in (pair.read1, pair.read2):
            if not read.is_file():
                raise FileNotFoundError(f"Input read does not exist: {read}")
            if read.stat().st_size == 0:
                raise ValueError(f"Input read is empty: {read}")
    for label, value in (
        ("fastp_qualified_quality_phred", config.fastp_qualified_quality_phred),
        ("fastp_unqualified_percent_limit", config.fastp_unqualified_percent_limit),
        ("fastp_average_qual", config.fastp_average_qual),
        ("fastp_complexity_threshold", config.fastp_complexity_threshold),
    ):
        if value is not None and not 0 <= value <= 100:
            raise ValueError(f"{label} must be between 0 and 100")
    if config.fastp_length_required < 1:
        raise ValueError("fastp_length_required must be positive")
    if config.fastp_n_base_limit is not None and config.fastp_n_base_limit < 0:
        raise ValueError("fastp_n_base_limit cannot be negative")
    for label, value in (
        ("fastp_trim_front1", config.fastp_trim_front1),
        ("fastp_trim_front2", config.fastp_trim_front2),
        ("fastp_trim_tail1", config.fastp_trim_tail1),
        ("fastp_trim_tail2", config.fastp_trim_tail2),
    ):
        if value < 0:
            raise ValueError(f"{label} cannot be negative")
    try:
        numeric_memory = float(config.megahit_memory)
    except ValueError:
        raise ValueError(
            "megahit_memory must be a positive numeric fraction or byte count"
        )
    if numeric_memory <= 0:
        raise ValueError("megahit_memory must be positive")
    if config.megahit_min_contig_len < 1:
        raise ValueError("megahit_min_contig_len must be positive")
    if config.megahit_k_list is not None:
        _validate_k_list(config.megahit_k_list, "megahit_k_list")
        if config.megahit_preset is not None:
            raise ValueError("megahit_k_list and megahit_preset cannot be used together")
    if config.megahit_min_count is not None and config.megahit_min_count < 1:
        raise ValueError("megahit_min_count must be positive")
    _validate_k_list(config.metaspades_k, "metaspades_k")
    if config.metaspades_memory_gb < 1:
        raise ValueError("metaspades_memory_gb must be positive")


def _clean_command_outputs(command: CommandSpec, config: QCAssemblyConfig) -> None:
    if " assembly: " in command.name:
        sample_id = command.name.rsplit(": ", 1)[1]
        directory = config.assembly_work_dir / sample_id
        if directory.exists() or directory.is_symlink():
            _remove_managed_path(directory, config.output_dir)
        return
    for output in command.expected_outputs:
        if output.exists() or output.is_symlink():
            _remove_managed_path(output, config.output_dir)


def _run_sample_pipeline(
    commands: Tuple[CommandSpec, CommandSpec, CommandSpec],
    *,
    config: QCAssemblyConfig,
    executor: CondaExecutor,
    resume: bool,
    log: Path,
) -> Tuple[List[str], List[str]]:
    executed: List[str] = []
    skipped: List[str] = []
    upstream_reran = False
    for command in commands:
        if resume and not upstream_reran and completed_step_outputs_are_valid(command):
            skipped.append(command.name)
            _append_log(log, "SKIP", f"Skipping fingerprint-verified step: {command.name}")
            continue
        if resume or upstream_reran:
            _clean_command_outputs(command, config)
        _append_log(log, "RUN", f"Starting step: {command.name}", f"Step log: {command.log_file}")
        executor.run(command)
        executed.append(command.name)
        upstream_reran = True
        _append_log(log, "DONE", f"Completed step: {command.name}")
    return executed, skipped


def run_qc_assembly(
    config: QCAssemblyConfig,
    dry_run: bool = False,
    executor: Optional[CondaExecutor] = None,
    force: bool = False,
    resume: bool = False,
) -> List[CommandSpec]:
    """Run fastp and the selected assembler for every paired-end sample."""
    _validate_config(config)
    commands = build_qc_assembly_commands(config)
    manifest = prepare_output_directory(
        config, force=force, resume=resume, dry_run=dry_run
    )
    if dry_run:
        return commands

    log = workflow_log_path(config)
    if not resume:
        log.write_text("", encoding="utf-8")
    _append_log(
        log,
        "INFO",
        "MetaVirome qc_assembly workflow started.",
        f"Mode: {manifest['mode']}",
        f"Samples: {len(config.read_pairs)} ({', '.join(pair.sample_id for pair in config.read_pairs)})",
        f"Assembler: {config.assembler}",
        f"Environment: {config.environment}",
        f"Output directory: {config.output_dir}",
        f"Thread budget: total={config.threads}, concurrent samples={config.allocated_sample_jobs}, per-sample={config.per_sample_threads}, fastp/sample={config.fastp_threads}",
        f"fastp qualified Phred: {config.fastp_qualified_quality_phred}",
        f"fastp minimum read length: {config.fastp_length_required}",
        f"Canonical contig directory: {config.assembled_contigs_dir}",
    )
    for index, command in enumerate(commands, 1):
        _append_log(
            log,
            "PLAN",
            f"Step {index}/{len(commands)}: {command.name}",
            f"Command: {command.display_command()}",
            *(f"Expected output: {path}" for path in command.expected_outputs),
        )

    command_executor = executor or CondaExecutor()
    try:
        environment_exists = config.environment.is_dir()
        _append_log(
            log,
            "PREFLIGHT",
            f"qc_assembly Conda environment: {'OK' if environment_exists else 'MISSING'}",
            str(config.environment),
        )
        if not environment_exists:
            raise FileNotFoundError(
                f"Required Conda environment does not exist: {config.environment}"
            )
        for command in commands:
            command_executor.validate(command)
        _append_log(log, "PREFLIGHT", "All inputs, environment paths, and working directories passed validation.")

        sample_pipelines = [
            tuple(commands[index:index + 3])
            for index in range(0, len(commands), 3)
        ]
        with ThreadPoolExecutor(
            max_workers=config.allocated_sample_jobs,
            thread_name_prefix="metavirome-qc-assembly",
        ) as pool:
            future_to_sample = {
                pool.submit(
                    _run_sample_pipeline,
                    pipeline,
                    config=config,
                    executor=command_executor,
                    resume=resume,
                    log=log,
                ): pipeline[0].name.rsplit(": ", 1)[1]
                for pipeline in sample_pipelines
            }
            for future in as_completed(future_to_sample):
                sample_id = future_to_sample[future]
                executed, skipped = future.result()
                manifest["executed_steps"].extend(executed)
                manifest["skipped_steps"].extend(skipped)
                _append_log(log, "SAMPLE", f"Sample pipeline completed: {sample_id}")

        manifest.update(
            {
                "status": "completed",
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "detailed_log": str(log),
                "assembler": config.assembler,
                "contig_files": [
                    str(config.canonical_contigs(pair)) for pair in config.read_pairs
                ],
            }
        )
        _write_json(run_manifest_path(config), manifest)
        _append_log(
            log,
            "SUCCESS",
            "MetaVirome qc_assembly workflow completed successfully.",
            f"Assembled samples: {len(config.read_pairs)}",
            f"Contig directory: {config.assembled_contigs_dir}",
        )
    except Exception as error:
        manifest.update(
            {
                "status": "failed",
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "error_type": type(error).__name__,
                "error": str(error),
                "traceback": traceback.format_exc(),
                "detailed_log": str(log),
            }
        )
        _write_json(run_manifest_path(config), manifest)
        _append_log(
            log,
            "ERROR",
            "MetaVirome qc_assembly workflow failed.",
            f"Exception type: {type(error).__name__}",
            f"Exception message: {error}",
            "Inspect this workflow log, the current sample step log, and its .log.json record.",
            traceback.format_exc(),
        )
        raise
    return commands
