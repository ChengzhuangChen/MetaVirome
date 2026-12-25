"""Orchestrate the optional main-run vOTU host-prediction branch."""

from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple

from ..core.executor import CommandSpec, CondaExecutor
from ..host_prediction.iphop import (
    IphopHostPredictionConfig,
    build_iphop_commands,
    required_iphop_resources,
    run_iphop_host_prediction,
)
from ..host_prediction.workflow import HostPredictionConfig, required_database_paths
from ..host_prediction.workflow import build_host_prediction_command
from ..host_prediction.workflow import _blast_database_prefix_exists


@dataclass(frozen=True)
class MainRunHostBranchConfig:
    """Inputs needed after main-run has generated its clustered vOTU FASTA."""

    votus_fasta: Path
    output_root: Path
    database_root: Path
    conda_environment_root: Path
    provide_mags: Optional[Path] = None
    threads: int = 8
    method: str = "iphop"

    @property
    def mode(self) -> str:
        return "mag" if self.provide_mags is not None else "basic"

    @property
    def host_output_dir(self) -> Path:
        return self.output_root / "09_votus_host_prediction"


def _iphop_config(config: MainRunHostBranchConfig) -> IphopHostPredictionConfig:
    return IphopHostPredictionConfig(
        input_votus=config.votus_fasta,
        output_dir=config.host_output_dir,
        database_root=config.database_root,
        conda_environment_root=config.conda_environment_root,
        threads=config.threads,
        mag_dir=config.provide_mags,
    )


def _phabox_config(config: MainRunHostBranchConfig) -> HostPredictionConfig:
    return HostPredictionConfig(
        input_votus=config.votus_fasta,
        output_dir=config.host_output_dir,
        database_root=config.database_root,
        conda_environment_root=config.conda_environment_root,
        mode=config.mode,
        threads=config.threads,
        mag_dir=config.provide_mags,
    )


def build_main_run_host_commands(
    config: MainRunHostBranchConfig,
) -> Tuple[CommandSpec, ...]:
    """Build commands for the selected host-prediction backend."""
    if config.method == "iphop":
        return tuple(build_iphop_commands(_iphop_config(config)))
    if config.method == "phabox2":
        phabox = _phabox_config(config)
        if config.provide_mags is None:
            return (build_host_prediction_command(phabox),)
        from ..host_prediction.orchestrator import configure_automatic_gtdb
        from .gtdb import build_gtdb_command

        phabox, gtdb = configure_automatic_gtdb(phabox)
        return (build_gtdb_command(gtdb), build_host_prediction_command(phabox))
    raise ValueError("Host-prediction method must be 'iphop' or 'phabox2'")


def _validate_directory(path: Path, label: str, missing: list) -> None:
    if not path.is_dir():
        missing.append(f"{label}: {path}")


def validate_main_run_host_preflight(config: MainRunHostBranchConfig) -> None:
    """Validate every host resource before main-run starts its first tool."""
    if config.method not in ("iphop", "phabox2"):
        raise ValueError("Host-prediction method must be 'iphop' or 'phabox2'")
    if config.threads < 1:
        raise ValueError("threads must be positive")
    if config.provide_mags is not None:
        if not config.provide_mags.is_dir():
            raise FileNotFoundError(f"MAG directory does not exist: {config.provide_mags}")
        if not any(
            path.is_file() and path.suffix.lower() in (".fa", ".fna", ".fasta")
            for path in config.provide_mags.iterdir()
        ):
            raise ValueError("MAG directory contains no supported FASTA files")

    missing = []
    if config.method == "iphop":
        for label, path, kind in required_iphop_resources(_iphop_config(config)):
            if kind == "directory":
                _validate_directory(path, label, missing)
            elif not path.is_file() or path.stat().st_size == 0:
                missing.append(f"{label}: {path}")
    else:
        phabox = _phabox_config(config)
        _validate_directory(phabox.environment, "PhaBOX2 Conda environment", missing)
        for path in required_database_paths(phabox):
            if not path.is_file() or path.stat().st_size == 0:
                missing.append(f"PhaBOX2 database file: {path}")
        crispr_prefix = phabox.database / "crispr_db" / "allCRISPRs"
        if not _blast_database_prefix_exists(crispr_prefix):
            missing.append(f"PhaBOX2 CRISPR database: {crispr_prefix}")
        if config.provide_mags is not None:
            from ..config import database_path, environment_path, GTDB_ENVIRONMENT

            _validate_directory(
                environment_path(config.conda_environment_root, GTDB_ENVIRONMENT),
                "GTDB-Tk Conda environment",
                missing,
            )
            _validate_directory(
                database_path(config.database_root, "gtdb"),
                "GTDB-Tk database",
                missing,
            )
    if missing:
        raise FileNotFoundError(
            "Missing vOTU host-prediction resources:\n  - " + "\n  - ".join(missing)
        )


def run_main_run_host_branch(
    config: MainRunHostBranchConfig,
    *,
    dry_run: bool = False,
    resume: bool = False,
    force: bool = False,
    executor: Optional[CondaExecutor] = None,
) -> Tuple[CommandSpec, ...]:
    """Run the selected default-profile host-prediction backend."""
    if config.method == "iphop":
        return tuple(
            run_iphop_host_prediction(
                _iphop_config(config),
                dry_run=dry_run,
                resume=resume,
                force=force,
                executor=executor,
            )
        )
    if config.method == "phabox2":
        from ..host_prediction.orchestrator import run_standalone_host_prediction

        return run_standalone_host_prediction(
            _phabox_config(config),
            automatic_gtdb=config.provide_mags is not None,
            dry_run=dry_run,
            resume=resume,
            force=force,
            executor=executor,
        )
    raise ValueError("Host-prediction method must be 'iphop' or 'phabox2'")
