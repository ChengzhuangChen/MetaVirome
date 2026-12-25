"""Prepare verified MetaPop inputs and orchestrate vOTU diversity analysis."""

from dataclasses import dataclass, fields
from datetime import datetime, timezone
import csv
import json
from pathlib import Path
import re
import shutil
import traceback
from typing import Dict, List, Optional, Sequence, Tuple

from ..config import environment_path
from ..core.executor import CommandSpec, CondaExecutor, completed_step_outputs_are_valid
from ..core.provenance import file_fingerprint, provenance_record
from ..votus_mapping.workflow import ReadPair


RUN_MANIFEST_NAME = "votu_diversity_run.json"
FASTA_SUFFIXES = (".fa", ".fna", ".fasta")
ANALYSIS_MODES = ("full", "preprocess", "micro", "macro")
SNP_SCALES = ("local", "global", "both")

MAIN_RUN_VOTU_DIVERSITY_PROFILE = {
    "analysis_mode": "full",
    "id_min": 95.0,
    "min_alignment_length": 50,
    "min_coverage": 20,
    "min_depth": 10,
    "truncation": 10.0,
    "global_identity": False,
    "min_quality": 20,
    "min_observations": 2,
    "min_variant_percent": 1.0,
    "subsample_size": 10,
    "whole_genomes": False,
    "genome_detection_cutoff": 0,
    "minimum_bases_for_detection": 5000,
    "plot_all": False,
    "snp_scale": "local",
    "no_visualization": False,
}


@dataclass(frozen=True)
class VOTUDiversityConfig:
    """Configuration for a MetaPop vOTU diversity workflow."""

    input_votus: Path
    bam_files: Tuple[Path, ...]
    output_dir: Path
    conda_environment_root: Path
    read_pairs: Tuple[ReadPair, ...] = ()
    norm_file: Optional[Path] = None
    sample_file: Optional[Path] = None
    sample_regex: Optional[str] = None
    genes: Optional[Path] = None
    r_library: Optional[Path] = None
    threads: int = 8
    analysis_mode: str = "full"
    id_min: float = 95.0
    min_alignment_length: int = 50
    min_coverage: int = 20
    min_depth: int = 10
    truncation: float = 10.0
    global_identity: bool = False
    min_quality: int = 20
    min_observations: int = 2
    min_variant_percent: float = 1.0
    reference_sample: Optional[str] = None
    subsample_size: int = 10
    whole_genomes: bool = False
    genome_detection_cutoff: int = 0
    minimum_bases_for_detection: int = 5000
    plot_all: bool = False
    snp_scale: str = "local"
    no_visualization: bool = False

    @property
    def environment(self) -> Path:
        return environment_path(self.conda_environment_root, "Virome-metapop")

    @property
    def input_dir(self) -> Path:
        return self.output_dir / "metapop_inputs"

    @property
    def staged_bam_dir(self) -> Path:
        return self.input_dir / "bam"

    @property
    def staged_reference_dir(self) -> Path:
        return self.input_dir / "reference"

    @property
    def staged_reference(self) -> Path:
        return self.staged_reference_dir / "vOTUs.fasta"

    @property
    def staged_norm_file(self) -> Path:
        return self.input_dir / "metapop_norm_counts.tsv"

    @property
    def sample_table(self) -> Path:
        return self.input_dir / "samples.used.tsv"

    @property
    def input_manifest(self) -> Path:
        return self.input_dir / "inputs_manifest.json"

    @property
    def results_dir(self) -> Path:
        return self.output_dir / "metapop_results"

    @property
    def metapop_output_dir(self) -> Path:
        return self.results_dir / "MetaPop"

    @property
    def completion_marker(self) -> Path:
        return self.results_dir / "MetaVirome_MetaPop.completed.json"

    @property
    def requires_normalization(self) -> bool:
        return self.analysis_mode in ("full", "macro")

    @property
    def normalization_enabled(self) -> bool:
        return self.norm_file is not None or bool(self.read_pairs)


def bam_sample_id(path: Path) -> str:
    """Derive a stable sample ID from a BAM filename."""
    name = path.name
    if name.lower().endswith(".bam"):
        name = name[:-4]
    for suffix in (".sorted", ".sort"):
        if name.lower().endswith(suffix):
            name = name[: -len(suffix)]
            break
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name) is None:
        raise ValueError(f"BAM filename produces an unsupported sample ID: {path.name}")
    return name


