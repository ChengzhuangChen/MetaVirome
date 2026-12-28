"""Command-line interface for virus lifestyle prediction."""

from pathlib import Path

import click

from ..commands.module_command import CONTEXT_SETTINGS
from .workflow import (
    LifestylePredictionConfig,
    run_lifestyle_prediction,
)


@click.command(
    name="votus-lifestyle-prediction",
    short_help="Predict lifestyles for clustered vOTU sequences",
    context_settings=CONTEXT_SETTINGS,
    help=r"""
    Predict virus lifestyles from the vOTUs.fasta produced by votus-cluster.

    METHOD=deephage is the default used by main-run. MetaVirome runs its bundled
    pure-Python DeePhage implementation with the four original Keras models and
    does not require MATLAB or MATLAB Runtime.

    METHOD=phatyp runs the latest PhaTYP task through PhaBOX2:

      phabox2 --task phatyp --contigs INPUT --outpth OUTPUT \
        --dbdir DB_DIR/phabox2_db --threads THREADS --len MIN_LENGTH

    PhaTYP has no task-specific options in PhaBOX2. MetaVirome exposes the
    applicable official general options for an optional protein FASTA,
    intermediate folder, and the DIAMOND protein coverage used by PhaTYP.

    Method-specific resources:

      deephage  CONDA_ENV_DIR/Virome-DeePhage
                 four DeePhage .h5 models bundled with MetaVirome

      phatyp    CONDA_ENV_DIR/Virome-PhaBOX2
                 DB_DIR/phabox2_db

    PhaTYP may omit vOTUs shorter than --phatyp-min-length. MetaVirome retains
    those records in the canonical table with status=below_minimum_length, but
    missing predictions for eligible vOTUs are treated as an error.

    Every step writes an English .log and .log.json record below OUTPUT/logs.
    --resume requires an identical configuration and matching output SHA-256
    fingerprints. --force removes only outputs managed by this module.
    """,
    epilog=r"""
    DeePhage example:

      MetaVirome run votus-lifestyle-prediction \
        -i /path/to/02_votus_cluster/vOTUs.fasta \
        -o /path/to/04_lifestyle_prediction \
        -m deephage -t 8 \
        -d /path/to/MetaVirome_db \
        -c /path/to/MetaVirome_conda_environments

    PhaTYP example:

      MetaVirome run votus-lifestyle-prediction \
        -i /path/to/02_votus_cluster/vOTUs.fasta \
        -o /path/to/04_lifestyle_prediction \
        -m phatyp -t 20 -d /path/to/MetaVirome_db \
        -c /path/to/MetaVirome_conda_environments

    Canonical output: OUTPUT/vOTU_lifestyle.tsv
    """,
)
@click.option(
    "--input_votus", "--input-votus", "--input", "-i",
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Input clustered vOTU nucleotide FASTA.",
)
@click.option(
    "--output_dir", "--out", "-o",
    required=True,
    type=click.Path(file_okay=False, path_type=Path),
    help="Output directory for raw and canonical lifestyle predictions.",
)
@click.option(
    "--method", "--methods", "-m",
    type=click.Choice(("deephage", "phatyp", "dp", "pt"), case_sensitive=False),
    default="deephage",
    show_default=True,
    help="Prediction method; dp and pt are aliases for DeePhage and PhaTYP.",
)
@click.option(
    "--threads", "-t",
    type=click.IntRange(min=1),
    default=8,
    show_default=True,
    help="CPU threads; exported to DeePhage math libraries or passed to PhaTYP.",
)
@click.option(
    "--db_dir", "--db", "-d",
    required=False,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help=(
        "MetaVirome database root. Required only for PhaTYP; "
        "phabox2_db is selected automatically."
    ),
)
@click.option(
    "--conda_env_dir", "-c",
    required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Parent directory containing the dedicated MetaVirome Conda environments.",
)
@click.option(
    "--deephage-cutoff",
    type=click.FloatRange(min=0, max=1, max_open=True),
    default=0.4,
    show_default=True,
    help="Width of the uncertain score interval centered on 0.5.",
)
@click.option(
    "--deephage-batch-size",
    type=click.IntRange(min=1),
    default=128,
    show_default=True,
    help="Keras prediction batch size.",
)
@click.option(
    "--deephage-strict-bases",
    is_flag=True,
    help="Fail on unsupported nucleotide symbols instead of zero-encoding them.",
)
@click.option(
    "--deephage-progress-every",
    type=click.IntRange(min=0),
    default=1000,
    show_default=True,
    help="Report DeePhage progress every N sequences; use 0 to disable.",
)
@click.option(
    "--deephage-verify-checksums/--deephage-skip-checksums",
    default=True,
    show_default=True,
    help="Verify DeePhage models when SHA256SUMS is present.",
)
@click.option(
    "--phatyp-min-length",
    type=click.IntRange(min=1000),
    default=5000,
    show_default=True,
    help="Minimum sequence length passed to the PhaBOX2 --len option.",
)
@click.option(
    "--phatyp-proteins",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    default=None,
    help=(
        "Optional precomputed protein FASTA passed to PhaBOX2 --proteins. "
        "IDs must follow <vOTU_ID>_<ORF_ID>, with at least one ID matching "
        "the input vOTUs."
    ),
)
@click.option(
    "--phatyp-midfolder",
    default=None,
    metavar="RELATIVE_PATH",
    help=(
        "Optional safe relative PhaBOX2 --midfolder below its output directory; "
        "reserved PhaBOX2 result paths are rejected."
    ),
)
@click.option(
    "--phatyp-protein-coverage",
    type=click.FloatRange(min=0, max=100),
    default=None,
    metavar="PERCENT",
    help="DIAMOND query and subject coverage passed as PhaBOX2 --cov; its default is 50.",
)
@click.option(
    "--phatyp-result-file",
    type=click.Path(path_type=Path),
    default=None,
    help="Optional PhaTYP result path override, absolute or relative to its tool output directory.",
)
@click.option(
    "--phatyp-runtime-check/--phatyp-skip-runtime-check",
    default=True,
    show_default=True,
    help="Check torch and transformers compatibility before starting PhaTYP.",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Print the complete Conda execution plan without modifying outputs.",
)
@click.option(
    "--resume",
    is_flag=True,
    help="Resume an identical run and skip fingerprint-verified completed steps.",
)
@click.option(
    "--force",
    is_flag=True,
    help="Remove module-managed lifestyle outputs and restart.",
)
@click.pass_context
def lifestyle_prediction_cmd(ctx, **kwargs):
    """Run standalone virus lifestyle prediction."""
    aliases = {"dp": "deephage", "pt": "phatyp"}
    method = aliases.get(kwargs["method"].lower(), kwargs["method"].lower())

    def explicitly_provided(*names):
        return any(
            ctx.get_parameter_source(name) is click.core.ParameterSource.COMMANDLINE
            for name in names
        )

    deephage_options = (
        "deephage_cutoff",
        "deephage_batch_size",
        "deephage_strict_bases",
        "deephage_progress_every",
        "deephage_verify_checksums",
    )
    phatyp_options = (
        "phatyp_min_length",
        "phatyp_proteins",
        "phatyp_midfolder",
        "phatyp_protein_coverage",
        "phatyp_result_file",
        "phatyp_runtime_check",
    )
    if method != "deephage" and explicitly_provided(*deephage_options):
        raise click.UsageError("DeePhage-specific options require --method deephage.")
    if method != "phatyp" and explicitly_provided(*phatyp_options):
        raise click.UsageError("PhaTYP-specific options require --method phatyp.")
    if method == "phatyp" and kwargs["db_dir"] is None:
        raise click.UsageError("--db_dir/-d is required for --method phatyp.")
    if kwargs["resume"] and kwargs["force"]:
        raise click.UsageError("--resume and --force cannot be used together.")

    config = LifestylePredictionConfig(
        input_votus=kwargs["input_votus"].resolve(),
        output_dir=kwargs["output_dir"].resolve(),
        database_root=(
            kwargs["db_dir"].resolve() if kwargs["db_dir"] is not None else None
        ),
        conda_environment_root=kwargs["conda_env_dir"].resolve(),
        method=method,
        threads=kwargs["threads"],
        deephage_cutoff=kwargs["deephage_cutoff"],
        deephage_batch_size=kwargs["deephage_batch_size"],
        deephage_strict_bases=kwargs["deephage_strict_bases"],
        deephage_progress_every=kwargs["deephage_progress_every"],
        deephage_verify_checksums=kwargs["deephage_verify_checksums"],
        phatyp_min_length=kwargs["phatyp_min_length"],
        phatyp_proteins=(
            kwargs["phatyp_proteins"].resolve()
            if kwargs["phatyp_proteins"] is not None
            else None
        ),
        phatyp_midfolder=kwargs["phatyp_midfolder"],
        phatyp_protein_coverage=kwargs["phatyp_protein_coverage"],
        phatyp_result_file=kwargs["phatyp_result_file"],
        phatyp_runtime_check=kwargs["phatyp_runtime_check"],
    )
    try:
        commands = run_lifestyle_prediction(
            config,
            dry_run=kwargs["dry_run"],
            resume=kwargs["resume"],
            force=kwargs["force"],
        )
    except (ValueError, FileNotFoundError, FileExistsError, RuntimeError) as error:
        raise click.ClickException(str(error)) from error

    if kwargs["dry_run"]:
        click.echo("votus-lifestyle-prediction execution plan:")
        for command in commands:
            click.echo(f"[{command.name}] {command.display_command()}")
    else:
        click.echo("Lifestyle prediction completed successfully.")
        click.echo(f"Canonical lifestyle table: {config.final_table}")
        click.echo(f"Summary: {config.summary_table}")
