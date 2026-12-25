"""Adapt the internal GTDB-Tk wrapper for workflow execution."""

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from ..config import GTDB_ENVIRONMENT, database_path, environment_path
from ..core.executor import CommandSpec, CondaExecutor


@dataclass(frozen=True)
class GTDBClassificationConfig:
    genome_dir: Path
    output_dir: Path
    database_root: Path
    conda_environment_root: Path
    threads: int = 8
    prefix: str = "gtdbtk"
    full_tree: bool = False
    force: bool = False
    executor_log_file: Optional[Path] = None

    @property
    def combined_summary(self) -> Path:
        return self.output_dir / f"{self.prefix}.combined.summary.tsv"

    @property
    def log_file(self) -> Path:
        return self.executor_log_file or (
            self.output_dir.parent / "logs" / "gtdb_classification.log"
        )


def validate_gtdb_classification_config(config: GTDBClassificationConfig) -> None:
    """Validate GTDB-Tk inputs, environment, and database without writing files."""
    if not config.genome_dir.is_dir():
        raise FileNotFoundError(f"MAG directory does not exist: {config.genome_dir}")
    genomes = [
        path for path in config.genome_dir.iterdir()
        if path.is_file() and path.suffix.lower() in (".fa", ".fna", ".fasta")
    ]
    if not genomes:
        raise ValueError("MAG directory contains no .fa, .fna, or .fasta files")
    if config.threads < 1:
        raise ValueError("GTDB-Tk threads must be positive")
    database = database_path(config.database_root, "gtdb")
    if not database.is_dir():
        raise FileNotFoundError(f"GTDB-Tk database does not exist: {database}")
    environment = environment_path(
        config.conda_environment_root, GTDB_ENVIRONMENT
    )
    if not environment.is_dir():
        raise FileNotFoundError(f"GTDB-Tk Conda environment does not exist: {environment}")


def build_gtdb_command(config: GTDBClassificationConfig) -> CommandSpec:
    """Build the GTDB-Tk command definition without executing it."""
    script = Path(__file__).resolve().parents[1] / "scripts" / "run_gtdbtk.py"
    argv = [
        "python",
        str(script),
        "--genome-dir",
        str(config.genome_dir),
        "--out-dir",
        str(config.output_dir),
        "--db-dir",
        str(database_path(config.database_root, "gtdb")),
        "--cpus",
        str(config.threads),
        "--prefix",
        config.prefix,
    ]
    if config.full_tree:
        argv.append("--full-tree")
    if config.force:
        argv.append("--force")

    return CommandSpec(
        name="GTDB-Tk classification",
        environment=environment_path(
            config.conda_environment_root, GTDB_ENVIRONMENT
        ),
        argv=tuple(argv),
        work_dir=config.output_dir.parent,
        log_file=config.log_file,
        expected_outputs=(config.combined_summary,),
    )


def run_gtdb_classification(
    config: GTDBClassificationConfig,
    dry_run: bool = False,
    executor: CondaExecutor = None,
):
    """Classify MAGs in the dedicated Virome-gtdb-tk environment."""
    validate_gtdb_classification_config(config)
    if not dry_run:
        config.output_dir.parent.mkdir(parents=True, exist_ok=True)
    command_executor = executor or CondaExecutor()
    return command_executor.run(build_gtdb_command(config), dry_run=dry_run)