def read_mapping_sample_table(
    mapping_dir: Path,
    bam_files: Sequence[Path],
) -> Tuple[ReadPair, ...]:
    """Recover original read paths from a MetaVirome mapping sample table."""
    root = mapping_dir.resolve()
    if root.name.lower() == "bam":
        root = root.parent
    table = root / "samples.tsv"
    if not table.is_file() or table.stat().st_size == 0:
        raise FileNotFoundError(
            "Automatic normalization requires the votus-mapping samples.tsv file: "
            f"{table}. Provide --norm-file or --input-reads instead."
        )
    wanted = {bam_sample_id(path): path.resolve() for path in bam_files}
    pairs: Dict[str, ReadPair] = {}
    with table.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        required = {"sample_id", "read1", "read2", "sorted_bam"}
        if reader.fieldnames is None or not required.issubset(reader.fieldnames):
            raise ValueError(f"Invalid votus-mapping samples table: {table}")
        for row in reader:
            sample_id = row["sample_id"].strip()
            if sample_id not in wanted:
                continue
            recorded_bam = Path(row["sorted_bam"]).expanduser().resolve()
            if recorded_bam != wanted[sample_id]:
                raise RuntimeError(
                    f"BAM path for sample {sample_id} does not match {table}: "
                    f"{recorded_bam} != {wanted[sample_id]}"
                )
            pairs[sample_id] = ReadPair(
                sample_id=sample_id,
                read1=Path(row["read1"]).expanduser().resolve(),
                read2=Path(row["read2"]).expanduser().resolve(),
            )
    missing = sorted(set(wanted) - set(pairs))
    if missing:
        raise ValueError(
            "The mapping sample table does not describe all selected BAM files: "
            + ", ".join(missing)
        )
    return tuple(pairs[name] for name in sorted(pairs, key=str.casefold))


def run_manifest_path(config: VOTUDiversityConfig) -> Path:
    return config.output_dir / RUN_MANIFEST_NAME


def workflow_log_path(config: VOTUDiversityConfig) -> Path:
    return config.output_dir / "logs" / "votu_diversity.log"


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


def _configuration_record(config: VOTUDiversityConfig) -> Dict[str, object]:
    record: Dict[str, object] = {}
    for item in fields(config):
        value = getattr(config, item.name)
        if item.name == "bam_files":
            record[item.name] = [str(path) for path in value]
        elif item.name == "read_pairs":
            record[item.name] = [
                {
                    "sample_id": pair.sample_id,
                    "read1": str(pair.read1),
                    "read2": str(pair.read2),
                }
                for pair in value
            ]
        else:
            record[item.name] = str(value) if isinstance(value, Path) else value
    record["input_votus_signature"] = file_fingerprint(config.input_votus)
    record["bam_signatures"] = {
        bam_sample_id(path): file_fingerprint(path, hash_content=False)
        for path in config.bam_files
    }
    record["read_signatures"] = {
        pair.sample_id: {
            "read1": file_fingerprint(pair.read1, hash_content=False),
            "read2": file_fingerprint(pair.read2, hash_content=False),
        }
        for pair in config.read_pairs
    }
    record["norm_signature"] = (
        file_fingerprint(config.norm_file) if config.norm_file is not None else None
    )
    record["sample_file_signature"] = (
        file_fingerprint(config.sample_file) if config.sample_file is not None else None
    )
    record["resource_fingerprints"] = provenance_record(
        environments={"metapop": config.environment}
    )
    return record


