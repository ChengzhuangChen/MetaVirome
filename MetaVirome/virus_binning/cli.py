"""Command-line interface for vRhyme virus binning."""

from pathlib import Path

import click

from ..commands.module_command import CONTEXT_SETTINGS
from ..votus_mapping.workflow import (
    MAIN_RUN_VOTUS_MAPPING_PROFILE,
    VOTUSMappingConfig,
    parse_input_reads,
    run_votus_mapping,
)
from .workflow import (
    VirusBinningConfig,
    discover_votu_mapping_bams,
    parse_bam_inputs,
    run_virus_binning,
)


def _automatic_mapping_config(
    *, input_fasta, input_mode, reads, output_dir, conda_environment_root, threads
):
    read_pairs = tuple(parse_input_reads(reads))
    mapping_name = "viral_contig_mapping" if input_mode == "contigs" else "votu_mapping"
    return VOTUSMappingConfig(
        input_votus=input_fasta,
        read_pairs=read_pairs,
        output_dir=output_dir / mapping_name,
        conda_environment_root=conda_environment_root,
        threads=threads,
        sample_jobs=MAIN_RUN_VOTUS_MAPPING_PROFILE["sample_jobs"],
        bowtie2_preset=MAIN_RUN_VOTUS_MAPPING_PROFILE["bowtie2_preset"],
        sort_memory=MAIN_RUN_VOTUS_MAPPING_PROFILE["sort_memory"],
        sort_compression_level=MAIN_RUN_VOTUS_MAPPING_PROFILE["sort_compression_level"],
        bowtie2_no_unal=True,
        bowtie2_no_discordant=True,
        output_label="viral_contigs" if input_mode == "contigs" else "vOTUs",
        calculate_abundance=False,
    )


