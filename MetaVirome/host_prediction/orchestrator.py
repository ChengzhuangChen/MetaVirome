"""Orchestrate standalone host prediction with optional automatic GTDB-Tk."""

from dataclasses import replace
from pathlib import Path
import shutil
from typing import Optional, Tuple

from ..core.executor import CommandSpec, CondaExecutor
from ..core.output_safety import validate_cleanup_targets
from ..workflows.gtdb import (
    GTDBClassificationConfig,
    build_gtdb_command,
    run_gtdb_classification,
    validate_gtdb_classification_config,
)
from .workflow import (
    MANAGED_OUTPUT_NAMES,
    HostPredictionConfig,
    build_host_prediction_command,
    preflight_host_prediction_runtime,
    prepare_output_directory,
    run_host_prediction,
    run_manifest_path,
    validate_host_prediction_config,
)


AUTO_GTDB_DIRECTORY = "gtdbtk_classification"


def automatic_gtdb_config(
    config: HostPredictionConfig,
    *,
    full_tree: bool = False,
) -> GTDBClassificationConfig:
    """Build the GTDB-Tk step used when no summary TSV was supplied."""
    if config.mag_dir is None:
        raise ValueError("Automatic GTDB-Tk classification requires --mag_dir")
    output_dir = config.output_dir / AUTO_GTDB_DIRECTORY
    return GTDBClassificationConfig(
        genome_dir=config.mag_dir,
        output_dir=output_dir,
        database_root=config.database_root,
        conda_environment_root=config.conda_environment_root,
        threads=config.threads,
        full_tree=full_tree,
        executor_log_file=config.output_dir / "gtdbtk_classification.executor.log",
    )


def configure_automatic_gtdb(
    config: HostPredictionConfig,
    *,
    full_tree: bool = False,
) -> Tuple[HostPredictionConfig, GTDBClassificationConfig]:
    """Attach the deterministic generated GTDB summary path to host config."""
    gtdb_config = automatic_gtdb_config(config, full_tree=full_tree)
    return replace(config, gtdb_file=gtdb_config.combined_summary), gtdb_config


def _previous_host_outputs(config: HostPredictionConfig) -> bool:
    automatic_artifacts = (
        config.output_dir / AUTO_GTDB_DIRECTORY,
        config.output_dir / "gtdbtk_classification.executor.log",
        config.output_dir / "gtdbtk_classification.executor.log.json",
    )
    return (
        run_manifest_path(config).exists()
        or any((config.output_dir / name).exists() for name in MANAGED_OUTPUT_NAMES)
        or any(path.exists() for path in automatic_artifacts)
    )


def _preflight_output_state(
    config: HostPredictionConfig,
    *,
    force: bool,
    resume: bool,
    generated_gtdb: bool,
) -> None:
    """Reject unsafe output reuse before starting the expensive GTDB-Tk step."""
    if (
        resume
        and generated_gtdb
        and (config.gtdb_file is None or not config.gtdb_file.is_file())
    ):
        raise RuntimeError(
            "Cannot resume because the automatically generated GTDB-Tk summary is missing"
        )
    if generated_gtdb and not force and not resume and _previous_host_outputs(config):
        raise FileExistsError(
            "The output directory already contains automatic GTDB-Tk or "
            "host-prediction outputs; use --force to restart"
        )
    if config.mode == "basic" or (
        config.gtdb_file is not None and config.gtdb_file.is_file()
    ):
        prepare_output_directory(
            config,
            force=force,
            resume=resume,
            dry_run=True,
        )
    elif not force and _previous_host_outputs(config):
        raise FileExistsError(
            "The output directory already contains host-prediction results; "
            "use --force to regenerate GTDB-Tk and host-prediction outputs"
        )
    if force:
        validate_cleanup_targets(config.output_dir, (
            *(config.output_dir / name for name in MANAGED_OUTPUT_NAMES),
            config.output_dir / AUTO_GTDB_DIRECTORY,
            config.output_dir / "gtdbtk_classification.executor.log",
            config.output_dir / "gtdbtk_classification.executor.log.json",
            run_manifest_path(config),
        ), (config.input_votus, config.mag_dir, config.database_root,
            config.conda_environment_root,
            None if generated_gtdb else config.gtdb_file))
        output_root = config.output_dir.resolve()
        if output_root in (
            Path(output_root.anchor).resolve(),
            Path.home().resolve(),
        ):
            raise ValueError(f"Refusing to force-clean unsafe output: {output_root}")


def _remove_generated_gtdb_output(
    gtdb_config: GTDBClassificationConfig,
    host_output_dir: Path,
) -> None:
    """Remove only the deterministic GTDB directory owned by this command."""
    target = gtdb_config.output_dir.resolve()
    output_root = host_output_dir.resolve()
    if target.parent != output_root or target.name != AUTO_GTDB_DIRECTORY:
        raise ValueError(f"Refusing to clean unsafe GTDB-Tk output path: {target}")
    if target.is_symlink() or target.is_file():
        target.unlink()
    elif target.is_dir():
        shutil.rmtree(target)
    allowed_logs = (
        output_root / "gtdbtk_classification.executor.log",
        output_root / "gtdbtk_classification.executor.log.json",
    )
    for log_path in allowed_logs:
        if log_path.is_symlink() or log_path.is_file():
            log_path.unlink()


def run_standalone_host_prediction(
    config: HostPredictionConfig,
    *,
    automatic_gtdb: bool,
    gtdb_full_tree: bool = False,
    dry_run: bool = False,
    resume: bool = False,
    force: bool = False,
    executor: Optional[CondaExecutor] = None,
) -> Tuple[CommandSpec, ...]:
    """Run basic host prediction or GTDB-Tk followed by MAG host prediction."""
    gtdb_config = None
    if automatic_gtdb:
        config, gtdb_config = configure_automatic_gtdb(
            config,
            full_tree=gtdb_full_tree,
        )

    validate_host_prediction_config(
        config,
        allow_missing_gtdb_file=automatic_gtdb,
    )
    preflight_host_prediction_runtime(config)
    if gtdb_config is not None:
        validate_gtdb_classification_config(gtdb_config)
    _preflight_output_state(
        config,
        force=force,
        resume=resume,
        generated_gtdb=automatic_gtdb,
    )

    commands = []
    if gtdb_config is not None:
        commands.append(build_gtdb_command(gtdb_config))
    commands.append(build_host_prediction_command(config))
    if dry_run:
        return tuple(commands)

    if gtdb_config is not None and not (resume and config.gtdb_file.is_file()):
        if force:
            _remove_generated_gtdb_output(gtdb_config, config.output_dir)
        run_gtdb_classification(gtdb_config, executor=executor)
        if not config.gtdb_file.is_file():
            raise RuntimeError(
                "GTDB-Tk completed without the expected combined summary: "
                f"{config.gtdb_file}"
            )

    run_host_prediction(
        config,
        dry_run=False,
        resume=resume,
        force=force,
        executor=executor,
    )
    return tuple(commands)
