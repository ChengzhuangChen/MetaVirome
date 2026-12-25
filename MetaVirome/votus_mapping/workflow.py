"""Bowtie2/samtools mapping and CoverM abundance orchestration."""

from dataclasses import dataclass, fields
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import json
from pathlib import Path
import re
import shutil
import traceback
from typing import Dict, List, Optional, Sequence, Tuple, Union

from ..config import environment_path
from ..core.executor import (
    CommandSpec,
    CondaExecutor,
    completed_step_outputs_are_valid,
)
from ..core.provenance import file_fingerprint, provenance_record


RUN_MANIFEST_NAME = "votus_mapping_run.json"
READ_SUFFIXES = (".fastq", ".fastq.gz", ".fq", ".fq.gz")
SAMPLE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
SORT_MEMORY_PATTERN = re.compile(r"^[1-9][0-9]*(?:[KMG]?)$", re.IGNORECASE)
COVERM_METHODS = {
    "mean",
    "trimmed_mean",
    "coverage_histogram",
    "covered_fraction",
    "covered_bases",
    "variance",
    "length",
    "count",
    "metabat",
    "reads_per_base",
    "anir",
    "rpkm",
    "tpm",
}
MANAGED_OUTPUT_NAMES = (
    "bowtie2_index",
    "bam",
    "flagstat",
    "logs",
    "samples.tsv",
    "vOTU_abundance_rpkm_tpm.tsv",
)

MAIN_RUN_VOTUS_MAPPING_PROFILE = {
    "bowtie2_preset": "very-sensitive",
    "bowtie2_local": False,
    "bowtie2_no_mixed": False,
    "bowtie2_no_discordant": False,
    "bowtie2_min_insert": None,
    "bowtie2_max_insert": None,
    "bowtie2_k": None,
    "bowtie2_seed": None,
    "bowtie2_no_unal": False,
    "bowtie2_orientation": "fr",
    "bowtie2_dovetail": False,
    "bowtie2_no_contain": False,
    "bowtie2_no_overlap": False,
    "bowtie2_score_min": None,
    "bowtie2_trim5": 0,
    "bowtie2_trim3": 0,
    "bowtie2_index_offrate": None,
    "sort_memory": "4G",
    "sort_compression_level": None,
    "sample_jobs": None,
    "coverm_methods": "rpkm,tpm",
    "coverm_min_read_aligned_length": None,
    "coverm_min_mapq": None,
    "coverm_min_read_percent_identity": None,
    "coverm_min_read_aligned_percent": None,
    "coverm_min_read_aligned_length_pair": None,
    "coverm_min_read_percent_identity_pair": None,
    "coverm_min_read_aligned_percent_pair": None,
    "coverm_proper_pairs_only": False,
    "coverm_exclude_supplementary": False,
    "coverm_include_secondary": False,
    "coverm_min_covered_fraction": None,
    "coverm_contig_end_exclusion": None,
    "coverm_output_format": "dense",
    "coverm_no_zeros": False,
}


@dataclass(frozen=True)
class ReadPair:
    """One named paired-end metagenomic read set."""

    sample_id: str
    read1: Path
    read2: Path


