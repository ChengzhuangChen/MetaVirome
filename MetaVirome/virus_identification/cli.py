"""Command-line interface for the virus-identification module."""

from pathlib import Path

import click

from ..commands.module_command import CONTEXT_SETTINGS
from .workflow import (
    VirusIdentificationConfig,
    run_virus_identification,
    workflow_log_path,
)


@click.command(
    name="virus-identification",
    short_help="Identify viruses with VIBRANT, VirSorter2, and geNomad",
    context_settings=CONTEXT_SETTINGS,
    help=r"""
    Identify viral contigs with VIBRANT, VirSorter2, and geNomad.

    MetaVirome first filters the input FASTA once using --len and passes the
    same filtered FASTA to every selected tool. The minimum allowed length is
    1,000 bp and the default is 5,000 bp.

    
    METHOD MODES:
      all   Run all three tools; retain contigs supported by at least 2 of 3.
      int   Run all three tools; retain the strict 3-of-3 intersection.
      un    Run all three tools; retain the 1-of-3 union.
      vb    Run VIBRANT only.
      vs2   Run VirSorter2 only.
      gn    Run geNomad only.

    Tool predictions are mapped back to the original filtered contig IDs.
    The canonical downstream FASTA is always written to
    consensus/final_virus_contigs.fasta.

    
    OUTPUT DIRECTORY POLICY:
      New output       Run without --resume or --force.
      Same configuration
                       Use --resume to skip verified completed steps.
      Changed settings Use --force or select a new output directory.

    --resume verifies the saved configuration and input SHA-256. --force only
    removes output paths managed by this module. These options are mutually
    exclusive.

    
    DATABASE LAYOUT UNDER --db_dir:
      VIBRANT_db/databases and VIBRANT_db/files
      VirSorter2_db
      geNomad_db

    Each tool runs through conda run in its dedicated environment below
    --conda_env_dir. All required environments and databases are checked before
    the first analysis tool starts.

    Detailed English diagnostics are written to logs/virus_identification.log.
    Each step also has a .log file with raw tool output and a machine-readable
    .log.json execution record.
    """,
    epilog=r"""
    Examples:

    
      MetaVirome run virus-identification -i contigs.fasta -o viruses \
        -m all -l 5000 -t 20 -d /db/MetaVirome_db -c /envs

    
      MetaVirome run virus-identification -i contigs.fasta -o viruses \
        -m vs2 -d /db/MetaVirome_db -c /envs \
        --virsorter-prep-for-dramv

    
      MetaVirome run virus-identification -i contigs.fasta -o viruses \
        -m all -d /db/MetaVirome_db -c /envs --resume

    See the project documentation for output files and installation details.
    """,
)
@click.option(
    "--input_contigs", "-i",
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Input assembled contigs in .fa or .fasta format.",
)
@click.option(
    "--output_dir", "-o",
    required=True,
    type=click.Path(file_okay=False, path_type=Path),
    help="Output directory for the virus-identification module.",
)
@click.option(
    "--methods", "--method", "-m",
    type=click.Choice(
        ["all", "int", "un", "vb", "vs2", "gn"], case_sensitive=False
    ),
    default="all",
    show_default=True,
    help=(
        "Method mode: all=at least 2 of 3, int=strict 3-of-3 intersection, "
        "un=1-of-3 union, vb=VIBRANT only, vs2=VirSorter2 only, "
        "gn=geNomad only."
    ),
)
@click.option(
    "--len", "-len", "-l", "min_length",
    type=click.IntRange(min=1000),
    default=5000,
    show_default=True,
    help=(
        "Minimum input contig length in bp. MetaVirome applies this filter "
        "once before all selected tools; minimum allowed value is 1000."
    ),
)
@click.option(
    "--threads", "-t",
    type=click.IntRange(min=1),
    default=8,
    show_default=True,
    help="Number of threads provided to each selected identification tool.",
)
@click.option(
    "--db_dir", "-d",
    required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help=(
        "MetaVirome database root containing VIBRANT_db, VirSorter2_db, "
        "and geNomad_db."
    ),
)
@click.option(
    "--conda_env_dir", "-c",
    required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Parent directory containing the dedicated MetaVirome Conda environments.",
)
@click.option(
    "--virsorter-min-score",
    type=click.FloatRange(0, 1),
    default=0.5,
    show_default=True,
    help="Minimum VirSorter2 viral score (0 to 1).",
)
@click.option(
    "--vibrant-min-orfs",
    type=click.IntRange(min=4),
    default=None,
    help="Minimum ORFs per scaffold for VIBRANT; unset uses tool default 4.",
)
@click.option(
    "--vibrant-virome",
    is_flag=True,
    help="Enable VIBRANT virome mode when most input contigs are expected to be viral.",
)
@click.option(
    "--vibrant-no-plot",
    is_flag=True,
    help="Skip VIBRANT plot generation.",
)
@click.option(
    "--virsorter-include-groups",
    default=None,
    metavar="GROUPS",
    help="Comma-separated VirSorter2 groups; unset uses the tool defaults.",
)
@click.option(
    "--virsorter-provirus-off",
    is_flag=True,
    help="Disable VirSorter2 provirus detection to reduce runtime.",
)
@click.option(
    "--virsorter-max-orf-per-seq",
    type=click.IntRange(min=1),
    default=None,
    help="Maximum sampled ORFs per sequence; requires --virsorter-provirus-off.",
)
@click.option(
    "--virsorter-prep-for-dramv",
    is_flag=True,
    help="Optionally generate and validate VirSorter2 files required by DRAMv.",
)
@click.option(
    "--virsorter-keep-original-seq/--virsorter-trim-original-seq",
    default=True,
    show_default=True,
    help="Keep or trim the original sequence for VirSorter2 full-virus calls.",
)
@click.option(
    "--virsorter-remove-tmpdir/--virsorter-keep-tmpdir",
    default=True,
    show_default=True,
    help="Remove or retain the VirSorter2 temporary directory after completion.",
)
@click.option(
    "--genomad-splits",
    type=click.IntRange(min=0),
    default=None,
    help="geNomad MMseqs2 split count; higher values reduce memory use but run slower.",
)
@click.option(
    "--genomad-taxonomy-mode",
    type=click.Choice(
        ["current-default", "lenient"],
        case_sensitive=False,
    ),
    default="current-default",
    show_default=True,
    help="Use current geNomad taxonomy defaults or enable lenient taxonomy.",
)
@click.option(
    "--genomad-filter-preset",
    type=click.Choice(
        ["tool-default", "conservative", "relaxed"],
        case_sensitive=False,
    ),
    default="tool-default",
    show_default=True,
    help="geNomad post-classification filtering preset.",
)
@click.option(
    "--genomad-min-score",
    type=click.FloatRange(0, 1),
    default=None,
    help=(
        "Minimum geNomad virus/plasmid classification score; cannot be combined "
        "with conservative or relaxed presets."
    ),
)
@click.option(
    "--genomad-sensitivity",
    type=click.FloatRange(min=0),
    default=None,
    help="geNomad MMseqs2 marker-search sensitivity.",
)
@click.option(
    "--genomad-restart",
    is_flag=True,
    help="Overwrite existing geNomad intermediate results and restart geNomad.",
)
@click.option(
    "--genomad-disable-find-proviruses",
    is_flag=True,
    help="Disable the geNomad find-proviruses module.",
)
@click.option(
    "--genomad-disable-nn-classification",
    is_flag=True,
    help="Disable geNomad neural-network and aggregated classification.",
)
@click.option(
    "--genomad-verbose",
    is_flag=True,
    help="Display geNomad execution output instead of using quiet mode.",
)
@click.option(
    "--genomad-keep-intermediate",
    is_flag=True,
    help="Keep geNomad intermediate files instead of running cleanup.",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Print the Conda execution plan without running tools or modifying outputs.",
)
@click.option(
    "--resume",
    is_flag=True,
    help="Resume an identical saved configuration and skip verified completed steps.",
)
@click.option(
    "--force",
    is_flag=True,
    help="Remove module-managed old results and restart; preserve unrelated files.",
)
@click.pass_context
def virus_identification_cmd(
    ctx,
    input_contigs,
    output_dir,
    methods,
    min_length,
    threads,
    db_dir,
    conda_env_dir,
    virsorter_min_score,
    vibrant_min_orfs,
    vibrant_virome,
    vibrant_no_plot,
    virsorter_include_groups,
    virsorter_provirus_off,
    virsorter_max_orf_per_seq,
    virsorter_prep_for_dramv,
    virsorter_keep_original_seq,
    virsorter_remove_tmpdir,
    genomad_splits,
    genomad_taxonomy_mode,
    genomad_filter_preset,
    genomad_min_score,
    genomad_sensitivity,
    genomad_restart,
    genomad_disable_find_proviruses,
    genomad_disable_nn_classification,
    genomad_verbose,
    genomad_keep_intermediate,
    dry_run,
    resume,
    force,
):
    def explicitly_provided(*parameter_names):
        return any(
            ctx.get_parameter_source(name) is click.core.ParameterSource.COMMANDLINE
            for name in parameter_names
        )

    uses_vibrant = methods in ("all", "int", "un", "vb")
    uses_virsorter = methods in ("all", "int", "un", "vs2")
    uses_genomad = methods in ("all", "int", "un", "gn")
    if not uses_vibrant and explicitly_provided(
        "vibrant_min_orfs",
        "vibrant_virome",
        "vibrant_no_plot",
    ):
        raise click.UsageError(
            "VIBRANT-specific options require a method mode that runs VIBRANT."
        )
    if not uses_virsorter and explicitly_provided(
        "virsorter_min_score",
        "virsorter_include_groups",
        "virsorter_provirus_off",
        "virsorter_max_orf_per_seq",
        "virsorter_prep_for_dramv",
        "virsorter_keep_original_seq",
        "virsorter_remove_tmpdir",
    ):
        raise click.UsageError(
            "VirSorter2-specific options require a method mode that runs VirSorter2."
        )
    if not uses_genomad and explicitly_provided(
        "genomad_splits",
        "genomad_taxonomy_mode",
        "genomad_filter_preset",
        "genomad_min_score",
        "genomad_sensitivity",
        "genomad_restart",
        "genomad_disable_find_proviruses",
        "genomad_disable_nn_classification",
        "genomad_verbose",
        "genomad_keep_intermediate",
    ):
        raise click.UsageError(
            "geNomad-specific options require a method mode that runs geNomad."
        )
    if resume and force:
        raise click.UsageError("--resume and --force cannot be used together.")
    if virsorter_max_orf_per_seq is not None and not virsorter_provirus_off:
        raise click.UsageError(
            "--virsorter-max-orf-per-seq requires --virsorter-provirus-off."
        )
    if genomad_filter_preset != "tool-default" and genomad_min_score is not None:
        raise click.UsageError(
            "--genomad-min-score cannot be combined with the conservative or "
            "relaxed filter preset."
        )
    config = VirusIdentificationConfig(
        input_contigs=input_contigs.resolve(),
        output_dir=output_dir.resolve(),
        database_root=db_dir.resolve(),
        conda_environment_root=conda_env_dir.resolve(),
        methods=methods,
        min_length=min_length,
        threads=threads,
        virsorter_min_score=virsorter_min_score,
        vibrant_min_orfs=vibrant_min_orfs,
        vibrant_virome=vibrant_virome,
        vibrant_no_plot=vibrant_no_plot,
        virsorter_include_groups=virsorter_include_groups,
        virsorter_provirus_off=virsorter_provirus_off,
        virsorter_max_orf_per_seq=virsorter_max_orf_per_seq,
        virsorter_prep_for_dramv=virsorter_prep_for_dramv,
        virsorter_keep_original_seq=virsorter_keep_original_seq,
        virsorter_remove_tmpdir=virsorter_remove_tmpdir,
        genomad_splits=genomad_splits,
        genomad_taxonomy_mode=genomad_taxonomy_mode,
        genomad_filter_preset=genomad_filter_preset,
        genomad_min_score=genomad_min_score,
        genomad_sensitivity=genomad_sensitivity,
        genomad_restart=genomad_restart,
        genomad_disable_find_proviruses=genomad_disable_find_proviruses,
        genomad_disable_nn_classification=genomad_disable_nn_classification,
        genomad_verbose=genomad_verbose,
        genomad_keep_intermediate=genomad_keep_intermediate,
    )
    try:
        commands = run_virus_identification(
            config,
            dry_run=dry_run,
            resume=resume,
            force=force,
        )
    except Exception as error:
        detailed_log = workflow_log_path(config)
        message = f"Virus identification failed: {error}"
        if detailed_log.is_file():
            message += f"\nDetailed log: {detailed_log}"
        raise click.ClickException(message) from error
    if dry_run:
        click.echo("Virus identification execution plan:")
        for command in commands:
            click.echo(f"  {command.display_command()}")
    else:
        if config.final_fasta.is_file() and config.final_fasta.stat().st_size == 0:
            click.echo("No viral contigs met the selected support threshold. Status: completed-no-viruses.")
            click.echo(f"Support tables and diagnostic logs: {config.output_dir}")
            return
        click.echo(f"Virus identification completed: {config.final_fasta}")