def _remove_managed_path(path: Path, root: Path) -> None:
    resolved_root = root.resolve()
    resolved_path = path.resolve()
    if resolved_path.parent != resolved_root:
        raise ValueError(f"Refusing to remove a path outside diversity output: {path}")
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def _validate_config(config: VOTUDiversityConfig) -> None:
    if not config.input_votus.is_file() or config.input_votus.stat().st_size == 0:
        raise FileNotFoundError(f"Input vOTU FASTA is missing or empty: {config.input_votus}")
    if config.input_votus.suffix.lower() not in FASTA_SUFFIXES:
        raise ValueError("Input vOTUs must use a .fa, .fna, or .fasta suffix")
    if not config.bam_files:
        raise ValueError("At least one BAM file is required for vOTU diversity analysis")
    sample_ids = []
    for bam in config.bam_files:
        if not bam.is_file() or bam.stat().st_size == 0:
            raise FileNotFoundError(f"BAM file is missing or empty: {bam}")
        sample_ids.append(bam_sample_id(bam))
    if len(sample_ids) != len(set(sample_ids)):
        raise ValueError("BAM filenames produce duplicate sample IDs")
    pair_ids = [pair.sample_id for pair in config.read_pairs]
    if len(pair_ids) != len(set(pair_ids)):
        raise ValueError("Read pairs contain duplicate sample IDs")
    unknown_pair_ids = sorted(set(pair_ids) - set(sample_ids))
    if unknown_pair_ids:
        raise ValueError(
            "Read pairs do not have matching BAM sample IDs: "
            + ", ".join(unknown_pair_ids)
        )
    for pair in config.read_pairs:
        for label, path in (("R1", pair.read1), ("R2", pair.read2)):
            if not path.is_file() or path.stat().st_size == 0:
                raise FileNotFoundError(
                    f"{pair.sample_id} {label} read file is missing or empty: {path}"
                )
    if config.requires_normalization and not config.normalization_enabled:
        raise ValueError(
            f"{config.analysis_mode} analysis requires --norm-file or paired reads. "
            "When reusing 05_votu_mapping, reads are recovered automatically from "
            "samples.tsv. Normalization is optional for micro and preprocess modes."
        )
    for label, path, kind in (
        ("normalization file", config.norm_file, "file"),
        ("sample file", config.sample_file, "file"),
        ("gene FASTA", config.genes, "file"),
        ("R library directory", config.r_library, "directory"),
    ):
        if path is None:
            continue
        valid = path.is_file() and path.stat().st_size > 0 if kind == "file" else path.is_dir()
        if not valid:
            raise FileNotFoundError(f"{label} is missing: {path}")
    if config.sample_regex is not None:
        try:
            re.compile(config.sample_regex)
        except re.error as error:
            raise ValueError(f"Invalid sample regular expression: {error}") from error
    selected_ids = set(sample_ids)
    if config.sample_file is not None:
        requested = set()
        with config.sample_file.open("r", encoding="utf-8-sig") as handle:
            for raw in handle:
                line = raw.strip()
                if line and not line.startswith("#"):
                    requested.add(line.split()[0])
        unknown = sorted(requested - selected_ids)
        if unknown:
            raise ValueError(
                "Sample file contains IDs without BAM files: " + ", ".join(unknown)
            )
        selected_ids &= requested
    if config.sample_regex is not None:
        pattern = re.compile(config.sample_regex)
        selected_ids = {sample for sample in selected_ids if pattern.search(sample)}
    if not selected_ids:
        raise ValueError("Sample selection retains no BAM files")
    if config.norm_file is None and config.read_pairs:
        missing_pairs = sorted(selected_ids - set(pair_ids))
        if missing_pairs:
            raise ValueError(
                "Paired reads are missing for normalization samples: "
                + ", ".join(missing_pairs)
            )
    if config.threads < 1:
        raise ValueError("threads must be positive")
    if config.analysis_mode not in ANALYSIS_MODES:
        raise ValueError("analysis_mode must be full, preprocess, micro, or macro")
    if not 0 <= config.id_min <= 100:
        raise ValueError("id_min must be between 0 and 100")
    if config.min_alignment_length < 1:
        raise ValueError("min_alignment_length must be positive")
    if not 0 <= config.min_coverage <= 100:
        raise ValueError("min_coverage must be between 0 and 100")
    if config.min_depth < 0:
        raise ValueError("min_depth cannot be negative")
    if not 0 <= config.truncation <= 49.9:
        raise ValueError("truncation must be between 0 and 49.9")
    if config.min_quality < 0 or config.min_observations < 1:
        raise ValueError("SNP quality must be non-negative and observations positive")
    if not 0 <= config.min_variant_percent <= 100:
        raise ValueError("min_variant_percent must be between 0 and 100")
    if config.subsample_size < 1:
        raise ValueError("subsample_size must be positive")
    if not 0 <= config.genome_detection_cutoff <= 100:
        raise ValueError("genome_detection_cutoff must be between 0 and 100")
    if config.minimum_bases_for_detection < 1:
        raise ValueError("minimum_bases_for_detection must be positive")
    if config.genome_detection_cutoff and config.minimum_bases_for_detection != 5000:
        raise ValueError(
            "Set either genome_detection_cutoff or a non-default "
            "minimum_bases_for_detection, not both"
        )
    if config.snp_scale not in SNP_SCALES:
        raise ValueError("snp_scale must be local, global, or both")
    if config.reference_sample is not None and config.reference_sample not in selected_ids:
        raise ValueError(
            "reference_sample must match a selected BAM sample ID: "
            + ", ".join(sorted(selected_ids))
        )


