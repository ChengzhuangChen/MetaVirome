"""vRhyme viral genome binning orchestration."""

from dataclasses import dataclass, fields
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import traceback
from typing import Dict, List, Optional, Sequence, Tuple

from ..config import environment_path
from ..core.executor import CommandSpec, CondaExecutor, completed_step_outputs_are_valid
from ..core.provenance import file_fingerprint, provenance_record


RUN_MANIFEST_NAME = "virus_binning_run.json"
MANAGED_OUTPUT_NAMES = (
    "vrhyme_results",
    "logs",
    "vRhyme_best_bins.membership.tsv",
    "vRhyme_best_bins.summary.tsv",
    "vRhyme_best_bins_fasta",
    "vRhyme_binning_summary.tsv",
    "viral_genome_catalog.fasta",
    "viral_genome_catalog_checkv.fasta",
    "viral_genome_catalog_genomes",
    "viral_genome_catalog.membership.tsv",
    "viral_genome_catalog.summary.tsv",
)

MAIN_RUN_VIRUS_BINNING_PROFILE = {
    "min_scaffold_length": 2000,
    "read_identity": 0.97,
    "mask": 150,
    "outliers": 4.0,
    "bin_size": 2,
    "iterations": 20,
    "max_redundant_proteins": 5,
    "coverage_threshold": 0.80,
    "model": "hybrid",
    "max_gc": 0.20,
    "min_kmer": 0.60,
    "max_edges": None,
    "penalty_weight": 0.20,
    "penalty_number": 10,
    "refine_members": 4,
    "keep_circular": False,
    "prefix": "vRhyme_#__",
    "speed": False,
    "input_mode": "contigs",
    "catalog_linker_length": 10,
    "checkv_linker_length": 1500,
}


@dataclass(frozen=True)
class VirusBinningConfig:
    """Configuration for standalone vRhyme binning."""

    input_votus: Path
    output_dir: Path
    conda_environment_root: Path
    bam_files: Tuple[Path, ...] = ()
    coverage_table: Optional[Path] = None
    threads: int = 8
    proteins: Optional[Path] = None
    genes: Optional[Path] = None
    min_scaffold_length: int = 2000
    read_identity: float = 0.97
    mask: int = 150
    outliers: float = 4.0
    bin_size: int = 2
    iterations: int = 20
    max_redundant_proteins: int = 50
    coverage_threshold: float = 0.80
    model: str = "hybrid"
    max_gc: float = 0.20
    min_kmer: float = 0.60
    max_edges: Optional[int] = None
    penalty_weight: float = 0.20
    penalty_number: int = 10
    refine_members: int = 4
    keep_circular: bool = False
    prefix: str = "vRhyme_#__"
    speed: bool = False
    input_mode: str = "contigs"
    catalog_linker_length: int = 10
    checkv_linker_length: int = 1500

    @property
    def environment(self) -> Path:
        return environment_path(self.conda_environment_root, "Virome-vRhyme")

    @property
    def raw_output_dir(self) -> Path:
        return self.output_dir / "vrhyme_results"

    @property
    def raw_completion_marker(self) -> Path:
        return self.raw_output_dir / "MetaVirome_vRhyme.completed.json"

    @property
    def canonical_membership(self) -> Path:
        return self.output_dir / "vRhyme_best_bins.membership.tsv"

    @property
    def canonical_summary(self) -> Path:
        return self.output_dir / "vRhyme_best_bins.summary.tsv"

    @property
    def canonical_bins_dir(self) -> Path:
        return self.output_dir / "vRhyme_best_bins_fasta"

    @property
    def workflow_summary(self) -> Path:
        return self.output_dir / "vRhyme_binning_summary.tsv"

    @property
    def viral_genome_catalog(self) -> Path:
        return self.output_dir / "viral_genome_catalog.fasta"

    @property
    def checkv_linked_catalog(self) -> Path:
        return self.output_dir / "viral_genome_catalog_checkv.fasta"

    @property
    def per_genome_catalog_dir(self) -> Path:
        return self.output_dir / "viral_genome_catalog_genomes"

    @property
    def catalog_membership(self) -> Path:
        return self.output_dir / "viral_genome_catalog.membership.tsv"

    @property
    def catalog_summary(self) -> Path:
        return self.output_dir / "viral_genome_catalog.summary.tsv"