@dataclass(frozen=True)
class VOTUSMappingConfig:
    """Configuration for standalone paired-end mapping to vOTUs."""

    input_votus: Path
    read_pairs: Tuple[ReadPair, ...]
    output_dir: Path
    conda_environment_root: Path
    threads: int = 8
    bowtie2_threads: Optional[int] = None
    samtools_threads: Optional[int] = None
    sample_jobs: Optional[int] = None
    sort_memory: str = "4G"
    sort_compression_level: Optional[int] = None
    bowtie2_preset: str = "very-sensitive"
    bowtie2_local: bool = False
    bowtie2_no_mixed: bool = False
    bowtie2_no_discordant: bool = False
    bowtie2_min_insert: Optional[int] = None
    bowtie2_max_insert: Optional[int] = None
    bowtie2_k: Optional[int] = None
    bowtie2_seed: Optional[int] = None
    bowtie2_no_unal: bool = False
    bowtie2_orientation: str = "fr"
    bowtie2_dovetail: bool = False
    bowtie2_no_contain: bool = False
    bowtie2_no_overlap: bool = False
    bowtie2_score_min: Optional[str] = None
    bowtie2_trim5: int = 0
    bowtie2_trim3: int = 0
    bowtie2_index_offrate: Optional[int] = None
    coverm_methods: str = "rpkm,tpm"
    coverm_min_read_aligned_length: Optional[int] = None
    coverm_min_mapq: Optional[int] = None
    coverm_min_read_percent_identity: Optional[float] = None
    coverm_min_read_aligned_percent: Optional[float] = None
    coverm_min_read_aligned_length_pair: Optional[int] = None
    coverm_min_read_percent_identity_pair: Optional[float] = None
    coverm_min_read_aligned_percent_pair: Optional[float] = None
    coverm_trim_min: Optional[float] = None
    coverm_trim_max: Optional[float] = None
    coverm_proper_pairs_only: bool = False
    coverm_exclude_supplementary: bool = False
    coverm_include_secondary: bool = False
    coverm_min_covered_fraction: Optional[float] = None
    coverm_contig_end_exclusion: Optional[int] = None
    coverm_output_format: str = "dense"
    coverm_no_zeros: bool = False
    output_label: str = "vOTU"
    calculate_abundance: bool = True

    @property
    def environment(self) -> Path:
        return environment_path(self.conda_environment_root, "Virome-mapping")

    @property
    def index_dir(self) -> Path:
        return self.output_dir / "bowtie2_index"

    @property
    def index_prefix(self) -> Path:
        return self.index_dir / self.output_label

    @property
    def index_manifest(self) -> Path:
        return self.index_dir / "index_manifest.json"

    @property
    def bam_dir(self) -> Path:
        return self.output_dir / "bam"

    @property
    def methods(self) -> Tuple[str, ...]:
        return normalize_coverm_methods(self.coverm_methods)

    @property
    def abundance_table(self) -> Path:
        suffix = "_".join(self.methods)
        return self.output_dir / f"{self.output_label}_abundance_{suffix}.tsv"

    @property
    def allocated_samtools_threads(self) -> int:
        if self.samtools_threads is not None:
            return self.samtools_threads
        if self.bowtie2_threads is not None:
            return max(0, self.per_sample_thread_budget - self.bowtie2_threads)
        if self.per_sample_thread_budget == 1:
            return 0
        return max(1, min(4, self.per_sample_thread_budget // 5))

    @property
    def allocated_bowtie2_threads(self) -> int:
        if self.bowtie2_threads is not None:
            return self.bowtie2_threads
        if self.samtools_threads is not None:
            return max(1, self.per_sample_thread_budget - self.samtools_threads)
        return max(1, self.per_sample_thread_budget - self.allocated_samtools_threads)

    @property
    def allocated_sample_jobs(self) -> int:
        if self.sample_jobs is not None:
            return min(self.sample_jobs, len(self.read_pairs), self.threads)
        jobs_allowed_by_threads = max(1, self.threads // 4)
        return min(len(self.read_pairs), 4, jobs_allowed_by_threads)

    @property
    def per_sample_thread_budget(self) -> int:
        return max(1, self.threads // self.allocated_sample_jobs)


def _strip_read_suffix(name: str) -> str:
    lowered = name.lower()
    for suffix in sorted(READ_SUFFIXES, key=len, reverse=True):
        if lowered.endswith(suffix):
            return name[: -len(suffix)]
    raise ValueError(f"Unsupported read-file suffix: {name}")


def _infer_sample_id(read1: Path, read2: Path) -> Optional[str]:
    stem1 = _strip_read_suffix(read1.name)
    stem2 = _strip_read_suffix(read2.name)
    patterns = (
        (r"(?i)(.+?)(?:[_\.\-]R)1(?:[_\.\-]?001)?$", r"(?i)(.+?)(?:[_\.\-]R)2(?:[_\.\-]?001)?$"),
        (r"(?i)(.+?)[_\.\-]1$", r"(?i)(.+?)[_\.\-]2$"),
    )
    for pattern1, pattern2 in patterns:
        match1 = re.fullmatch(pattern1, stem1)
        match2 = re.fullmatch(pattern2, stem2)
        if match1 and match2 and match1.group(1) == match2.group(1):
            return match1.group(1)
    return None


def _resolved_read(path_text: str, base_dir: Optional[Path] = None) -> Path:
    candidate = Path(path_text)
    if base_dir is not None and not candidate.is_absolute():
        candidate = base_dir / candidate
    path = candidate.resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Read file does not exist: {path}")
    _strip_read_suffix(path.name)
    if path.stat().st_size == 0:
        raise ValueError(f"Read file is empty: {path}")
    return path


def _validate_sample_id(sample_id: str) -> str:
    sample_id = sample_id.strip()
    if not SAMPLE_ID_PATTERN.fullmatch(sample_id):
        raise ValueError(
            "Sample identifiers must start with an alphanumeric character and "
            "contain only letters, numbers, dots, underscores, or hyphens: "
            f"{sample_id!r}"
        )
    return sample_id


def _validate_unique_pairs(pairs: Sequence[ReadPair]) -> List[ReadPair]:
    if not pairs:
        raise ValueError("At least one paired-end sample is required")
    identifiers = set()
    reads = {}
    for pair in pairs:
        key = pair.sample_id.casefold()
        if key in identifiers:
            raise ValueError(f"Duplicate sample identifiers (case-insensitive): {pair.sample_id}")
        identifiers.add(key)
        for mate, path in (("R1", pair.read1), ("R2", pair.read2)):
            resolved = path.resolve()
            if resolved in reads:
                raise ValueError(f"Read file reused in multiple sample/mate entries: {resolved}; {reads[resolved]} and {pair.sample_id} {mate}")
            reads[resolved] = f"{pair.sample_id} {mate}"
    return list(pairs)


def read_pairs_from_paths(
    pairs: Sequence[Tuple[Path, Path]],
) -> List[ReadPair]:
    """Assign deterministic sample identifiers to validated read pairs."""
    result: List[ReadPair] = []
    used = set()
    for number, (read1, read2) in enumerate(pairs, 1):
        inferred = _infer_sample_id(read1, read2)
        inferred_is_safe = bool(inferred and SAMPLE_ID_PATTERN.fullmatch(inferred))
        sample_id = (
            inferred
            if inferred_is_safe and inferred not in used
            else f"Sample{number}"
        )
        while sample_id in used:
            sample_id = f"Sample{number}_{len(used) + 1}"
        sample_id = _validate_sample_id(sample_id)
        used.add(sample_id)
        result.append(ReadPair(sample_id, read1.resolve(), read2.resolve()))
    return _validate_unique_pairs(result)


def discover_read_pairs(read_directory: Path) -> List[ReadPair]:
    """Discover strictly paired FASTQ files in one directory level."""
    directory = read_directory.resolve()
    if not directory.is_dir():
        raise NotADirectoryError(f"Reads directory does not exist: {directory}")
    fastq_files = sorted(
        (
            item
            for item in directory.iterdir()
            if item.is_file() and item.name.lower().endswith(READ_SUFFIXES)
        ),
        key=lambda item: item.name.lower(),
    )
    if not fastq_files:
        raise ValueError(
            f"Reads directory contains no .fastq, .fastq.gz, .fq, or .fq.gz files: {directory}"
        )

    patterns = (
        re.compile(
            r"^(?P<sample>.+?)[_.-]R(?P<mate>[12])(?:[_.-]?001)?$",
            re.IGNORECASE,
        ),
        re.compile(
            r"^(?P<sample>.+?)[_.-](?P<mate>[12])$",
            re.IGNORECASE,
        ),
    )
    discovered: Dict[str, Dict[str, Path]] = {}
    display_ids: Dict[str, str] = {}
    unrecognized = []
    empty_files = []
    duplicate_mates = []
    for path in fastq_files:
        if path.stat().st_size == 0:
            empty_files.append(path.name)
        stem = _strip_read_suffix(path.name)
        match = None
        for pattern in patterns:
            match = pattern.fullmatch(stem)
            if match is not None:
                break
        if match is None:
            unrecognized.append(path.name)
            continue
        sample_id = match.group("sample")
        if not SAMPLE_ID_PATTERN.fullmatch(sample_id):
            unrecognized.append(path.name)
            continue
        sample_key = sample_id.casefold()
        mate = match.group("mate")
        mates = discovered.setdefault(sample_key, {})
        display_ids.setdefault(sample_key, sample_id)
        if mate in mates:
            duplicate_mates.append(
                f"{display_ids[sample_key]} R{mate}: {mates[mate].name}, {path.name}"
            )
        else:
            mates[mate] = path

    problems = []
    if unrecognized:
        problems.append(
            "FASTQ files with unsupported paired-end names: "
            + ", ".join(unrecognized)
        )
    if empty_files:
        problems.append("Empty FASTQ files: " + ", ".join(empty_files))
    if duplicate_mates:
        problems.append("Duplicate mate files: " + "; ".join(duplicate_mates))
    incomplete = []
    for sample_key, mates in discovered.items():
        missing = [f"R{mate}" for mate in ("1", "2") if mate not in mates]
        if missing:
            incomplete.append(
                f"{display_ids[sample_key]} missing {' and '.join(missing)}"
            )
    if incomplete:
        problems.append("Incomplete read pairs: " + "; ".join(incomplete))
    if problems:
        raise ValueError(
            f"Invalid reads directory {directory}: " + " | ".join(problems)
        )

    pairs = [
        ReadPair(
            display_ids[sample_key],
            mates["1"].resolve(),
            mates["2"].resolve(),
        )
        for sample_key, mates in sorted(
            discovered.items(), key=lambda item: display_ids[item[0]].lower()
        )
    ]
    return _validate_unique_pairs(pairs)


def parse_input_reads(value: Union[str, Sequence[str]]) -> List[ReadPair]:
    """Parse a reads directory or explicit R1,R2 pairs."""
    if not value:
        raise ValueError("--input_reads cannot be empty")
    entries = (value,) if isinstance(value, str) else tuple(value)
    if len(entries) == 1:
        directory_candidate = Path(entries[0])
        if directory_candidate.is_dir() or not any(
            separator in entries[0] for separator in (",", ";")
        ):
            return discover_read_pairs(directory_candidate)
    pairs: List[Tuple[Path, Path]] = []
    flattened: List[str] = []
    for occurrence in entries:
        if not occurrence:
            raise ValueError("--input_reads entries cannot be empty")
        if any(token in occurrence for token in (", ", " ,", "; ", " ;")):
            raise ValueError("Spaces are not allowed around ',' or ';' separators")
        flattened.extend(occurrence.split(";"))
    for number, entry in enumerate(flattened, 1):
        if not entry:
            raise ValueError(f"Empty read-pair entry at position {number}")
        if "=" in entry:
            raise ValueError(
                "Named SAMPLE=R1,R2 entries are not supported; use R1,R2;R1,R2"
            )
        paths = entry.split(",")
        if len(paths) != 2 or not all(paths):
            raise ValueError(f"Read pair {number} must use R1,R2 syntax")
        read1 = _resolved_read(paths[0])
        read2 = _resolved_read(paths[1])
        if read1 == read2:
            raise ValueError(f"Read pair {number} uses the same file twice: {read1}")
        pairs.append((read1, read2))
    return read_pairs_from_paths(pairs)


def normalize_coverm_methods(value: str) -> Tuple[str, ...]:
    methods = tuple(item.strip().lower() for item in value.split(",") if item.strip())
    if not methods:
        raise ValueError("At least one CoverM method is required")
    if len(methods) != len(set(methods)):
        raise ValueError("CoverM methods must not contain duplicates")
    unsupported = sorted(set(methods) - COVERM_METHODS)
    if unsupported:
        raise ValueError(
            "Unsupported CoverM contig methods: "
            + ", ".join(unsupported)
            + "; supported methods are: "
            + ", ".join(sorted(COVERM_METHODS))
        )
    return methods


def run_manifest_path(config: VOTUSMappingConfig) -> Path:
    return config.output_dir / RUN_MANIFEST_NAME


def workflow_log_path(config: VOTUSMappingConfig) -> Path:
    return config.output_dir / "logs" / "votus_mapping.log"


def _append_log(path: Path, level: str, message: str, *details: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).isoformat()
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"[{timestamp}] [{level}] {message}\n")
        for detail in details:
            for line in str(detail).splitlines() or [""]:
                handle.write(f"    {line}\n")


def _configuration_record(config: VOTUSMappingConfig) -> Dict[str, object]:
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
    record["input_votus_signature"] = file_fingerprint(config.input_votus)
    record["read_signatures"] = {
        pair.sample_id: {
            "read1": file_fingerprint(pair.read1, hash_content=False),
            "read2": file_fingerprint(pair.read2, hash_content=False),
        }
        for pair in config.read_pairs
    }
    record["resource_fingerprints"] = provenance_record(
        environments={"mapping": config.environment}
    )
    record["allocated_threads"] = {
        "concurrent_samples": config.allocated_sample_jobs,
        "per_sample_budget": config.per_sample_thread_budget,
        "bowtie2": config.allocated_bowtie2_threads,
        "samtools_additional": config.allocated_samtools_threads,
        "coverm": config.threads,
    }
    record["normalized_coverm_methods"] = list(config.methods)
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
        raise ValueError(f"Refusing to remove path outside mapping output: {path}")
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def _write_sample_table(config: VOTUSMappingConfig) -> None:
    path = config.output_dir / "samples.tsv"
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(("sample_id", "read1", "read2", "sorted_bam"))
        for pair in config.read_pairs:
            writer.writerow(
                (
                    pair.sample_id,
                    pair.read1,
                    pair.read2,
                    config.bam_dir / f"{pair.sample_id}.sorted.bam",
                )
            )
    temporary.replace(path)


def prepare_output_directory(
    config: VOTUSMappingConfig,
    *,
    force: bool,
    resume: bool,
    dry_run: bool,
) -> Dict[str, object]:
    if force and resume:
        raise ValueError("force and resume cannot be enabled together")
    root = config.output_dir
    manifest_path = run_manifest_path(config)
    abundance_candidates = list(root.glob("*_abundance_*.tsv")) if root.is_dir() else []
    managed = [root / name for name in MANAGED_OUTPUT_NAMES] + abundance_candidates
    if config.calculate_abundance and config.abundance_table not in managed:
        managed.append(config.abundance_table)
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
                "Cannot resume because an input, read file, environment, or mapping "
                "parameter changed; use --force or a new output directory."
            )
    elif previous and not force:
        raise FileExistsError(
            "The output directory already contains votus-mapping results; use "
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
        protected = [config.input_votus.resolve()]
        protected.extend(pair.read1.resolve() for pair in config.read_pairs)
        protected.extend(pair.read2.resolve() for pair in config.read_pairs)
        for path in managed:
            resolved_managed = path.resolve()
            if any(item.is_relative_to(resolved_managed) for item in protected):
                raise ValueError(
                    "An input file is inside a managed mapping output path: "
                    f"{resolved_managed}"
                )
        for path in managed:
            _remove_managed_path(path, root)
        if manifest_path.exists() or manifest_path.is_symlink():
            _remove_managed_path(manifest_path, root)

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


def build_votus_mapping_commands(config: VOTUSMappingConfig) -> List[CommandSpec]:
    """Build index, per-sample mapping, and CoverM command specifications."""
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    logs = config.output_dir / "logs"
    commands: List[CommandSpec] = [
        CommandSpec(
            name=f"Build Bowtie2 {config.output_label} index",
            environment=config.environment,
            argv=(
                "python",
                str(scripts / "build_bowtie2_index.py"),
                "--reference", str(config.input_votus),
                "--index-prefix", str(config.index_prefix),
                "--manifest", str(config.index_manifest),
                "--threads", str(config.threads),
                *(
                    ("--offrate", str(config.bowtie2_index_offrate))
                    if config.bowtie2_index_offrate is not None
                    else ()
                ),
            ),
            work_dir=config.output_dir,
            log_file=logs / "bowtie2_index.log",
            expected_outputs=(config.index_manifest,),
        )
    ]
    for pair in config.read_pairs:
        bam = config.bam_dir / f"{pair.sample_id}.sorted.bam"
        bai = config.bam_dir / f"{pair.sample_id}.sorted.bam.bai"
        flagstat = config.output_dir / "flagstat" / f"{pair.sample_id}.flagstat.txt"
        bowtie_log = logs / f"{pair.sample_id}.bowtie2.stderr.log"
        argv = [
            "python", str(scripts / "run_bowtie2_sample.py"),
            "--sample-id", pair.sample_id,
            "--read1", str(pair.read1),
            "--read2", str(pair.read2),
            "--index-prefix", str(config.index_prefix),
            "--index-manifest", str(config.index_manifest),
            "--output-bam", str(bam),
            "--output-bai", str(bai),
            "--flagstat", str(flagstat),
            "--bowtie2-log", str(bowtie_log),
            "--bowtie2-threads", str(config.allocated_bowtie2_threads),
            "--samtools-threads", str(config.allocated_samtools_threads),
            "--sort-memory", config.sort_memory.upper(),
            "--preset", config.bowtie2_preset,
            "--orientation", config.bowtie2_orientation,
        ]
        if config.sort_compression_level is not None:
            argv.extend(
                ("--sort-compression-level", str(config.sort_compression_level))
            )
        if config.bowtie2_local:
            argv.append("--local")
        if config.bowtie2_no_mixed:
            argv.append("--no-mixed")
        if config.bowtie2_no_discordant:
            argv.append("--no-discordant")
        for option, value in (
            ("--min-insert", config.bowtie2_min_insert),
            ("--max-insert", config.bowtie2_max_insert),
            ("--report-k", config.bowtie2_k),
            ("--seed", config.bowtie2_seed),
        ):
            if value is not None:
                argv.extend((option, str(value)))
        if config.bowtie2_no_unal:
            argv.append("--no-unal")
        if config.bowtie2_dovetail:
            argv.append("--dovetail")
        if config.bowtie2_no_contain:
            argv.append("--no-contain")
        if config.bowtie2_no_overlap:
            argv.append("--no-overlap")
        if config.bowtie2_score_min is not None:
            argv.extend(("--score-min", config.bowtie2_score_min))
        if config.bowtie2_trim5:
            argv.extend(("--trim5", str(config.bowtie2_trim5)))
        if config.bowtie2_trim3:
            argv.extend(("--trim3", str(config.bowtie2_trim3)))
        commands.append(
            CommandSpec(
                name=f"Map paired reads: {pair.sample_id}",
                environment=config.environment,
                argv=tuple(argv),
                work_dir=config.output_dir,
                log_file=logs / f"{pair.sample_id}.mapping.log",
                expected_outputs=(bam, bai, flagstat, bowtie_log),
                hash_expected_output_contents=False,
            )
        )

    coverm_argv = [
        "python", str(scripts / "run_coverm_contig.py"),
        "--output", str(config.abundance_table),
        "--threads", str(config.threads),
        "--output-format", config.coverm_output_format,
        "--methods", *config.methods,
        "--bam-files",
        *(str(config.bam_dir / f"{pair.sample_id}.sorted.bam") for pair in config.read_pairs),
    ]
    for option, value in (
        ("--min-read-aligned-length", config.coverm_min_read_aligned_length),
        ("--min-mapq", config.coverm_min_mapq),
        ("--min-read-percent-identity", config.coverm_min_read_percent_identity),
        ("--min-read-aligned-percent", config.coverm_min_read_aligned_percent),
        ("--min-read-aligned-length-pair", config.coverm_min_read_aligned_length_pair),
        ("--min-read-percent-identity-pair", config.coverm_min_read_percent_identity_pair),
        ("--min-read-aligned-percent-pair", config.coverm_min_read_aligned_percent_pair),
        ("--trim-min", config.coverm_trim_min),
        ("--trim-max", config.coverm_trim_max),
        ("--min-covered-fraction", config.coverm_min_covered_fraction),
        ("--contig-end-exclusion", config.coverm_contig_end_exclusion),
    ):
        if value is not None:
            coverm_argv.extend((option, str(value)))
    pair_threshold_enabled = any(
        value is not None
        for value in (
            config.coverm_min_read_aligned_length_pair,
            config.coverm_min_read_percent_identity_pair,
            config.coverm_min_read_aligned_percent_pair,
        )
    )
    if config.coverm_proper_pairs_only or pair_threshold_enabled:
        coverm_argv.append("--proper-pairs-only")
    if config.coverm_exclude_supplementary:
        coverm_argv.append("--exclude-supplementary")
    if config.coverm_include_secondary:
        coverm_argv.append("--include-secondary")
    if config.coverm_no_zeros:
        coverm_argv.append("--no-zeros")
    if config.calculate_abundance:
        commands.append(
            CommandSpec(
                name=f"Calculate per-{config.output_label} abundance with CoverM",
                environment=config.environment,
                argv=tuple(coverm_argv),
                work_dir=config.output_dir,
                log_file=logs / "coverm_abundance.log",
                expected_outputs=(config.abundance_table,),
            )
        )
    return commands


def _index_manifest_is_valid(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        files = record["index_files"]
        saved_sizes = record["index_file_sizes"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError):
        return False
    return (
        isinstance(files, list)
        and len(files) == 6
        and isinstance(saved_sizes, dict)
        and all(
            Path(item).is_file()
            and Path(item).stat().st_size > 0
            and saved_sizes.get(item) == Path(item).stat().st_size
            for item in files
        )
    )


def _step_is_valid(command: CommandSpec, config: VOTUSMappingConfig) -> bool:
    if not completed_step_outputs_are_valid(command):
        return False
    if command.name.startswith("Build Bowtie2 ") and command.name.endswith(" index"):
        return _index_manifest_is_valid(config.index_manifest)
    return True


def _clean_step(command: CommandSpec, config: VOTUSMappingConfig) -> None:
    if command.name.startswith("Build Bowtie2 ") and command.name.endswith(" index"):
        _remove_managed_path(config.index_dir, config.output_dir)
        return
    for output in command.expected_outputs:
        if output.is_symlink() or output.is_file():
            output.unlink()


def _validate_config(config: VOTUSMappingConfig) -> None:
    if not config.input_votus.is_file() or config.input_votus.stat().st_size == 0:
        raise FileNotFoundError(
            f"Input {config.output_label} FASTA is missing or empty: {config.input_votus}"
        )
    if config.input_votus.suffix.lower() not in (".fa", ".fna", ".fasta"):
        raise ValueError(
            f"Input {config.output_label} sequences must use .fa, .fna, or .fasta suffix"
        )
    _validate_unique_pairs(config.read_pairs)
    for pair in config.read_pairs:
        _validate_sample_id(pair.sample_id)
        for label, path in (("R1", pair.read1), ("R2", pair.read2)):
            if not path.is_file() or path.stat().st_size == 0:
                raise FileNotFoundError(
                    f"{pair.sample_id} {label} read file is missing or empty: {path}"
                )
            _strip_read_suffix(path.name)
        if pair.read1.resolve() == pair.read2.resolve():
            raise ValueError(f"Sample {pair.sample_id} uses the same R1 and R2 file")
    if config.threads < 1:
        raise ValueError("threads must be positive")
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", config.output_label) is None:
        raise ValueError("output_label contains unsupported characters")
    if config.sample_jobs is not None and config.sample_jobs < 1:
        raise ValueError("sample_jobs must be positive")
    for name, value, minimum, maximum in (
        (
            "bowtie2_threads",
            config.bowtie2_threads,
            1,
            config.per_sample_thread_budget,
        ),
        (
            "samtools_threads",
            config.samtools_threads,
            0,
            max(0, config.per_sample_thread_budget - 1),
        ),
    ):
        if value is not None and (value < minimum or value > maximum):
            raise ValueError(
                f"{name} must be between {minimum} and {maximum} for the "
                f"per-sample thread budget ({config.per_sample_thread_budget})"
            )
    if (
        config.per_sample_thread_budget > 1
        and config.bowtie2_threads is not None
        and config.samtools_threads is not None
        and config.bowtie2_threads + config.samtools_threads
        > config.per_sample_thread_budget
    ):
        raise ValueError(
            "bowtie2_threads plus samtools_threads cannot exceed the per-sample "
            "thread budget"
        )
    if SORT_MEMORY_PATTERN.fullmatch(config.sort_memory) is None:
        raise ValueError("sort_memory must be a positive integer with an optional K/M/G suffix")
    if config.bowtie2_preset not in ("very-fast", "fast", "sensitive", "very-sensitive"):
        raise ValueError("Unsupported Bowtie2 preset")
    if config.bowtie2_orientation not in ("fr", "rf", "ff"):
        raise ValueError("bowtie2_orientation must be fr, rf, or ff")
    if config.sort_compression_level is not None and not (
        0 <= config.sort_compression_level <= 9
    ):
        raise ValueError("sort_compression_level must be between 0 and 9")
    if config.bowtie2_index_offrate is not None and config.bowtie2_index_offrate < 0:
        raise ValueError("bowtie2_index_offrate cannot be negative")
    if config.bowtie2_trim5 < 0 or config.bowtie2_trim3 < 0:
        raise ValueError("Bowtie2 trim values cannot be negative")
    if config.bowtie2_score_min is not None and re.fullmatch(
        r"[CLSG],-?(?:\d+(?:\.\d*)?|\.\d+),-?(?:\d+(?:\.\d*)?|\.\d+)",
        config.bowtie2_score_min,
        re.IGNORECASE,
    ) is None:
        raise ValueError("bowtie2_score_min must use Bowtie2 F,B,A syntax")
    for name, value, minimum in (
        ("bowtie2_min_insert", config.bowtie2_min_insert, 0),
        ("bowtie2_max_insert", config.bowtie2_max_insert, 1),
        ("bowtie2_k", config.bowtie2_k, 1),
        ("coverm_min_read_aligned_length", config.coverm_min_read_aligned_length, 0),
        ("coverm_min_mapq", config.coverm_min_mapq, 0),
        ("coverm_min_read_aligned_length_pair", config.coverm_min_read_aligned_length_pair, 0),
        ("coverm_contig_end_exclusion", config.coverm_contig_end_exclusion, 0),
    ):
        if value is not None and value < minimum:
            raise ValueError(f"{name} must be at least {minimum}")
    if (
        config.bowtie2_min_insert is not None
        and config.bowtie2_max_insert is not None
        and config.bowtie2_min_insert > config.bowtie2_max_insert
    ):
        raise ValueError("bowtie2_min_insert cannot exceed bowtie2_max_insert")
    for name, value in (
        ("coverm_min_read_percent_identity", config.coverm_min_read_percent_identity),
        ("coverm_min_read_aligned_percent", config.coverm_min_read_aligned_percent),
        ("coverm_min_read_percent_identity_pair", config.coverm_min_read_percent_identity_pair),
        ("coverm_min_read_aligned_percent_pair", config.coverm_min_read_aligned_percent_pair),
        ("coverm_trim_min", config.coverm_trim_min),
        ("coverm_trim_max", config.coverm_trim_max),
    ):
        if value is not None and not 0 <= value <= 100:
            raise ValueError(f"{name} must be between 0 and 100")
    if config.coverm_min_covered_fraction is not None and not (
        0 <= config.coverm_min_covered_fraction <= 1
    ):
        raise ValueError("coverm_min_covered_fraction must be between 0 and 1")
    if (
        config.coverm_trim_min is not None
        and config.coverm_trim_max is not None
        and config.coverm_trim_min > config.coverm_trim_max
    ):
        raise ValueError("coverm_trim_min cannot exceed coverm_trim_max")
    if config.coverm_output_format not in ("dense", "sparse"):
        raise ValueError("coverm_output_format must be dense or sparse")
    methods = normalize_coverm_methods(config.coverm_methods)
    if config.coverm_min_mapq is not None and config.coverm_min_mapq > 254:
        raise ValueError("coverm_min_mapq must be between 0 and 254")
    if (
        config.coverm_trim_min is not None or config.coverm_trim_max is not None
    ) and "trimmed_mean" not in methods:
        raise ValueError(
            "coverm_trim_min and coverm_trim_max require the trimmed_mean method"
        )


def required_resource_paths(config: VOTUSMappingConfig):
    """Return resources required before the first mapping step."""
    return (("mapping Conda environment", config.environment, "directory"),)


def run_votus_mapping(
    config: VOTUSMappingConfig,
    dry_run: bool = False,
    executor: CondaExecutor = None,
    force: bool = False,
    resume: bool = False,
) -> List[CommandSpec]:
    """Run Bowtie2/samtools for every sample and calculate CoverM abundance."""
    _validate_config(config)
    commands = build_votus_mapping_commands(config)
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
        "MetaVirome votus-mapping workflow started.",
        f"Mode: {manifest['mode']}",
        f"Input {config.output_label} sequences: {config.input_votus}",
        f"Samples: {len(config.read_pairs)} ({', '.join(pair.sample_id for pair in config.read_pairs)})",
        f"Output directory: {config.output_dir}",
        f"Mapping environment: {config.environment}",
        f"Thread budget: total={config.threads}, concurrent samples={config.allocated_sample_jobs}, per-sample={config.per_sample_thread_budget}, Bowtie2/sample={config.allocated_bowtie2_threads}, samtools/sample={config.allocated_samtools_threads}, CoverM={config.threads}",
        f"Bowtie2 mode: {'local' if config.bowtie2_local else 'end-to-end'}; preset={config.bowtie2_preset}",
        f"CoverM enabled: {config.calculate_abundance}",
        f"CoverM methods: {', '.join(config.methods) if config.calculate_abundance else 'not run'}",
        f"Abundance table: {config.abundance_table if config.calculate_abundance else 'not generated'}",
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
            exists = path.is_dir() if kind == "directory" else path.is_file()
            _append_log(log, "PREFLIGHT", f"{label}: {'OK' if exists else 'MISSING'}", str(path))
            if not exists:
                missing.append(path)
        if missing:
            raise FileNotFoundError(
                "Required votus-mapping resources are missing: "
                + ", ".join(str(path) for path in missing)
            )
        for command in commands:
            command_executor.validate(command)
        _append_log(log, "PREFLIGHT", "All mapping resources passed validation.")

        index_command = commands[0]
        mapping_commands = commands[1:-1] if config.calculate_abundance else commands[1:]
        coverm_command = commands[-1] if config.calculate_abundance else None

        index_skipped = resume and _step_is_valid(index_command, config)
        if index_skipped:
            manifest["skipped_steps"].append(index_command.name)
            _append_log(log, "SKIP", f"Skipping fingerprint-verified step: {index_command.name}")
        else:
            if resume:
                _clean_step(index_command, config)
            _append_log(log, "RUN", f"Starting step: {index_command.name}")
            command_executor.run(index_command)
            manifest["executed_steps"].append(index_command.name)
            upstream_reran = True
            _append_log(log, "DONE", f"Completed step: {index_command.name}")

        runnable_mapping = []
        for command in mapping_commands:
            if index_skipped and resume and _step_is_valid(command, config):
                manifest["skipped_steps"].append(command.name)
                _append_log(log, "SKIP", f"Skipping fingerprint-verified step: {command.name}")
                continue
            if resume or upstream_reran:
                _clean_step(command, config)
            runnable_mapping.append(command)

        if runnable_mapping:
            _append_log(
                log,
                "RUN",
                f"Starting {len(runnable_mapping)} sample mapping step(s).",
                f"Maximum concurrent samples: {config.allocated_sample_jobs}",
            )
            with ThreadPoolExecutor(
                max_workers=config.allocated_sample_jobs,
                thread_name_prefix="metavirome-mapping",
            ) as pool:
                future_to_command = {
                    pool.submit(command_executor.run, command): command
                    for command in runnable_mapping
                }
                for future in as_completed(future_to_command):
                    command = future_to_command[future]
                    future.result()
                    manifest["executed_steps"].append(command.name)
                    _append_log(log, "DONE", f"Completed step: {command.name}")
            upstream_reran = True

        if coverm_command is None:
            pass
        elif resume and not upstream_reran and _step_is_valid(coverm_command, config):
            manifest["skipped_steps"].append(coverm_command.name)
            _append_log(log, "SKIP", f"Skipping fingerprint-verified step: {coverm_command.name}")
        else:
            if resume or upstream_reran:
                _clean_step(coverm_command, config)
            _append_log(log, "RUN", f"Starting step: {coverm_command.name}")
            command_executor.run(coverm_command)
            manifest["executed_steps"].append(coverm_command.name)
            _append_log(log, "DONE", f"Completed step: {coverm_command.name}")

        manifest.update(
            {
                "status": "completed",
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "detailed_log": str(log),
                "abundance_table": str(config.abundance_table) if config.calculate_abundance else None,
                "bam_files": [
                    str(config.bam_dir / f"{pair.sample_id}.sorted.bam")
                    for pair in config.read_pairs
                ],
            }
        )
        _write_json(run_manifest_path(config), manifest)
        _append_log(
            log,
            "SUCCESS",
            f"{config.output_label} mapping completed.",
            str(config.abundance_table) if config.calculate_abundance else "BAM generation only",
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
            "vOTU mapping failed.",
            f"Exception type: {type(error).__name__}",
            f"Exception message: {error}",
            "Inspect this workflow log, the current step log, and its .log.json record.",
            traceback.format_exc(),
        )
        raise
    return commands