@click.command(
    name="virus-binning",
    short_help="Reconstruct viral genomes from curated contigs with vRhyme",
    context_settings=CONTEXT_SETTINGS,
    help=r"""
    Bin curated predicted viral scaffolds into viral metagenome-assembled genomes
    (vMAGs) with vRhyme.

    Binning requires scaffolds of at least 2000 bp. If none qualify, the tool
    is not started: auditable zero-bin outputs are published and contigs mode
    retains every input sequence in the unbinned genome catalog.

    The recommended input is the complete set of CheckV-curated viral contigs
    before species-level vOTU clustering, plus BAM files mapped against that
    exact FASTA. At least two or
    three BAM samples are recommended for coverage covariance, although vRhyme
    can operate with one sample. A vRhyme-format coverage table may be supplied
    instead of BAM files.

    MetaVirome follows the official vRhyme workflow. Unless --proteins and
    --genes are supplied together, vRhyme predicts ORFs with Prodigal. It then
    calculates coverage, compares sequence features, runs preset binning
    iterations, evaluates protein redundancy, and selects the best iteration.

    WORKFLOW:
      1. Resolve an explicit or automatic coverage source.
      2. When reads are supplied, create dedicated BAM files with Bowtie2 and
         samtools before starting vRhyme.
      3. Run vRhyme with BAM files or a vRhyme coverage table.
      4. Validate the dynamically numbered best-bin membership and summary.
      5. Publish fixed MetaVirome filenames for downstream modules.
      6. In contigs mode, retain one FASTA per genome and build separate
         short-link analysis and long-link CheckV representations.

    BAM INPUT:
      --bam-input may identify one BAM file or a directory. Directories are
      scanned only at the top level for *.bam files. The option may be repeated.
      The BAM reference IDs and SQ lengths must exactly match the input FASTA.
      Main-run
      creates dedicated coordinate-sorted BAMs for the curated viral contigs.
      vRhyme also accepts unsorted BAMs and prepares sorted/indexed copies.

    AUTOMATIC BAM INPUT:
      If neither --bam-input nor --coverage-table is supplied, --input-reads
      triggers dedicated Bowtie2/samtools mapping against the exact -i FASTA.
      Reads may be a directory or an R1,R2;R1,R2 expression. In votus mode,
      MetaVirome can instead discover BAM files below the sibling
      05_votu_mapping/bam directory. Use --votu-mapping-dir when the existing
      mapping output is outside the standard project layout. Automatic reuse
      requires a completed votus_mapping_run.json, matching vOTU FASTA content,
      and BAI indexes. Independently managed BAMs must be supplied with -b.

    COVERAGE TABLE INPUT:
      --coverage-table accepts the native vRhyme -c table. It is mutually
      exclusive with --bam-input. Read identity, end masking, and per-base
      outlier removal are not applicable to a precomputed coverage table.

    REQUIRED LAYOUT:
      --conda_env_dir/Virome-vRhyme
      --conda_env_dir/Virome-mapping   (only when BAM files are generated from reads)

    No MetaVirome database directory is required. MetaVirome invokes the
    environment by absolute prefix; users do not need to activate it manually.

    vRhyme enforces a minimum binning scaffold length of 2000 bp. In contigs
    mode, shorter curated viruses remain unbinned and enter the genome catalog.

    OUTPUT DIRECTORY POLICY:
      New output       Run without --resume or --force.
      Same configuration
                       Use --resume to skip fingerprint-verified steps.
      Changed settings Use --force or choose a new output directory.

    Detailed English diagnostics are written to logs/virus_binning.log. Raw
    vRhyme output is retained below vrhyme_results/. Every MetaVirome step also
    writes a raw .log and a machine-readable .log.json record.

    INPUT MODES:
      contigs  Recommended default. Input CheckV-curated viral contigs before
               vOTU clustering and publish a binned-plus-unbinned genome catalog.
      votus    Fast compatibility mode for an already dereplicated vOTUs.fasta.
               No post-binning genome catalog is generated.
    """,
    epilog=r"""
    BAM directory example:

      MetaVirome run virus-binning \
        --input-mode contigs \
        -i /path/to/02_votus_cluster/checkv_filter/filtered_viruses.fasta \
        -b /path/to/06_virus_binning/viral_contig_mapping/bam \
        -o /path/to/06_virus_binning \
        -t 20 \
        -c /path/to/MetaVirome_conda_environments

    Automatic BAM generation example:

      MetaVirome run virus-binning \
        --input-mode contigs \
        -i /path/to/02_votus_cluster/checkv_filter/filtered_viruses.fasta \
        -r /path/to/clean_reads \
        -o /path/to/06_virus_binning \
        -t 20 \
        -c /path/to/MetaVirome_conda_environments

    Fast vOTU compatibility example:

      MetaVirome run virus-binning \
        --input-mode votus \
        -i /path/to/02_votus_cluster/vOTUs.fasta \
        -o /path/to/06_virus_binning \
        -c /path/to/MetaVirome_conda_environments

      The vOTU example automatically searches for:
        /path/to/05_votu_mapping/bam/*.bam

    Canonical outputs:
      OUTPUT/vRhyme_best_bins.membership.tsv
      OUTPUT/vRhyme_best_bins.summary.tsv
      OUTPUT/vRhyme_best_bins_fasta/
      OUTPUT/viral_genome_catalog.fasta        (contigs mode)
      OUTPUT/viral_genome_catalog_checkv.fasta (contigs mode)
      OUTPUT/viral_genome_catalog_genomes/     (contigs mode)
      OUTPUT/viral_genome_catalog.membership.tsv (contigs mode)
      OUTPUT/viral_genome_catalog.summary.tsv    (contigs mode)
    """,
)
@click.option(
    "--input-contigs", "--input_votus", "--input-votus", "input_votus", "--input-viruses", "--input", "-i",
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Input viral contigs or vOTUs in .fa, .fna, or .fasta format.",
)
@click.option(
    "--input-mode",
    type=click.Choice(("contigs", "votus"), case_sensitive=False),
    default="contigs",
    show_default=True,
    help="Use curated pre-clustering contigs or already dereplicated vOTUs.",
)
@click.option(
    "--bam-input", "--bam", "--bam-dir", "-b",
    multiple=True,
    type=click.Path(exists=True, path_type=Path),
    metavar="BAM_OR_DIR",
    help="BAM file or top-level BAM directory; repeat for multiple locations.",
)
@click.option(
    "--coverage-table",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    default=None,
    help="Native vRhyme coverage table used instead of BAM input.",
)
@click.option(
    "--input_reads", "--input-reads", "--reads", "-r",
    default=None,
    metavar="READS_DIR_OR_PAIRS",
    help=(
        "Paired-end reads directory or R1,R2;R1,R2 expression used to generate "
        "BAM files automatically when no BAM or coverage table is supplied."
    ),
)
@click.option(
    "--votu-mapping-dir", "--mapping-dir",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    default=None,
    help=(
        "Existing votus-mapping output directory, or its bam subdirectory, used "
        "for automatic BAM discovery in votus mode."
    ),
)
@click.option(
    "--output_dir", "--out", "-o",
    required=True,
    type=click.Path(file_okay=False, path_type=Path),
    help="Output directory for raw and canonical vRhyme results.",
)
@click.option(
    "--threads", "-t",
    type=click.IntRange(min=1),
    default=8,
    show_default=True,
    help="Number of parallel vRhyme processes.",
)
@click.option(
    "--conda_env_dir", "-c",
    required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Parent directory containing the Virome-vRhyme Conda environment.",
)
@click.option(
    "--proteins",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    default=None,
    help="Optional Prodigal-style protein FASTA; requires --genes.",
)
@click.option(
    "--genes",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    default=None,
    help="Optional Prodigal-style nucleotide gene FASTA; requires --proteins.",
)
@click.option(
    "--min-scaffold-length", "-l",
    type=click.IntRange(min=2000),
    default=2000,
    show_default=True,
    help="Minimum vOTU length considered for vRhyme binning.",
)
@click.option(
    "--vrhyme-read-identity",
    type=click.FloatRange(0, 1),
    default=0.97,
    show_default=True,
    help="Minimum aligned-read identity used for coverage calculation.",
)
@click.option(
    "--vrhyme-mask",
    type=click.IntRange(min=0),
    default=150,
    show_default=True,
    help="Coverage bases masked at each scaffold end.",
)
@click.option(
    "--vrhyme-outliers",
    type=click.FloatRange(min=0),
    default=4.0,
    show_default=True,
    help="Coverage outlier standard deviations; 0 disables removal; BAM mode only.",
)
@click.option(
    "--vrhyme-bin-size",
    type=click.IntRange(min=2),
    default=2,
    show_default=True,
    help="Minimum number of scaffolds reported per bin.",
)
@click.option(
    "--vrhyme-iterations",
    type=click.IntRange(min=10, max=20),
    default=20,
    show_default=True,
    help="Number of immutable vRhyme binning presets to evaluate.",
)
@click.option(
    "--vrhyme-max-redundant-proteins", "--vrhyme-red",
    type=click.IntRange(min=0),
    default=50,
    show_default=True,
    help="Maximum redundant proteins allowed in a reported bin.",
)
@click.option(
    "--vrhyme-coverage-threshold",
    type=click.FloatRange(0, 1),
    default=0.80,
    show_default=True,
    help="Average coverage threshold for scaffold presence in a sample.",
)
@click.option(
    "--vrhyme-model",
    type=click.Choice(("hybrid", "ET", "NN"), case_sensitive=False),
    default="hybrid",
    show_default=True,
    help="vRhyme machine-learning model selection.",
)
@click.option(
    "--vrhyme-max-gc",
    type=click.FloatRange(0, 1),
    default=0.20,
    show_default=True,
    help="Maximum GC-distance prefilter.",
)
@click.option(
    "--vrhyme-min-kmer",
    type=click.FloatRange(0, 1),
    default=0.60,
    show_default=True,
    help="Minimum tetranucleotide-similarity prefilter.",
)
@click.option(
    "--vrhyme-max-edges",
    type=click.IntRange(min=1),
    default=None,
    help="Maximum network edges per node; unset retains the dynamic vRhyme default.",
)
@click.option(
    "--vrhyme-penalty-weight",
    type=click.FloatRange(0, 1),
    default=0.20,
    show_default=True,
    help="Cohen's d coverage-distance penalty weight.",
)
@click.option(
    "--vrhyme-penalty-number",
    type=click.IntRange(min=0),
    default=10,
    show_default=True,
    help="Maximum number of Cohen's d penalties.",
)
@click.option(
    "--vrhyme-refine-members",
    type=click.IntRange(min=2),
    default=4,
    show_default=True,
    help="Refine candidate bins containing at least this many members.",
)
@click.option(
    "--vrhyme-keep-circular",
    is_flag=True,
    help="Keep circular scaffolds in binning instead of excluding them pre-binning.",
)
@click.option(
    "--vrhyme-prefix",
    default="vRhyme_#__",
    show_default=True,
    metavar="TEXT_WITH_#",
    help="Prefix appended to binned scaffold names; # marks the bin number.",
)
@click.option(
    "--vrhyme-speed",
    is_flag=True,
    help="Allow extra numerical-library CPU threads beyond vRhyme process count.",
)
@click.option(
    "--catalog-linker-length",
    type=click.IntRange(min=1),
    default=10,
    show_default=True,
    help="Short N linker used only in the one-record analysis catalog.",
)
@click.option(
    "--checkv-linker-length",
    type=click.IntRange(min=1),
    default=1500,
    show_default=True,
    help="Long N linker used in the dedicated CheckV representation.",
)
@click.option("--dry-run", is_flag=True, help="Print the Conda execution plan without modifying outputs.")
@click.option("--resume", is_flag=True, help="Resume an identical run and skip verified steps.")
@click.option("--force", is_flag=True, help="Remove module-managed virus-binning outputs and restart.")
@click.pass_context
def virus_binning_cmd(ctx, **kwargs):
    """Run standalone vRhyme virus binning."""
    if kwargs["resume"] and kwargs["force"]:
        raise click.UsageError("--resume and --force cannot be used together.")
    if kwargs["bam_input"] and kwargs["coverage_table"] is not None:
        raise click.UsageError("--bam-input/-b and --coverage-table are mutually exclusive.")
    explicit_coverage = bool(kwargs["bam_input"]) or kwargs["coverage_table"] is not None
    if explicit_coverage and kwargs["input_reads"] is not None:
        raise click.UsageError(
            "--input-reads is used only for automatic BAM generation; do not combine it "
            "with --bam-input or --coverage-table."
        )
    if kwargs["votu_mapping_dir"] is not None and (
        explicit_coverage or kwargs["input_reads"] is not None
    ):
        raise click.UsageError(
            "--votu-mapping-dir cannot be combined with an explicit coverage source or reads."
        )
    input_mode = kwargs["input_mode"].lower()
    if kwargs["votu_mapping_dir"] is not None and input_mode != "votus":
        raise click.UsageError("--votu-mapping-dir is available only in votus mode.")
    if (kwargs["proteins"] is None) != (kwargs["genes"] is None):
        raise click.UsageError("--proteins and --genes must be provided together.")
    if (
        kwargs["coverage_table"] is not None
        and any(
            ctx.get_parameter_source(name) is click.core.ParameterSource.COMMANDLINE
            for name in ("vrhyme_read_identity", "vrhyme_mask", "vrhyme_outliers")
        )
    ):
        raise click.UsageError(
            "--vrhyme-read-identity, --vrhyme-mask, and --vrhyme-outliers "
            "are available only with BAM input."
        )
    try:
        input_fasta = kwargs["input_votus"].resolve()
        output_dir = kwargs["output_dir"].resolve()
        environment_root = kwargs["conda_env_dir"].resolve()
        coverage_table = (
            kwargs["coverage_table"].resolve() if kwargs["coverage_table"] else None
        )
        bam_files = parse_bam_inputs(kwargs["bam_input"]) if kwargs["bam_input"] else ()
        automatic_mapping = None
        mapping_commands = []
        bam_source = "user-provided BAM input" if bam_files else "coverage table"
        if not bam_files and coverage_table is None:
            if kwargs["input_reads"] is not None:
                automatic_mapping = _automatic_mapping_config(
                    input_fasta=input_fasta,
                    input_mode=input_mode,
                    reads=kwargs["input_reads"],
                    output_dir=output_dir,
                    conda_environment_root=environment_root,
                    threads=kwargs["threads"],
                )
                if not kwargs["dry_run"]:
                    missing_environments = [
                        path
                        for path in (
                            environment_root / "Virome-vRhyme",
                            automatic_mapping.environment,
                        )
                        if not path.is_dir()
                    ]
                    if missing_environments:
                        raise FileNotFoundError(
                            "Required Conda environments are missing before automatic mapping: "
                            + ", ".join(str(path) for path in missing_environments)
                        )
                mapping_commands = run_votus_mapping(
                    automatic_mapping,
                    dry_run=kwargs["dry_run"],
                    resume=kwargs["resume"],
                    force=kwargs["force"],
                )
                bam_files = tuple(
                    automatic_mapping.bam_dir / f"{pair.sample_id}.sorted.bam"
                    for pair in automatic_mapping.read_pairs
                )
                bam_source = f"automatically generated BAMs: {automatic_mapping.bam_dir}"
            elif input_mode == "votus":
                bam_files = discover_votu_mapping_bams(
                    input_fasta,
                    output_dir,
                    kwargs["votu_mapping_dir"],
                )
                bam_source = f"automatically discovered votus-mapping BAMs: {bam_files[0].parent}"
            else:
                raise click.UsageError(
                    "contigs mode requires --input-reads when neither --bam-input nor "
                    "--coverage-table is supplied."
                )
        model = kwargs["vrhyme_model"]
        model = model.lower() if model.lower() == "hybrid" else model.upper()
        config = VirusBinningConfig(
            input_votus=input_fasta,
            output_dir=output_dir,
            conda_environment_root=environment_root,
            bam_files=bam_files,
            coverage_table=coverage_table,
            threads=kwargs["threads"],
            proteins=(kwargs["proteins"].resolve() if kwargs["proteins"] else None),
            genes=(kwargs["genes"].resolve() if kwargs["genes"] else None),
            min_scaffold_length=kwargs["min_scaffold_length"],
            read_identity=kwargs["vrhyme_read_identity"],
            mask=kwargs["vrhyme_mask"],
            outliers=kwargs["vrhyme_outliers"],
            bin_size=kwargs["vrhyme_bin_size"],
            iterations=kwargs["vrhyme_iterations"],
            max_redundant_proteins=kwargs["vrhyme_max_redundant_proteins"],
            coverage_threshold=kwargs["vrhyme_coverage_threshold"],
            model=model,
            max_gc=kwargs["vrhyme_max_gc"],
            min_kmer=kwargs["vrhyme_min_kmer"],
            max_edges=kwargs["vrhyme_max_edges"],
            penalty_weight=kwargs["vrhyme_penalty_weight"],
            penalty_number=kwargs["vrhyme_penalty_number"],
            refine_members=kwargs["vrhyme_refine_members"],
            keep_circular=kwargs["vrhyme_keep_circular"],
            prefix=kwargs["vrhyme_prefix"],
            speed=kwargs["vrhyme_speed"],
            input_mode=input_mode,
            catalog_linker_length=kwargs["catalog_linker_length"],
            checkv_linker_length=kwargs["checkv_linker_length"],
        )
        commands = run_virus_binning(
            config,
            dry_run=kwargs["dry_run"],
            resume=kwargs["resume"],
            force=kwargs["force"],
            allow_missing_bams_in_dry_run=automatic_mapping is not None,
        )
    except (ValueError, OSError, RuntimeError) as error:
        raise click.ClickException(str(error)) from error

    if kwargs["dry_run"]:
        if mapping_commands:
            click.echo("automatic BAM-generation plan:")
            for command in mapping_commands:
                click.echo(f"[{command.name}] {command.display_command()}")
        click.echo("virus-binning execution plan:")
        for command in commands:
            click.echo(f"[{command.name}] {command.display_command()}")
    else:
        click.echo("Virus binning completed successfully.")
        click.echo(f"Coverage source: {bam_source}")
        click.echo(f"Canonical membership: {config.canonical_membership}")
        click.echo(f"Canonical summary: {config.canonical_summary}")
        click.echo(f"Canonical bins: {config.canonical_bins_dir}")
        if config.input_mode == "contigs":
            click.echo(f"Viral genome catalog: {config.viral_genome_catalog}")
            click.echo(f"CheckV-linked catalog: {config.checkv_linked_catalog}")
            click.echo(f"Per-genome catalog: {config.per_genome_catalog_dir}")
