"""Command-line interface for paired-end read mapping to vOTUs."""

from pathlib import Path

import click

from ..commands.module_command import CONTEXT_SETTINGS
from .workflow import (
    VOTUSMappingConfig,
    parse_input_reads,
    run_votus_mapping,
    workflow_log_path,
)


@click.command(
    name="votus-mapping",
    short_help="Map paired-end reads to vOTUs and calculate abundance",
    context_settings=CONTEXT_SETTINGS,
    help=r"""
    Map metagenomic paired-end reads to a vOTU reference with Bowtie2, create
    coordinate-sorted and indexed BAM files with samtools, and calculate
    per-vOTU abundance with CoverM contig mode.

    The recommended reference is vOTUs.fasta produced by the preceding
    votus-cluster module. All tools are resolved from one mapping Conda
    environment; no database directory is required.

    
    WORKFLOW:
      1. Build one reusable Bowtie2 index for the input vOTUs.
      2. Map each paired-end sample and coordinate-sort its BAM file.
      3. Create a BAM index and samtools flagstat report for every sample.
      4. Run CoverM on all verified BAM files and publish one abundance table.

    RECOMMENDED READS DIRECTORY INPUT:

    
      -r /path/to/reads_directory

    \b
    Example directory:
      reads_directory/
      |-- Sample1_R1.fastq.gz
      |-- Sample1_R2.fastq.gz
      |-- Sample2_R1_001.fastq.gz
      `-- Sample2_R2_001.fastq.gz

    Only the top directory level is scanned. Supported suffixes are .fastq,
    .fastq.gz, .fq, and .fq.gz. Recognized mate markers are _R1/_R2,
    _R1_001/_R2_001, .1/.2,
    and -1/-2. Every FASTQ must belong to exactly one complete pair. Orphaned,
    duplicate, empty, or unrecognized FASTQ files stop the workflow before any
    external tool starts and are listed in the error message.

    The legacy quoted R1,R2;R1,R2 form is also accepted.

    The default mapping profile uses Bowtie2 --very-sensitive and CoverM rpkm
    plus tpm. Multiple samples can run concurrently within the total --threads
    budget, and Bowtie2 output is streamed directly to samtools sort without an
    intermediate SAM file. TPM is the normalized per-vOTU abundance measure;
    RPKM is also retained for comparison. CoverM thresholds are applied while
    calculating abundance and do not rewrite the BAM files.

    
    REQUIRED LAYOUT:
      --conda_env_dir/Virome-mapping

    
    OUTPUT DIRECTORY POLICY:
      New output       Run without --resume or --force.
      Same configuration
                       Use --resume to skip fingerprint-verified steps.
      Changed settings Use --force or select a new output directory.

    --resume verifies the vOTU reference, read-file metadata, environment
    packages, parameters, and completed outputs. --force removes only paths
    managed by this module. The two options are mutually exclusive.

    Detailed English diagnostics are written to logs/votus_mapping.log. Each
    step also has a raw .log file and a machine-readable .log.json record.
    """,
    epilog=r"""
    Example:

    
      MetaVirome run votus-mapping \
        -i /path/to/02_votus_cluster/vOTUs.fasta \
        -r /path/to/clean_reads \
        -o /path/to/05_votu_mapping \
        -t 20 \
        -c /path/to/MetaVirome_conda_environments

    Canonical abundance table: OUTPUT_DIR/vOTU_abundance_rpkm_tpm.tsv
    """,
)
@click.option(
    "--input_votus", "--input-votus", "--input", "-i",
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Input vOTU reference in .fa, .fna, or .fasta format.",
)
@click.option(
    "--input_reads", "--input-reads", "--reads", "-r",
    required=True,
    metavar="READS_DIR_OR_PAIRS",
    help=(
        "Reads directory containing paired *_R1.fastq[.gz] and "
        "*_R2.fastq[.gz] files (recommended), or legacy R1,R2;R1,R2 input."
    ),
)
@click.option(
    "--output_dir", "--out", "-o",
    required=True,
    type=click.Path(file_okay=False, path_type=Path),
    help="Output directory for indexes, BAM files, statistics, and abundance.",
)
@click.option(
    "--threads", "-t",
    type=click.IntRange(min=1),
    default=8,
    show_default=True,
    help="Total thread budget and the number of threads used by CoverM.",
)
@click.option(
    "--conda_env_dir", "-c",
    required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Parent directory containing the Virome-mapping Conda environment.",
)
@click.option(
    "--sample-jobs",
    type=click.IntRange(min=1),
    default=None,
    metavar="INT",
    help="Concurrent samples; unset automatically uses up to four within --threads.",
)
@click.option(
    "--bowtie2-threads",
    type=click.IntRange(min=1),
    default=None,
    metavar="INT",
    help="Bowtie2 threads per concurrent sample; unset allocates automatically.",
)
@click.option(
    "--samtools-threads",
    type=click.IntRange(min=0),
    default=None,
    metavar="INT",
    help="samtools additional threads per concurrent sample; unset allocates automatically.",
)
@click.option(
    "--sort-memory",
    default="4G",
    show_default=True,
    metavar="SIZE",
    help="Approximate samtools sort memory per thread, for example 1G or 768M.",
)
@click.option(
    "--sort-compression-level",
    type=click.IntRange(min=0, max=9),
    default=None,
    help="BAM compression level 0-9; unset uses the samtools default.",
)
@click.option(
    "--bowtie2-index-offrate",
    type=click.IntRange(min=0),
    default=None,
    metavar="INT",
    help="Bowtie2 index SA sampling rate; unset uses bowtie2-build default.",
)
@click.option(
    "--bowtie2-preset",
    type=click.Choice(("very-fast", "fast", "sensitive", "very-sensitive")),
    default="very-sensitive",
    show_default=True,
    help="Bowtie2 preset for paired-end alignment.",
)
@click.option(
    "--bowtie2-orientation",
    type=click.Choice(("fr", "rf", "ff")),
    default="fr",
    show_default=True,
    help="Expected paired-end mate orientation.",
)
@click.option(
    "--bowtie2-local/--bowtie2-end-to-end",
    default=False,
    show_default=True,
    help="Use local alignment or the default end-to-end alignment mode.",
)
@click.option(
    "--bowtie2-dovetail",
    is_flag=True,
    help="Treat dovetailing mates as concordant.",
)
@click.option(
    "--bowtie2-no-contain",
    is_flag=True,
    help="Treat a mate contained within the other as non-concordant.",
)
@click.option(
    "--bowtie2-no-overlap",
    is_flag=True,
    help="Treat overlapping mates as non-concordant.",
)
@click.option(
    "--bowtie2-no-mixed",
    is_flag=True,
    help="Disable unpaired fallback when a concordant/discordant pair is absent.",
)
@click.option(
    "--bowtie2-no-discordant",
    is_flag=True,
    help="Disable discordant paired-end alignments.",
)
@click.option(
    "--bowtie2-min-insert",
    type=click.IntRange(min=0),
    default=None,
    metavar="INT",
    help="Minimum valid paired-end fragment length (-I); unset uses Bowtie2 default.",
)
@click.option(
    "--bowtie2-max-insert",
    type=click.IntRange(min=1),
    default=None,
    metavar="INT",
    help="Maximum valid paired-end fragment length (-X); unset uses Bowtie2 default.",
)
@click.option(
    "--bowtie2-k",
    type=click.IntRange(min=1),
    default=None,
    metavar="INT",
    help="Report up to this many alignments per read; unset uses Bowtie2 default.",
)
@click.option(
    "--bowtie2-seed",
    type=int,
    default=None,
    metavar="INT",
    help="Bowtie2 pseudo-random seed; unset uses the installed tool default.",
)
@click.option(
    "--bowtie2-score-min",
    default=None,
    metavar="F,B,A",
    help="Minimum-score function, for example L,-0.6,-0.6.",
)
@click.option(
    "--bowtie2-trim5",
    type=click.IntRange(min=0),
    default=0,
    show_default=True,
    help="Trim this many bases from the 5-prime end of each read.",
)
@click.option(
    "--bowtie2-trim3",
    type=click.IntRange(min=0),
    default=0,
    show_default=True,
    help="Trim this many bases from the 3-prime end of each read.",
)
@click.option(
    "--bowtie2-no-unal",
    is_flag=True,
    help="Suppress unaligned reads in BAM output to reduce file size.",
)
@click.option(
    "--coverm-methods",
    default="rpkm,tpm",
    show_default=True,
    metavar="METHODS",
    help=(
        "Comma-separated CoverM contig methods: mean, trimmed_mean, "
        "coverage_histogram, covered_fraction, covered_bases, variance, "
        "length, count, metabat, reads_per_base, anir, rpkm, or tpm."
    ),
)
@click.option(
    "--coverm-min-read-aligned-length",
    type=click.IntRange(min=0),
    default=None,
    metavar="BASES",
    help="Exclude reads with fewer aligned bases; unset uses CoverM default.",
)
@click.option(
    "--coverm-min-mapq",
    type=click.IntRange(min=0, max=254),
    default=None,
    metavar="INT",
    help=(
        "Minimum alignment MAPQ (0-254); unset uses CoverM default. "
        "At 0, alignments with MAPQ 255 remain excluded by CoverM."
    ),
)
@click.option(
    "--coverm-min-read-percent-identity",
    type=click.FloatRange(0, 100),
    default=None,
    metavar="PERCENT",
    help="Minimum overall read identity used for abundance calculation.",
)
@click.option(
    "--coverm-min-read-aligned-percent",
    type=click.FloatRange(0, 100),
    default=None,
    metavar="PERCENT",
    help="Minimum percentage of each read that must be aligned.",
)
@click.option(
    "--coverm-min-read-aligned-length-pair",
    type=click.IntRange(min=0),
    default=None,
    metavar="BASES",
    help="Minimum aligned bases summed across a pair; implies proper pairs.",
)
@click.option(
    "--coverm-min-read-percent-identity-pair",
    type=click.FloatRange(0, 100),
    default=None,
    metavar="PERCENT",
    help="Minimum overall percent identity across a read pair; implies proper pairs.",
)
@click.option(
    "--coverm-min-read-aligned-percent-pair",
    type=click.FloatRange(0, 100),
    default=None,
    metavar="PERCENT",
    help="Minimum aligned percentage across a read pair; implies proper pairs.",
)
@click.option(
    "--coverm-trim-min",
    type=click.FloatRange(0, 100),
    default=None,
    metavar="PERCENT",
    help="Lower percentile removed by CoverM trimmed_mean; unset uses 5.",
)
@click.option(
    "--coverm-trim-max",
    type=click.FloatRange(0, 100),
    default=None,
    metavar="PERCENT",
    help="Upper percentile retained by CoverM trimmed_mean; unset uses 95.",
)
@click.option(
    "--coverm-proper-pairs-only",
    is_flag=True,
    help="Use only alignments marked as proper pairs.",
)
@click.option(
    "--coverm-exclude-supplementary",
    is_flag=True,
    help="Exclude supplementary alignments from abundance calculation.",
)
@click.option(
    "--coverm-include-secondary",
    is_flag=True,
    help="Include secondary alignments; CoverM excludes them by default.",
)
@click.option(
    "--coverm-min-covered-fraction",
    type=click.FloatRange(0, 1),
    default=None,
    metavar="FRACTION",
    help="Report contigs below this covered fraction as zero abundance.",
)
@click.option(
    "--coverm-contig-end-exclusion",
    type=click.IntRange(min=0),
    default=None,
    metavar="BASES",
    help="Bases excluded from both contig ends; unset uses CoverM default (75).",
)
@click.option(
    "--coverm-output-format",
    type=click.Choice(("dense", "sparse")),
    default="dense",
    show_default=True,
    help="Shape of the CoverM abundance table.",
)
@click.option(
    "--coverm-no-zeros",
    is_flag=True,
    help="Omit vOTUs with zero abundance from the CoverM table.",
)
@click.option("--dry-run", is_flag=True, help="Print the execution plan without creating outputs.")
@click.option("--resume", is_flag=True, help="Resume an identical run and skip verified steps.")
@click.option("--force", is_flag=True, help="Remove module-managed outputs and restart.")
def votus_mapping_cmd(
    input_votus,
    input_reads,
    output_dir,
    threads,
    conda_env_dir,
    sample_jobs,
    bowtie2_threads,
    samtools_threads,
    sort_memory,
    sort_compression_level,
    bowtie2_index_offrate,
    bowtie2_preset,
    bowtie2_orientation,
    bowtie2_local,
    bowtie2_dovetail,
    bowtie2_no_contain,
    bowtie2_no_overlap,
    bowtie2_no_mixed,
    bowtie2_no_discordant,
    bowtie2_min_insert,
    bowtie2_max_insert,
    bowtie2_k,
    bowtie2_seed,
    bowtie2_score_min,
    bowtie2_trim5,
    bowtie2_trim3,
    bowtie2_no_unal,
    coverm_methods,
    coverm_min_read_aligned_length,
    coverm_min_mapq,
    coverm_min_read_percent_identity,
    coverm_min_read_aligned_percent,
    coverm_min_read_aligned_length_pair,
    coverm_min_read_percent_identity_pair,
    coverm_min_read_aligned_percent_pair,
    coverm_trim_min,
    coverm_trim_max,
    coverm_proper_pairs_only,
    coverm_exclude_supplementary,
    coverm_include_secondary,
    coverm_min_covered_fraction,
    coverm_contig_end_exclusion,
    coverm_output_format,
    coverm_no_zeros,
    dry_run,
    resume,
    force,
):
    """Run the standalone vOTU read-mapping workflow."""
    if resume and force:
        raise click.UsageError("--resume and --force cannot be used together.")
    try:
        read_pairs = parse_input_reads(input_reads)
        config = VOTUSMappingConfig(
            input_votus=input_votus.resolve(),
            read_pairs=tuple(read_pairs),
            output_dir=output_dir.resolve(),
            conda_environment_root=conda_env_dir.resolve(),
            threads=threads,
            sample_jobs=sample_jobs,
            bowtie2_threads=bowtie2_threads,
            samtools_threads=samtools_threads,
            sort_memory=sort_memory,
            sort_compression_level=sort_compression_level,
            bowtie2_index_offrate=bowtie2_index_offrate,
            bowtie2_preset=bowtie2_preset,
            bowtie2_orientation=bowtie2_orientation,
            bowtie2_local=bowtie2_local,
            bowtie2_dovetail=bowtie2_dovetail,
            bowtie2_no_contain=bowtie2_no_contain,
            bowtie2_no_overlap=bowtie2_no_overlap,
            bowtie2_no_mixed=bowtie2_no_mixed,
            bowtie2_no_discordant=bowtie2_no_discordant,
            bowtie2_min_insert=bowtie2_min_insert,
            bowtie2_max_insert=bowtie2_max_insert,
            bowtie2_k=bowtie2_k,
            bowtie2_seed=bowtie2_seed,
            bowtie2_score_min=bowtie2_score_min,
            bowtie2_trim5=bowtie2_trim5,
            bowtie2_trim3=bowtie2_trim3,
            bowtie2_no_unal=bowtie2_no_unal,
            coverm_methods=coverm_methods,
            coverm_min_read_aligned_length=coverm_min_read_aligned_length,
            coverm_min_mapq=coverm_min_mapq,
            coverm_min_read_percent_identity=coverm_min_read_percent_identity,
            coverm_min_read_aligned_percent=coverm_min_read_aligned_percent,
            coverm_min_read_aligned_length_pair=coverm_min_read_aligned_length_pair,
            coverm_min_read_percent_identity_pair=coverm_min_read_percent_identity_pair,
            coverm_min_read_aligned_percent_pair=coverm_min_read_aligned_percent_pair,
            coverm_trim_min=coverm_trim_min,
            coverm_trim_max=coverm_trim_max,
            coverm_proper_pairs_only=coverm_proper_pairs_only,
            coverm_exclude_supplementary=coverm_exclude_supplementary,
            coverm_include_secondary=coverm_include_secondary,
            coverm_min_covered_fraction=coverm_min_covered_fraction,
            coverm_contig_end_exclusion=coverm_contig_end_exclusion,
            coverm_output_format=coverm_output_format,
            coverm_no_zeros=coverm_no_zeros,
        )
        commands = run_votus_mapping(
            config,
            dry_run=dry_run,
            resume=resume,
            force=force,
        )
    except Exception as error:
        detailed_log = output_dir.resolve() / "logs" / "votus_mapping.log"
        message = f"vOTU mapping failed: {error}"
        if detailed_log.is_file():
            message += f"\nDetailed log: {detailed_log}"
        raise click.ClickException(message) from error

    if dry_run:
        click.echo("vOTU mapping execution plan:")
        for command in commands:
            click.echo(f"  {command.display_command()}")
    else:
        click.echo(f"vOTU mapping completed: {config.abundance_table}")
        click.echo(f"Sorted BAM directory: {config.bam_dir}")