def discover_bam_files(value: Path) -> Tuple[Path, ...]:
    """Resolve one BAM file or all top-level BAM files in a directory."""
    path = value.resolve()
    if path.is_file():
        candidates = [path]
    elif path.is_dir():
        candidates = sorted(
            (item.resolve() for item in path.iterdir() if item.is_file() and item.suffix.lower() == ".bam"),
            key=lambda item: item.name.lower(),
        )
    else:
        raise FileNotFoundError(f"BAM input does not exist: {path}")
    if not candidates:
        raise ValueError(f"No top-level .bam files were found: {path}")
    empty = [item for item in candidates if item.stat().st_size == 0]
    if empty:
        raise ValueError("Empty BAM files: " + ", ".join(str(item) for item in empty))
    duplicates = len({str(item).casefold() for item in candidates}) != len(candidates)
    if duplicates:
        raise ValueError("Duplicate BAM paths are not allowed")
    return tuple(candidates)


def parse_bam_inputs(values: Sequence[Path]) -> Tuple[Path, ...]:
    resolved: List[Path] = []
    for value in values:
        resolved.extend(discover_bam_files(value))
    unique: List[Path] = []
    seen = set()
    for item in resolved:
        key = str(item).casefold()
        if key not in seen:
            unique.append(item)
            seen.add(key)
    return tuple(unique)


def discover_votu_mapping_bams(
    input_votus: Path,
    output_dir: Path,
    mapping_dir: Optional[Path] = None,
) -> Tuple[Path, ...]:
    """Find BAM files previously generated by MetaVirome votus-mapping."""
    def validate_mapping_provenance(bam_directory: Path) -> None:
        manifest = bam_directory.parent / "votus_mapping_run.json"
        if not manifest.is_file() or manifest.stat().st_size == 0:
            raise FileNotFoundError(
                "Automatic votus-mapping BAM reuse requires votus_mapping_run.json: "
                f"{manifest}. Use --bam-input to accept independently managed BAM files."
            )
        try:
            record = json.loads(manifest.read_text(encoding="utf-8"))
            saved = record["configuration"]["input_votus_signature"]
        except (OSError, KeyError, TypeError, json.JSONDecodeError) as error:
            raise RuntimeError(f"Invalid votus-mapping run manifest: {manifest}") from error
        if not isinstance(record, dict) or not isinstance(saved, dict):
            raise RuntimeError(f"Invalid votus-mapping run manifest: {manifest}")
        if record.get("status") != "completed":
            raise RuntimeError(f"votus-mapping run is not completed: {manifest}")
        current = file_fingerprint(input_votus)
        if (
            saved.get("sha256") != current.get("sha256")
            or saved.get("size_bytes") != current.get("size_bytes")
        ):
            raise RuntimeError(
                "The discovered votus-mapping BAM files were generated from a different "
                f"vOTU FASTA: {bam_directory}"
            )

    def validated_mapping_bams(bam_directory: Path) -> Tuple[Path, ...]:
        validate_mapping_provenance(bam_directory)
        bams = discover_bam_files(bam_directory)
        missing_indexes = [Path(f"{bam}.bai") for bam in bams if not Path(f"{bam}.bai").is_file()]
        if missing_indexes:
            raise FileNotFoundError(
                "Automatically reused votus-mapping BAM files require their BAI indexes: "
                + ", ".join(str(path) for path in missing_indexes)
            )
        return bams

    if mapping_dir is not None:
        root = mapping_dir.resolve()
        candidate = root if root.name.lower() == "bam" else root / "bam"
        if not candidate.is_dir():
            raise FileNotFoundError(
                "The specified votus-mapping location does not contain a bam directory: "
                f"{root}"
            )
        return validated_mapping_bams(candidate)

    resolved_input = input_votus.resolve()
    resolved_output = output_dir.resolve()
    candidates = (
        resolved_output.parent / "05_votu_mapping" / "bam",
        resolved_input.parent.parent / "05_votu_mapping" / "bam",
        resolved_input.parent / "05_votu_mapping" / "bam",
    )
    existing = []
    seen = set()
    for candidate in candidates:
        key = str(candidate).casefold()
        if key not in seen and candidate.is_dir():
            existing.append(candidate)
            seen.add(key)
    if not existing:
        raise FileNotFoundError(
            "No MetaVirome votus-mapping BAM directory was found automatically. Searched: "
            + ", ".join(str(candidate) for candidate in candidates)
            + ". Provide --votu-mapping-dir or explicit BAM files with --bam-input."
        )
    if len(existing) > 1:
        raise RuntimeError(
            "Multiple votus-mapping BAM directories were found; use --votu-mapping-dir "
            "to select one explicitly: "
            + ", ".join(str(candidate) for candidate in existing)
        )
    return validated_mapping_bams(existing[0])