def required_resource_paths(config: VOTUDiversityConfig):
    """Return resources needed before the first MetaPop step."""
    return (("MetaPop Conda environment", config.environment, "directory"),)


def prepare_output_directory(
    config: VOTUDiversityConfig,
    *,
    force: bool,
    resume: bool,
    dry_run: bool,
) -> Dict[str, object]:
    if force and resume:
        raise ValueError("force and resume cannot be enabled together")
    root = config.output_dir
    manifest_path = run_manifest_path(config)
    managed = (config.input_dir, config.results_dir, root / "logs")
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
                "Cannot resume because an input, environment, sample selection, or "
                "MetaPop parameter changed; use --force or a new output directory."
            )
    elif previous and not force:
        raise FileExistsError(
            "The output directory already contains votus-diversity results; use "
            "--resume for an identical run or --force to restart."
        )
    if dry_run:
        return {"status": "dry-run", "configuration": configuration, "mode": "dry-run"}

    root.mkdir(parents=True, exist_ok=True)
    if force:
        from ..core.output_safety import validate_config_cleanup
        validate_config_cleanup(config, (*managed, manifest_path))
        resolved_root = root.resolve()
        if resolved_root in (Path(resolved_root.anchor).resolve(), Path.home().resolve()):
            raise ValueError(f"Refusing to force-clean unsafe output: {resolved_root}")
        protected = [config.input_votus.resolve(), *(path.resolve() for path in config.bam_files)]
        protected.extend(pair.read1.resolve() for pair in config.read_pairs)
        protected.extend(pair.read2.resolve() for pair in config.read_pairs)
        if config.norm_file is not None:
            protected.append(config.norm_file.resolve())
        for managed_path in managed:
            resolved_managed = managed_path.resolve()
            if any(path.is_relative_to(resolved_managed) for path in protected):
                raise ValueError(f"An input is inside a managed output path: {managed_path}")
        for path in managed:
            _remove_managed_path(path, root)
        if manifest_path.exists():
            manifest_path.unlink()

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


def build_votu_diversity_commands(config: VOTUDiversityConfig) -> List[CommandSpec]:
    """Build input-preparation and MetaPop command specifications."""
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    logs = config.output_dir / "logs"
    prepare_argv: List[str] = [
        "python", str(scripts / "prepare_metapop_inputs.py"),
        "--reference", str(config.input_votus),
        "--bam-files", *(str(path) for path in config.bam_files),
        "--bam-dir", str(config.staged_bam_dir),
        "--reference-dir", str(config.staged_reference_dir),
        "--norm-output", str(config.staged_norm_file),
        "--sample-output", str(config.sample_table),
        "--manifest", str(config.input_manifest),
        "--threads", str(config.threads),
    ]
    if config.norm_file is not None:
        prepare_argv.extend(("--norm-file", str(config.norm_file)))
    for pair in config.read_pairs:
        prepare_argv.extend(
            ("--read-pair", pair.sample_id, str(pair.read1), str(pair.read2))
        )
    if config.sample_file is not None:
        prepare_argv.extend(("--sample-file", str(config.sample_file)))
    if config.sample_regex is not None:
        prepare_argv.extend(("--sample-regex", config.sample_regex))
    if config.r_library is not None:
        prepare_argv.extend(("--r-library", str(config.r_library)))

    metapop_argv: List[str] = [
        "python", str(scripts / "run_metapop.py"),
        "--input-samples", str(config.staged_bam_dir),
        "--reference", str(config.staged_reference_dir),
        "--output", str(config.results_dir),
        "--completion-marker", str(config.completion_marker),
        "--threads", str(config.threads),
        "--analysis-mode", config.analysis_mode,
        "--id-min", str(config.id_min),
        "--min-len", str(config.min_alignment_length),
        "--min-cov", str(config.min_coverage),
        "--min-dep", str(config.min_depth),
        "--trunc", str(config.truncation),
        "--min-qual", str(config.min_quality),
        "--min-obs", str(config.min_observations),
        "--min-pct", str(config.min_variant_percent),
        "--subsample-size", str(config.subsample_size),
        "--genome-detection-cutoff", str(config.genome_detection_cutoff),
        "--minimum-bases-for-detection", str(config.minimum_bases_for_detection),
        "--snp-scale", config.snp_scale,
    ]
    if config.normalization_enabled:
        metapop_argv.extend(("--norm", str(config.staged_norm_file)))
    for enabled, flag in (
        (config.global_identity, "--global-identity"),
        (config.whole_genomes, "--whole-genomes"),
        (config.plot_all, "--plot-all"),
        (config.no_visualization, "--no-visualization"),
    ):
        if enabled:
            metapop_argv.append(flag)
    for option, value in (
        ("--genes", config.genes),
        ("--r-library", config.r_library),
        ("--reference-sample", config.reference_sample),
    ):
        if value is not None:
            metapop_argv.extend((option, str(value)))

    prepare_outputs = [
        config.staged_reference,
        config.sample_table,
        config.input_manifest,
    ]
    if config.normalization_enabled:
        prepare_outputs.append(config.staged_norm_file)

    return [
        CommandSpec(
            name="Prepare and validate MetaPop inputs",
            environment=config.environment,
            argv=tuple(prepare_argv),
            work_dir=config.output_dir,
            log_file=logs / "prepare_metapop_inputs.log",
            expected_outputs=tuple(prepare_outputs),
        ),
        CommandSpec(
            name="Run MetaPop vOTU diversity analysis",
            environment=config.environment,
            argv=tuple(metapop_argv),
            work_dir=config.output_dir,
            log_file=logs / "metapop.log",
            expected_outputs=(config.metapop_output_dir, config.completion_marker),
            hash_expected_output_contents=False,
        ),
    ]


