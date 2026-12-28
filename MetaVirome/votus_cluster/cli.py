"""Command-line interface for the votus-cluster module."""

from pathlib import Path

import click

from ..commands.module_command import CONTEXT_SETTINGS
from .workflow import DEFAULT_QUALITIES, VOTUClusterConfig, run_votus_cluster, workflow_log_path


@click.command(
    name="votus-cluster",
    short_help="Filter viral contigs and cluster them into vOTUs",
    context_settings=CONTEXT_SETTINGS,
    help=r"""
    Assess viral contigs with CheckV, filter likely host-derived sequences,
    cluster the retained sequences into nucleotide vOTUs with MMseqs2, and run
    CheckV again on the representative vOTU sequences.

    The recommended input is the canonical output from the preceding module:
    virus-identification/consensus/final_virus_contigs.fasta.

    
    WORKFLOW:
      1. Run CheckV end_to_end on the input viral FASTA.
      2. Filter sequences using CheckV quality_summary.tsv fields. The default
         rule excludes Not-determined. It also removes sequences when
         viral_genes is zero and either
         host_genes is positive or CheckV marks it as a provirus.
      3. Cluster retained sequences with MMseqs2 easy-cluster.
      4. Validate and publish vOTUs.fasta and the cluster membership table.
      5. Run CheckV end_to_end on vOTUs.fasta.

    By default, no CheckV completeness or quality category is removed. Advanced
    CheckV filter options can require viral genes, restrict quality tiers, or
    set completeness and contamination thresholds. These are MetaVirome filters
    applied to official CheckV output fields, not native checkv CLI options.

    Input FASTA identifiers must match CheckV contig_id values exactly. An
    identifier mismatch stops the workflow before MMseqs2 clustering; diagnostic
    filter reports are written first.

    Advanced MMseqs2 options are forwarded only when explicitly supplied. If
    they are omitted, MMseqs2 retains its installed-version defaults while the
    original vOTU thresholds remain 0.95 identity and 0.85 target coverage.

    
    REQUIRED LAYOUT:
      --db_dir/checkv_db
      --conda_env_dir/Virome-CheckV
      --conda_env_dir/Virome-MMseqs2

    MetaVirome checks the database and both environments before the first
    analysis step. Commands are executed through conda run --prefix; users do
    not need to activate environments manually.

    
    OUTPUT DIRECTORY POLICY:
      New output       Run without --resume or --force.
      Same configuration
                       Use --resume to skip verified completed steps.
      Changed settings Use --force or select a new output directory.

    --resume verifies the saved configuration and input SHA-256. If an upstream
    step must rerun, MetaVirome removes only the downstream outputs owned by this
    module before rebuilding them. --resume and --force are mutually exclusive.

    Detailed English diagnostics are written to logs/votus_cluster.log. Each
    step also has a raw .log file and a machine-readable .log.json record.
    """,
    epilog=r"""
    Example:

    
      MetaVirome run votus-cluster \
        -i virus_identification/consensus/final_virus_contigs.fasta \
        -o votus_cluster -t 20 \
        -d /path/to/MetaVirome_db \
        -c /path/to/MetaVirome_conda_environments

    Canonical downstream input: OUTPUT_DIR/vOTUs.fasta
    """,
)
@click.option(
    "--input_viruses", "--input-viruses", "--input", "-i",
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Input viral contigs in .fa, .fna, or .fasta format.",
)
@click.option(
    "--output_dir", "--out", "-o",
    required=True,
    type=click.Path(file_okay=False, path_type=Path),
    help="Output directory for CheckV filtering, clustering, and final QC.",
)
@click.option(
    "--threads", "-t",
    type=click.IntRange(min=1),
    default=8,
    show_default=True,
    help="Number of threads provided to CheckV and MMseqs2.",
)
@click.option(
    "--db_dir", "--db", "-d",
    required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="MetaVirome database root; CheckV is resolved as DB_DIR/checkv_db.",
)
@click.option(
    "--conda_env_dir", "-c",
    required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Parent directory containing Virome-CheckV and Virome-MMseqs2.",
)
@click.option(
    "--checkv-remove-tmp/--checkv-keep-tmp",
    default=True,
    show_default=True,
    help="Remove or retain CheckV temporary files after each CheckV stage.",
)
@click.option(
    "--checkv-filter-host-evidence/--no-checkv-filter-host-evidence",
    default=True,
    show_default=True,
    help=(
        "Enable the original host/provirus filter: remove when viral_genes=0 "
        "and host_genes>0 or provirus=Yes."
    ),
)
@click.option(
    "--checkv-require-viral-genes",
    is_flag=True,
    help="Remove every sequence for which CheckV reports zero viral genes.",
)
@click.option(
    "--checkv-provirus-policy", type=click.Choice(("retain", "trim", "exclude")),
    default="retain", show_default=True,
    help="Retain original contigs (legacy default), trim explicit CheckV viral regions, or exclude proviruses. Trim/exclude publish an ID/coordinate map.",
)
@click.option(
    "--checkv-region-min-length", type=click.IntRange(min=1000), default=1000,
    show_default=True, help="Minimum extracted viral-region length in bp; applies only to trim mode.",
)
@click.option(
    "--checkv-min-completeness",
    type=click.FloatRange(0, 100),
    default=None,
    metavar="PERCENT",
    help="Remove sequences with numeric CheckV completeness below this percentage.",
)
@click.option(
    "--checkv-remove-missing-completeness",
    is_flag=True,
    help=(
        "Also remove NA completeness values; requires "
        "--checkv-min-completeness."
    ),
)
@click.option(
    "--checkv-max-contamination",
    type=click.FloatRange(0, 100),
    default=None,
    metavar="PERCENT",
    help="Remove sequences with numeric CheckV contamination above this percentage.",
)
@click.option(
    "--checkv-allowed-qualities",
    default=DEFAULT_QUALITIES,
    metavar="LEVELS",
    help=(
        "Comma-separated CheckV tiers to retain: Complete, High-quality, "
        "Medium-quality, Low-quality. Not-determined is always excluded."
    ),
)
@click.option(
    "--mmseqs-min-seq-id",
    type=click.FloatRange(0, 1),
    default=0.95,
    show_default=True,
    help="Minimum nucleotide sequence identity used by MMseqs2.",
)
@click.option(
    "--mmseqs-coverage",
    type=click.FloatRange(0, 1),
    default=0.85,
    show_default=True,
    help="Minimum alignment coverage used by MMseqs2 (-c).",
)
@click.option(
    "--mmseqs-cov-mode",
    type=click.IntRange(min=0, max=5),
    default=1,
    show_default=True,
    help="MMseqs2 coverage mode; mode 1 applies coverage to the target sequence.",
)
@click.option(
    "--mmseqs-cluster-mode",
    type=click.IntRange(min=0, max=3),
    default=2,
    show_default=True,
    help="MMseqs2 clustering mode; mode 2 is greedy clustering by sequence length.",
)
@click.option(
    "--mmseqs-evalue",
    type=click.FloatRange(min=0, min_open=True),
    default=1e-5,
    show_default=True,
    help="Maximum MMseqs2 alignment E-value.",
)
@click.option(
    "--mmseqs-cluster-reassign/--no-mmseqs-cluster-reassign",
    default=True,
    show_default=True,
    help="Enable or disable MMseqs2 cascaded-clustering reassignment.",
)
@click.option(
    "--mmseqs-sensitivity",
    type=click.FloatRange(1.0, 7.5),
    default=None,
    metavar="FLOAT",
    help="MMseqs2 prefilter sensitivity (-s); unset uses the tool default.",
)
@click.option(
    "--mmseqs-kmer-size",
    type=click.IntRange(min=0),
    default=None,
    metavar="INT",
    help="MMseqs2 k-mer length (-k); 0 requests automatic selection.",
)
@click.option(
    "--mmseqs-max-seqs",
    type=click.IntRange(min=1),
    default=None,
    metavar="INT",
    help="Maximum prefilter results per query; affects clustering sensitivity.",
)
@click.option(
    "--mmseqs-seq-id-mode",
    type=click.IntRange(min=0, max=2),
    default=None,
    metavar="0|1|2",
    help="Sequence identity denominator: 0=alignment, 1=shorter, 2=longer.",
)
@click.option(
    "--mmseqs-min-aln-len",
    type=click.IntRange(min=0),
    default=None,
    metavar="INT",
    help="Minimum MMseqs2 alignment length; unset uses the tool default.",
)
@click.option(
    "--mmseqs-cluster-steps",
    type=click.IntRange(min=1, max=9),
    default=None,
    metavar="INT",
    help="Number of cascaded clustering steps; incompatible with single-step mode.",
)
@click.option(
    "--mmseqs-single-step-clustering",
    is_flag=True,
    help=(
        "Use simple single-step clustering; requires "
        "--no-mmseqs-cluster-reassign."
    ),
)
@click.option(
    "--mmseqs-split-memory-limit",
    default=None,
    metavar="SIZE",
    help="Maximum memory per split, for example 32G; 0 uses available memory.",
)
@click.option(
    "--mmseqs-db-load-mode",
    type=click.IntRange(min=0, max=3),
    default=None,
    metavar="0|1|2|3",
    help="Database loading: 0=auto, 1=fread, 2=mmap, 3=mmap+touch.",
)
@click.option(
    "--mmseqs-mask-mode",
    type=click.IntRange(min=0, max=1),
    default=None,
    metavar="0|1",
    help="Disable or enable low-complexity masking in the prefilter stage.",
)
@click.option(
    "--mmseqs-mask-lower-case/--no-mmseqs-mask-lower-case",
    default=None,
    help="Explicitly exclude or include lowercase residues in k-mer searches.",
)
@click.option(
    "--mmseqs-verbosity",
    type=click.IntRange(min=0, max=3),
    default=2,
    show_default=True,
    help="MMseqs2 verbosity level from 0 to 3.",
)
@click.option(
    "--keep-mmseqs-tmp",
    is_flag=True,
    help="Retain the MMseqs2 temporary directory for troubleshooting.",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Print the complete execution plan without creating output files.",
)
@click.option(
    "--resume",
    is_flag=True,
    help="Resume an identical run and skip verified completed steps.",
)
@click.option(
    "--force",
    is_flag=True,
    help="Remove outputs managed by this module and restart from the beginning.",
)
def votus_cluster_cmd(
    input_viruses,
    output_dir,
    threads,
    db_dir,
    conda_env_dir,
    checkv_remove_tmp,
    checkv_filter_host_evidence,
    checkv_require_viral_genes,
    checkv_provirus_policy,
    checkv_region_min_length,
    checkv_min_completeness,
    checkv_remove_missing_completeness,
    checkv_max_contamination,
    checkv_allowed_qualities,
    mmseqs_min_seq_id,
    mmseqs_coverage,
    mmseqs_cov_mode,
    mmseqs_cluster_mode,
    mmseqs_evalue,
    mmseqs_cluster_reassign,
    mmseqs_sensitivity,
    mmseqs_kmer_size,
    mmseqs_max_seqs,
    mmseqs_seq_id_mode,
    mmseqs_min_aln_len,
    mmseqs_cluster_steps,
    mmseqs_single_step_clustering,
    mmseqs_split_memory_limit,
    mmseqs_db_load_mode,
    mmseqs_mask_mode,
    mmseqs_mask_lower_case,
    mmseqs_verbosity,
    keep_mmseqs_tmp,
    dry_run,
    resume,
    force,
):
    """Run the standalone vOTU clustering workflow."""
    if resume and force:
        raise click.UsageError("--resume and --force cannot be used together.")
    if checkv_remove_missing_completeness and checkv_min_completeness is None:
        raise click.UsageError(
            "--checkv-remove-missing-completeness requires "
            "--checkv-min-completeness."
        )
    if mmseqs_single_step_clustering and mmseqs_cluster_reassign:
        raise click.UsageError(
            "--mmseqs-single-step-clustering requires "
            "--no-mmseqs-cluster-reassign."
        )
    if mmseqs_single_step_clustering and mmseqs_cluster_steps is not None:
        raise click.UsageError(
            "--mmseqs-cluster-steps cannot be used with "
            "--mmseqs-single-step-clustering."
        )
    config = VOTUClusterConfig(
        input_viruses=input_viruses.resolve(),
        output_dir=output_dir.resolve(),
        database_root=db_dir.resolve(),
        conda_environment_root=conda_env_dir.resolve(),
        threads=threads,
        checkv_remove_tmp=checkv_remove_tmp,
        checkv_filter_host_evidence=checkv_filter_host_evidence,
        checkv_require_viral_genes=checkv_require_viral_genes,
        checkv_provirus_policy=checkv_provirus_policy,
        checkv_region_min_length=checkv_region_min_length,
        checkv_min_completeness=checkv_min_completeness,
        checkv_remove_missing_completeness=checkv_remove_missing_completeness,
        checkv_max_contamination=checkv_max_contamination,
        checkv_allowed_qualities=checkv_allowed_qualities,
        mmseqs_min_seq_id=mmseqs_min_seq_id,
        mmseqs_coverage=mmseqs_coverage,
        mmseqs_cov_mode=mmseqs_cov_mode,
        mmseqs_cluster_mode=mmseqs_cluster_mode,
        mmseqs_evalue=mmseqs_evalue,
        mmseqs_cluster_reassign=mmseqs_cluster_reassign,
        mmseqs_sensitivity=mmseqs_sensitivity,
        mmseqs_kmer_size=mmseqs_kmer_size,
        mmseqs_max_seqs=mmseqs_max_seqs,
        mmseqs_seq_id_mode=mmseqs_seq_id_mode,
        mmseqs_min_aln_len=mmseqs_min_aln_len,
        mmseqs_cluster_steps=mmseqs_cluster_steps,
        mmseqs_single_step_clustering=mmseqs_single_step_clustering,
        mmseqs_split_memory_limit=mmseqs_split_memory_limit,
        mmseqs_db_load_mode=mmseqs_db_load_mode,
        mmseqs_mask_mode=mmseqs_mask_mode,
        mmseqs_mask_lower_case=mmseqs_mask_lower_case,
        mmseqs_verbosity=mmseqs_verbosity,
        keep_mmseqs_tmp=keep_mmseqs_tmp,
    )
    try:
        commands = run_votus_cluster(
            config,
            dry_run=dry_run,
            resume=resume,
            force=force,
        )
    except Exception as error:
        detailed_log = workflow_log_path(config)
        message = f"vOTU clustering failed: {error}"
        if detailed_log.is_file():
            message += f"\nDetailed log: {detailed_log}"
        raise click.ClickException(message) from error
    if dry_run:
        click.echo("vOTU clustering execution plan:")
        for command in commands:
            click.echo(f"  {command.display_command()}")
    else:
        if config.final_fasta.is_file() and config.final_fasta.stat().st_size == 0:
            click.echo("No viruses remain after CheckV filtering/curation. Status: completed-no-viruses.")
            click.echo(f"Empty result and diagnostic summary: {config.output_dir}")
            return
        click.echo(f"vOTU clustering completed: {config.final_fasta}")
        click.echo(f"Final CheckV summary: {config.final_quality_summary}")