def run_manifest_path(config: VirusBinningConfig) -> Path:
    return config.output_dir / RUN_MANIFEST_NAME


def workflow_log_path(config: VirusBinningConfig) -> Path:
    return config.output_dir / "logs" / "virus_binning.log"


def _append_log(path: Path, level: str, message: str, *details: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).isoformat()
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"[{timestamp}] [{level}] {message}\n")
        for detail in details:
            for line in str(detail).splitlines() or [""]:
                handle.write(f"    {line}\n")


def _configuration_record(config: VirusBinningConfig) -> Dict[str, object]:
    record: Dict[str, object] = {}
    for item in fields(config):
        value = getattr(config, item.name)
        if item.name == "bam_files":
            record[item.name] = [str(path) for path in value]
        else:
            record[item.name] = str(value) if isinstance(value, Path) else value
    record["input_votus_signature"] = file_fingerprint(config.input_votus)
    record["bam_signatures"] = {
        str(path): file_fingerprint(path, hash_content=False) for path in config.bam_files
    }
    record["coverage_signature"] = (
        file_fingerprint(config.coverage_table)
        if config.coverage_table is not None
        else None
    )
    record["protein_signature"] = (
        file_fingerprint(config.proteins) if config.proteins is not None else None
    )
    record["gene_signature"] = (
        file_fingerprint(config.genes) if config.genes is not None else None
    )
    record["resource_fingerprints"] = provenance_record(
        environments={"vRhyme": config.environment}
    )
    return record