def _input_stage_is_valid(config: VOTUDiversityConfig) -> bool:
    if not config.input_manifest.is_file():
        return False
    try:
        record = json.loads(config.input_manifest.read_text(encoding="utf-8"))
        selected = record["samples"]
    except (OSError, KeyError, TypeError, json.JSONDecodeError):
        return False
    staged_bams = sorted(config.staged_bam_dir.glob("*.bam"))
    reference_entries = (
        sorted(config.staged_reference_dir.iterdir())
        if config.staged_reference_dir.is_dir()
        else []
    )
    normalization_is_valid = (
        config.staged_norm_file.is_file()
        and config.staged_norm_file.stat().st_size > 0
        if config.normalization_enabled
        else not config.staged_norm_file.exists()
    )
    return (
        record.get("status") == "completed"
        and isinstance(selected, list)
        and len(selected) == len(staged_bams) > 0
        and all(path.is_file() and path.stat().st_size > 0 for path in staged_bams)
        and config.staged_reference.is_file()
        and reference_entries == [config.staged_reference]
        and normalization_is_valid
    )


def _metapop_result_is_valid(config: VOTUDiversityConfig) -> bool:
    if not config.completion_marker.is_file():
        return False
    try:
        record = json.loads(config.completion_marker.read_text(encoding="utf-8"))
    except (OSError, TypeError, json.JSONDecodeError):
        return False
    validation = record.get("output_validation")
    if not isinstance(validation, dict):
        return False
    preprocessing = validation.get("preprocessing_files")
    mode_required = validation.get("mode_required_files")
    visualizations = validation.get("visualization_files")
    if not all(isinstance(items, list) for items in (preprocessing, mode_required, visualizations)):
        return False
    preprocessing_paths = [Path(path) for path in preprocessing if isinstance(path, str)]
    mode_paths = [Path(path) for path in mode_required if isinstance(path, str)]
    visualization_paths = [Path(path) for path in visualizations if isinstance(path, str)]
    if len(preprocessing_paths) != len(preprocessing):
        return False
    if len(mode_paths) != len(mode_required) or len(visualization_paths) != len(visualizations):
        return False
    expected_preprocessing_names = {
        name
        for bam in config.bam_files
        for name in (
            f"{bam_sample_id(bam)}_breadth_and_depth.tsv",
            f"{bam_sample_id(bam)}_depth_per_pos.tsv",
        )
    }
    expected_mode_names = set()
    if config.analysis_mode in ("full", "micro"):
        expected_mode_names.update(
            {
                "global_contig_microdiversity.tsv",
                "local_contig_microdiversity.tsv",
            }
        )
    if config.analysis_mode in ("full", "macro"):
        expected_mode_names.update(
            {
                "raw_abundances_table.tsv",
                "normalized_abundances_table.tsv",
                "Alpha_diveristy_stats.tsv",
            }
        )
    visualization_expected = (
        not config.no_visualization and config.analysis_mode != "preprocess"
    )
    recorded_outputs_are_valid = (
        {path.name for path in preprocessing_paths} == expected_preprocessing_names
        and {path.name for path in mode_paths} == expected_mode_names
        and bool(visualization_paths) == visualization_expected
        and all(path.is_file() for path in preprocessing_paths)
        and any(
            path.stat().st_size > 0
            for path in preprocessing_paths
            if path.name.endswith("_breadth_and_depth.tsv")
        )
        and all(path.is_file() and path.stat().st_size > 0 for path in mode_paths)
        and all(path.is_file() and path.stat().st_size > 0 for path in visualization_paths)
    )
    return (
        record.get("status") == "completed"
        and record.get("analysis_mode") == config.analysis_mode
        and config.metapop_output_dir.is_dir()
        and recorded_outputs_are_valid
    )


def _step_is_valid(command: CommandSpec, config: VOTUDiversityConfig) -> bool:
    if not completed_step_outputs_are_valid(command):
        return False
    if command.name.startswith("Prepare"):
        return _input_stage_is_valid(config)
    return _metapop_result_is_valid(config)


def _clean_step(command: CommandSpec, config: VOTUDiversityConfig) -> None:
    target = config.input_dir if command.name.startswith("Prepare") else config.results_dir
    _remove_managed_path(target, config.output_dir)


def run_votu_diversity(
    config: VOTUDiversityConfig,
    dry_run: bool = False,
    executor: CondaExecutor = None,
    force: bool = False,
    resume: bool = False,
) -> List[CommandSpec]:
    """Run verified MetaPop input preparation and diversity analysis."""
    _validate_config(config)
    commands = build_votu_diversity_commands(config)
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
        "MetaVirome votus-diversity workflow started.",
        f"Mode: {manifest['mode']}",
        f"Input vOTUs: {config.input_votus}",
        f"BAM samples: {len(config.bam_files)} ({', '.join(bam_sample_id(path) for path in config.bam_files)})",
        "Normalization source: "
        + (
            str(config.norm_file)
            if config.norm_file
            else "paired FASTQ files"
            if config.read_pairs
            else "not required for this analysis mode"
        ),
        f"Output directory: {config.output_dir}",
        f"MetaPop environment: {config.environment}",
        f"Analysis mode: {config.analysis_mode}; threads: {config.threads}",
        f"Preprocessing: id_min={config.id_min}, min_len={config.min_alignment_length}, min_cov={config.min_coverage}, min_dep={config.min_depth}, trunc={config.truncation}",
        f"Variant calling: min_qual={config.min_quality}, min_obs={config.min_observations}, min_pct={config.min_variant_percent}",
        f"Macrodiversity detection: percent={config.genome_detection_cutoff}, minimum_bases={config.minimum_bases_for_detection}",
        f"Visualization: {'disabled' if config.no_visualization else 'enabled'}; SNP scale={config.snp_scale}",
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
        for label, path, kind in required_resource_paths(config):
            exists = path.is_dir() if kind == "directory" else path.is_file()
            _append_log(log, "PREFLIGHT", f"{label}: {'OK' if exists else 'MISSING'}", str(path))
            if not exists:
                raise FileNotFoundError(f"{label} is missing: {path}")
        for command in commands:
            command_executor.validate(command)
        _append_log(log, "PREFLIGHT", "All MetaPop resources and input paths passed validation.")

        for command in commands:
            if resume and not upstream_reran and _step_is_valid(command, config):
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
            _append_log(log, "DONE", f"Completed step: {command.name}")

        manifest.update(
            {
                "status": "completed",
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "detailed_log": str(log),
                "metapop_output": str(config.metapop_output_dir),
            }
        )
        _write_json(run_manifest_path(config), manifest)
        _append_log(
            log,
            "SUCCESS",
            "MetaVirome votus-diversity completed successfully.",
            f"MetaPop results: {config.metapop_output_dir}",
            f"Selected samples: {config.sample_table}",
            "Normalization table: "
            + (
                str(config.staged_norm_file)
                if config.normalization_enabled
                else "not used"
            ),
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
            "MetaVirome votus-diversity failed.",
            f"Exception type: {type(error).__name__}",
            f"Exception message: {error}",
            "Python traceback:",
            traceback.format_exc().rstrip(),
            "Inspect this workflow log and the latest step log files.",
        )
        raise
    return commands