def _write_json(path: Path, content: Dict[str, object]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _remove_managed_path(path: Path, root: Path) -> None:
    if path.parent.resolve() != root.resolve():
        raise ValueError(f"Refusing to remove path outside virus-binning output: {path}")
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def prepare_output_directory(
    config: VirusBinningConfig,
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
    previous = manifest_path.exists() or any(path.exists() or path.is_symlink() for path in managed)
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
                "Cannot resume because an input, environment, or vRhyme parameter changed; "
                "use --force or a new output directory."
            )
    elif previous and not force:
        raise FileExistsError(
            "The output directory already contains virus-binning results; use "
            "--resume for an identical run or --force to restart."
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
        protected = [config.input_votus.resolve(), *(path.resolve() for path in config.bam_files)]
        for optional in (config.coverage_table, config.proteins, config.genes):
            if optional is not None:
                protected.append(optional.resolve())
        for path in managed:
            resolved = path.resolve()
            if any(item.is_relative_to(resolved) for item in protected):
                raise ValueError(f"An input is inside a managed virus-binning path: {resolved}")
        for path in managed:
            _remove_managed_path(path, root)
        if manifest_path.exists() or manifest_path.is_symlink():
            _remove_managed_path(manifest_path, root)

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


def build_virus_binning_commands(config: VirusBinningConfig) -> List[CommandSpec]:
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    logs = config.output_dir / "logs"
    run_argv: List[str] = [
        "python",
        str(scripts / "run_vrhyme.py"),
        "--input-votus",
        str(config.input_votus),
        "--output-dir",
        str(config.raw_output_dir),
        "--threads",
        str(config.threads),
        "--min-scaffold-length",
        str(config.min_scaffold_length),
        "--read-identity",
        str(config.read_identity),
        "--mask",
        str(config.mask),
        "--outliers",
        str(config.outliers),
        "--bin-size",
        str(config.bin_size),
        "--iterations",
        str(config.iterations),
        "--max-redundant-proteins",
        str(config.max_redundant_proteins),
        "--coverage-threshold",
        str(config.coverage_threshold),
        "--model",
        config.model,
        "--max-gc",
        str(config.max_gc),
        "--min-kmer",
        str(config.min_kmer),
        "--penalty-weight",
        str(config.penalty_weight),
        "--penalty-number",
        str(config.penalty_number),
        "--refine-members",
        str(config.refine_members),
        "--prefix",
        config.prefix,
    ]
    if config.coverage_table is not None:
        run_argv.extend(("--coverage-table", str(config.coverage_table)))
    else:
        run_argv.extend(("--bam-files", *(str(path) for path in config.bam_files)))
    for option, value in (
        ("--proteins", config.proteins),
        ("--genes", config.genes),
        ("--max-edges", config.max_edges),
    ):
        if value is not None:
            run_argv.extend((option, str(value)))
    if config.keep_circular:
        run_argv.append("--keep-circular")
    if config.speed:
        run_argv.append("--speed")

    publish_argv = (
        "python",
        str(scripts / "finalize_vrhyme_outputs.py"),
        "--raw-output",
        str(config.raw_output_dir),
        "--membership",
        str(config.canonical_membership),
        "--summary",
        str(config.canonical_summary),
        "--bins-dir",
        str(config.canonical_bins_dir),
        "--workflow-summary",
        str(config.workflow_summary),
    )
    commands = [
        CommandSpec(
            name="Run vRhyme viral binning",
            environment=config.environment,
            argv=tuple(run_argv),
            work_dir=config.output_dir,
            log_file=logs / "vrhyme.log",
            expected_outputs=(config.raw_output_dir, config.raw_completion_marker),
            hash_expected_output_contents=True,
        ),
        CommandSpec(
            name="Publish canonical vRhyme outputs",
            environment=config.environment,
            argv=publish_argv,
            work_dir=config.output_dir,
            log_file=logs / "publish_vrhyme.log",
            expected_outputs=(
                config.canonical_membership,
                config.canonical_summary,
                config.canonical_bins_dir,
                config.workflow_summary,
            ),
            hash_expected_output_contents=True,
        ),
    ]
    if config.input_mode == "contigs":
        commands.append(
            CommandSpec(
                name="Build binned and unbinned viral genome catalog",
                environment=config.environment,
                argv=(
                    "python", str(scripts / "build_viral_genome_catalog.py"),
                    "--input-fasta", str(config.input_votus),
                    "--bins-dir", str(config.canonical_bins_dir),
                    "--prefix-template", config.prefix,
                    "--linker-length", str(config.catalog_linker_length),
                    "--checkv-linker-length", str(config.checkv_linker_length),
                    "--output-fasta", str(config.viral_genome_catalog),
                    "--checkv-output-fasta", str(config.checkv_linked_catalog),
                    "--output-genomes-dir", str(config.per_genome_catalog_dir),
                    "--output-membership", str(config.catalog_membership),
                    "--summary", str(config.catalog_summary),
                ),
                work_dir=config.output_dir,
                log_file=logs / "build_viral_genome_catalog.log",
                expected_outputs=(
                    config.viral_genome_catalog,
                    config.checkv_linked_catalog,
                    config.per_genome_catalog_dir,
                    config.catalog_membership,
                    config.catalog_summary,
                ),
            )
        )
    return commands


def _validate_file(path: Path, label: str, suffixes: Tuple[str, ...] = ()) -> None:
    if not path.is_file() or path.stat().st_size == 0:
        raise FileNotFoundError(f"{label} is missing or empty: {path}")
    if suffixes and path.suffix.lower() not in suffixes:
        raise ValueError(f"{label} must use one of these suffixes: {', '.join(suffixes)}")


def _validate_config(config: VirusBinningConfig, *, allow_missing_bams: bool = False) -> None:
    _validate_file(config.input_votus, "Input viral FASTA", (".fa", ".fna", ".fasta"))
    sequence_lengths = {}
    seen_identifiers = set()
    current_identifier = None
    current_length = 0
    with config.input_votus.open(encoding="utf-8") as handle:
        for line_number, raw in enumerate(handle, 1):
            line = raw.strip()
            if not line:
                continue
            if line.startswith(">"):
                if current_identifier is not None:
                    if current_length == 0:
                        raise ValueError(f"Empty FASTA sequence: {current_identifier}")
                    sequence_lengths[current_identifier] = current_length
                identifier = line[1:].strip().split(maxsplit=1)[0] if line[1:].strip() else ""
                if not identifier:
                    raise ValueError(f"Empty FASTA identifier at line {line_number}")
                if "|" in identifier or "," in identifier:
                    raise ValueError(
                        "vRhyme input identifiers cannot contain '|' or ',': "
                        f"{identifier}"
                    )
                if identifier in seen_identifiers:
                    raise ValueError(f"Duplicate FASTA identifier: {identifier}")
                seen_identifiers.add(identifier)
                current_identifier = identifier
                current_length = 0
            else:
                if current_identifier is None:
                    raise ValueError(f"Sequence data before the first FASTA header at line {line_number}")
                current_length += len(line)
    if current_identifier is not None:
        if current_length == 0:
            raise ValueError(f"Empty FASTA sequence: {current_identifier}")
        sequence_lengths[current_identifier] = current_length
    if not sequence_lengths:
        raise ValueError("Input viral FASTA contains no sequence records")
    if bool(config.bam_files) == (config.coverage_table is not None):
        raise ValueError("Provide exactly one coverage source: BAM files or a coverage table")
    for bam in config.bam_files:
        if allow_missing_bams and not bam.exists():
            if bam.suffix.lower() != ".bam":
                raise ValueError(f"Planned BAM file must use the .bam suffix: {bam}")
        else:
            _validate_file(bam, "BAM file", (".bam",))
    if config.coverage_table is not None:
        _validate_file(config.coverage_table, "Coverage table")
    if (config.proteins is None) != (config.genes is None):
        raise ValueError("Precomputed proteins and genes must be provided together")
    if config.proteins is not None:
        _validate_file(config.proteins, "Protein FASTA")
        _validate_file(config.genes, "Gene FASTA")
    if config.threads < 1:
        raise ValueError("threads must be positive")
    if config.input_mode not in ("contigs", "votus"):
        raise ValueError("input_mode must be contigs or votus")
    if config.catalog_linker_length < 1:
        raise ValueError("catalog_linker_length must be positive")
    if config.checkv_linker_length < 1:
        raise ValueError("checkv_linker_length must be positive")
    if config.min_scaffold_length < 2000:
        raise ValueError("min_scaffold_length cannot be below the vRhyme minimum of 2000 bp")
    if not 0 <= config.read_identity <= 1:
        raise ValueError("read_identity must be between 0 and 1")
    if config.mask < 0:
        raise ValueError("mask cannot be negative")
    if config.outliers < 0:
        raise ValueError("outliers cannot be negative")
    if config.bin_size < 2:
        raise ValueError("bin_size must be at least 2")
    if not 10 <= config.iterations <= 20:
        raise ValueError("iterations must be between 10 and 20")
    if config.max_redundant_proteins < 0:
        raise ValueError("max_redundant_proteins cannot be negative")
    for name, value in (
        ("coverage_threshold", config.coverage_threshold),
        ("max_gc", config.max_gc),
        ("min_kmer", config.min_kmer),
        ("penalty_weight", config.penalty_weight),
    ):
        if not 0 <= value <= 1:
            raise ValueError(f"{name} must be between 0 and 1")
    if config.model not in ("hybrid", "ET", "NN"):
        raise ValueError("model must be hybrid, ET, or NN")
    if config.max_edges is not None and config.max_edges < 1:
        raise ValueError("max_edges must be positive")
    if config.penalty_number < 0:
        raise ValueError("penalty_number cannot be negative")
    if config.refine_members < 2:
        raise ValueError("refine_members must be at least 2")
    if config.prefix.count("#") != 1:
        raise ValueError("prefix must contain exactly one # bin-number placeholder")
    if any(character.isspace() for character in config.prefix):
        raise ValueError("prefix cannot contain whitespace")


def required_resource_paths(config: VirusBinningConfig):
    return (("vRhyme Conda environment", config.environment, "directory"),)


def _raw_outputs_are_valid(config: VirusBinningConfig) -> bool:
    marker = config.raw_completion_marker
    if not marker.is_file() or marker.stat().st_size == 0:
        return False
    try:
        record = json.loads(marker.read_text(encoding="utf-8"))
        if record.get("status") != "completed":
            return False
        for key in ("membership", "summary"):
            item = record.get(key)
            if not isinstance(item, dict):
                return False
            path = config.raw_output_dir / str(item.get("path", ""))
            if not path.is_file() or path.stat().st_size != item.get("size"):
                return False
        bins_dir = config.raw_output_dir / "vRhyme_best_bins_fasta"
        listed_bins = record.get("bin_fastas")
        if not bins_dir.is_dir() or not isinstance(listed_bins, list):
            return False
        current_bins = {
            item.name: item.stat().st_size
            for item in bins_dir.iterdir()
            if item.is_file() and item.suffix.lower() in (".fa", ".fna", ".fasta")
        }
        expected_bins = {
            str(item["path"]): item["size"]
            for item in listed_bins
            if isinstance(item, dict) and "path" in item and "size" in item
        }
        return current_bins == expected_bins
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        return False


def _canonical_outputs_are_valid(config: VirusBinningConfig) -> bool:
    for path in (config.canonical_membership, config.canonical_summary, config.workflow_summary):
        if not path.is_file() or path.stat().st_size == 0:
            return False
    if not config.canonical_bins_dir.is_dir():
        return False
    try:
        summary_values = {}
        for line in config.workflow_summary.read_text(encoding="utf-8").splitlines()[1:]:
            key, value = line.split("\t", 1)
            summary_values[key] = value
        expected_count = int(summary_values["bin_fasta_files"])
        current_count = sum(
            1
            for item in config.canonical_bins_dir.iterdir()
            if item.is_file() and item.suffix.lower() in (".fa", ".fna", ".fasta")
        )
        return current_count == expected_count
    except (OSError, ValueError, KeyError):
        return False


def _step_outputs_are_valid(command: CommandSpec, config: VirusBinningConfig) -> bool:
    if not completed_step_outputs_are_valid(command):
        return False
    if command.name == "Run vRhyme viral binning":
        return _raw_outputs_are_valid(config)
    if command.name == "Publish canonical vRhyme outputs":
        return _canonical_outputs_are_valid(config)
    if command.name == "Build binned and unbinned viral genome catalog":
        files = command.expected_outputs[:2] + command.expected_outputs[3:]
        directory = command.expected_outputs[2]
        return (
            all(path.is_file() and path.stat().st_size > 0 for path in files)
            and directory.is_dir()
            and any(path.is_file() and path.stat().st_size > 0 for path in directory.iterdir())
        )
    return False


def _clean_step(command: CommandSpec, config: VirusBinningConfig) -> None:
    if command.name == "Run vRhyme viral binning":
        paths = (config.raw_output_dir,)
    elif command.name == "Publish canonical vRhyme outputs":
        paths = (
            config.canonical_membership,
            config.canonical_summary,
            config.canonical_bins_dir,
            config.workflow_summary,
        )
    elif command.name == "Build binned and unbinned viral genome catalog":
        paths = (
            config.viral_genome_catalog,
            config.checkv_linked_catalog,
            config.per_genome_catalog_dir,
            config.catalog_membership,
            config.catalog_summary,
        )
    else:
        raise ValueError(f"No managed output mapping exists for step: {command.name}")
    for path in paths:
        _remove_managed_path(path, config.output_dir)


def run_virus_binning(
    config: VirusBinningConfig,
    dry_run: bool = False,
    executor: CondaExecutor = None,
    force: bool = False,
    resume: bool = False,
    allow_missing_bams_in_dry_run: bool = False,
) -> List[CommandSpec]:
    """Run vRhyme and publish stable MetaVirome outputs."""
    _validate_config(
        config,
        allow_missing_bams=dry_run and allow_missing_bams_in_dry_run,
    )
    commands = build_virus_binning_commands(config)
    if dry_run and allow_missing_bams_in_dry_run:
        return commands
    manifest = prepare_output_directory(config, force=force, resume=resume, dry_run=dry_run)
    if dry_run:
        return commands

    log = workflow_log_path(config)
    if not resume:
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("", encoding="utf-8")
    _append_log(
        log,
        "INFO",
        "MetaVirome virus-binning workflow started.",
        f"Mode: {manifest['mode']}",
        f"Input viral sequences: {config.input_votus}",
        f"Input mode: {config.input_mode}",
        f"Coverage source: {'coverage table ' + str(config.coverage_table) if config.coverage_table else str(len(config.bam_files)) + ' BAM file(s)'}",
        f"Output directory: {config.output_dir}",
        f"vRhyme environment: {config.environment}",
        f"Threads: {config.threads}; iterations: {config.iterations}",
        f"Minimum scaffold length: {config.min_scaffold_length}",
        f"Maximum redundant proteins: {config.max_redundant_proteins}",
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
        if not config.environment.is_dir():
            raise FileNotFoundError(f"vRhyme Conda environment is missing: {config.environment}")
        for command in commands:
            command_executor.validate(command)
        _append_log(log, "PREFLIGHT", "The vRhyme environment and all inputs passed validation.")

        for command in commands:
            if resume and not upstream_reran and _step_outputs_are_valid(command, config):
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
            }
        )
        _write_json(run_manifest_path(config), manifest)
        _append_log(
            log,
            "SUCCESS",
            "MetaVirome virus-binning completed successfully.",
            f"Canonical membership: {config.canonical_membership}",
            f"Canonical summary: {config.canonical_summary}",
            f"Canonical bins: {config.canonical_bins_dir}",
            *(
                (
                    f"Analysis genome catalog: {config.viral_genome_catalog}",
                    f"CheckV-linked genome catalog: {config.checkv_linked_catalog}",
                    f"Per-genome FASTA directory: {config.per_genome_catalog_dir}",
                )
                if config.input_mode == "contigs"
                else ()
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
            "MetaVirome virus-binning failed.",
            f"Exception type: {type(error).__name__}",
            f"Exception message: {error}",
            "Python traceback:",
            traceback.format_exc().rstrip(),
            "Inspect this workflow log and the most recent step .log/.log.json files.",
        )
        raise
    return commands
