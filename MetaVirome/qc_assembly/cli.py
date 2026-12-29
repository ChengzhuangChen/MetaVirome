"""Command-line interface for read QC and metagenome assembly."""

from pathlib import Path

import click

from ..commands.module_command import CONTEXT_SETTINGS
from ..votus_mapping.workflow import parse_input_reads
from .metaquast import discover_assemblies
from .workflow import QCAssemblyConfig, run_qc_assembly, workflow_log_path


@click.command(
    name="qc-assembly",
    short_help="Assemble paired reads or evaluate contigs with MetaQUAST",
    context_settings=CONTEXT_SETTINGS,
    help=r"""
    Quality-control paired-end metagenomic reads with fastp, then assemble each
    sample independently with MEGAHIT or metaSPAdes. MetaQUAST runs by default
    after all samples finish. Use --no-metaquast to skip assessment.
    Use -i instead of -r
    to assess existing FASTA files without running QC or assembly.
    Reference search and reference downloads are disabled.

    MEGAHIT is the default and recommended choice for large cohorts, complex
    communities, or limited memory. It is generally faster and more
    memory-efficient. metaSPAdes often performs a more computationally
    intensive multi-k assembly and is useful when assembly sensitivity is more
    important than runtime or memory use.

    The fastp defaults reproduce the supplied workflow: qualified bases use
    Phred 20 and reads shorter than 50 bp after filtering are discarded. The
    metaSPAdes defaults also reproduce that workflow: k-mers 21,33,55,77,
    300 GB memory limit, and --only-assembler. MEGAHIT uses its standard k-mer
    schedule, 90% of available memory, and a 200 bp output minimum unless the
    corresponding options are changed.

    
    WORKFLOW:
      1. Discover and validate all paired-end FASTQ samples.
      2. Run fastp and write clean reads plus HTML/JSON reports.
      3. Assemble each clean read pair with the selected assembler.
      4. Validate and publish one canonical contig FASTA per sample.
      5. Compare all assemblies in one MetaQUAST report by default.

    
    RECOMMENDED READS DIRECTORY INPUT:
      -r /path/to/raw_reads

    
    Example directory:
      raw_reads/
      |-- Sample1_R1.fastq.gz
      |-- Sample1_R2.fastq.gz
      |-- Sample2_R1_001.fastq.gz
      `-- Sample2_R2_001.fastq.gz

    Only the top directory level is scanned. Supported suffixes are .fastq,
    .fastq.gz, .fq, and .fq.gz. The legacy quoted R1,R2;R1,R2 syntax is also
    accepted. Spaces are not allowed around commas or semicolons.

    
    REQUIRED LAYOUT:
      --conda_env_dir/Virome-qc_assembly

    
    OUTPUT DIRECTORY POLICY:
      New output       Run without --resume or --force.
      Same configuration
                       Use --resume to skip fingerprint-verified steps.
      Changed settings Use --force or select a new output directory.

    Diagnostics are written to logs/qc_assembly.log or, with -i, to
    logs/metaquast_assessment.log. Every
    sample step also has a raw .log file and a machine-readable .log.json
    execution record.
    """,
    epilog=r"""
    Examples:

    
      MetaVirome run qc-assembly \
        -r /path/to/raw_reads \
        -o /path/to/00_qc_assembly \
        -c /path/to/MetaVirome_conda_environments \
        -t 20

    
      MetaVirome run qc-assembly \
        -r '/path/to/S1_R1.fastq.gz,/path/to/S1_R2.fastq.gz' \
        -o /path/to/00_qc_assembly \
        -c /path/to/MetaVirome_conda_environments \
        --assembler metaspades

    MetaVirome run qc-assembly -i examples/contigs.fasta -o assessment -c /path/to/envs

    Canonical contigs: OUTPUT_DIR/assembled_contigs/SAMPLE.contigs.fasta

    MetaQUAST reports: OUTPUT_DIR/metaquast/report.tsv and report.html
    """,
)
@click.option(
    "--input_reads", "--input-reads", "--reads", "-r",
    metavar="READS_DIR_OR_PAIRS",
    help=(
        "Reads directory containing paired *_R1.fastq[.gz] and "
        "*_R2.fastq[.gz] files (recommended), or R1,R2;R1,R2 input."
    ),
)
@click.option(
    "--input-contigs", "--input_contigs", "--contigs", "-i",
    type=click.Path(exists=True, path_type=Path),
    help="Assess a FASTA file or directory (.fa, .fasta, .fna) with MetaQUAST only. Excludes -r.",
)
@click.option(
    "--metaquast/--no-metaquast", default=True, show_default=True,
    help="Run MetaQUAST after assembly. Only reads input allows skipping assessment.",
)
@click.option(
    "--metaquast-min-contig", type=click.IntRange(min=1), default=None, show_default="500",
    help="Minimum contig length in bp for MetaQUAST statistics only.",
)
@click.option(
    "--output_dir", "--out", "-o",
    required=True,
    type=click.Path(file_okay=False, path_type=Path),
    help="Output directory for clean reads, reports, and assembled contigs.",
)
@click.option(
    "--conda_env_dir", "-c",
    required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Parent directory containing the Virome-qc_assembly environment.",
)
@click.option(
    "--assembler", "-a",
    type=click.Choice(("megahit", "metaspades")),
    default="megahit",
    show_default=True,
    help="Assembler used after fastp; MEGAHIT is the faster, lower-memory default.",
)
@click.option(
    "--threads", "-t",
    type=click.IntRange(min=1),
    default=20,
    show_default=True,
    help="Total CPU thread budget shared by concurrent samples.",
)
@click.option(
    "--sample-jobs",
    type=click.IntRange(min=1),
    default=None,
    metavar="INT",
    help="Concurrent sample pipelines; unset processes one assembly at a time.",
)
@click.option(
    "--fastp-qualified-quality-phred",
    type=click.IntRange(min=0, max=100),
    default=20,
    show_default=True,
    metavar="Q",
    help="Minimum Phred score for a base to be considered qualified.",
)
@click.option(
    "--fastp-length-required",
    type=click.IntRange(min=1),
    default=50,
    show_default=True,
    metavar="BP",
    help="Discard reads shorter than this length after trimming.",
)
@click.option(
    "--fastp-unqualified-percent-limit",
    type=click.IntRange(min=0, max=100),
    default=None,
    metavar="PERCENT",
    help="Maximum percentage of unqualified bases; unset uses fastp default.",
)
@click.option(
    "--fastp-n-base-limit",
    type=click.IntRange(min=0),
    default=None,
    metavar="INT",
    help="Maximum allowed N bases per read; unset uses fastp default.",
)
@click.option(
    "--fastp-average-qual",
    type=click.IntRange(min=0, max=100),
    default=None,
    metavar="Q",
    help="Minimum average read quality; unset uses fastp default (disabled).",
)
@click.option(
    "--fastp-detect-adapter-for-pe",
    is_flag=True,
    help="Enable explicit paired-end adapter sequence detection.",
)
@click.option(
    "--fastp-correction",
    is_flag=True,
    help="Enable overlap-based base correction for paired-end reads.",
)
@click.option(
    "--fastp-low-complexity-filter",
    is_flag=True,
    help="Enable fastp low-complexity read filtering.",
)
@click.option(
    "--fastp-complexity-threshold",
    type=click.IntRange(min=0, max=100),
    default=30,
    show_default=True,
    metavar="PERCENT",
    help="Complexity threshold used when low-complexity filtering is enabled.",
)
@click.option("--fastp-trim-front1", type=click.IntRange(min=0), default=0, show_default=True, metavar="BP", help="Trim bases from the R1 front.")
@click.option("--fastp-trim-front2", type=click.IntRange(min=0), default=0, show_default=True, metavar="BP", help="Trim bases from the R2 front.")
@click.option("--fastp-trim-tail1", type=click.IntRange(min=0), default=0, show_default=True, metavar="BP", help="Trim bases from the R1 tail.")
@click.option("--fastp-trim-tail2", type=click.IntRange(min=0), default=0, show_default=True, metavar="BP", help="Trim bases from the R2 tail.")
@click.option(
    "--megahit-memory",
    default="0.9",
    show_default=True,
    metavar="FRACTION_OR_BYTES",
    help="MEGAHIT memory limit: fraction 0-1 or an absolute byte count.",
)
@click.option(
    "--megahit-min-contig-len",
    type=click.IntRange(min=1),
    default=200,
    show_default=True,
    metavar="BP",
    help="Minimum contig length emitted by MEGAHIT.",
)
@click.option(
    "--megahit-preset",
    type=click.Choice(("meta-sensitive", "meta-large")),
    default=None,
    help="Optional MEGAHIT preset; meta-large targets highly complex communities.",
)
@click.option(
    "--megahit-k-list",
    default=None,
    metavar="ODD_KMERS",
    help="Custom increasing comma-separated odd k-mers; incompatible with --megahit-preset.",
)
@click.option(
    "--megahit-min-count",
    type=click.IntRange(min=1),
    default=None,
    metavar="INT",
    help="Minimum multiplicity for solid k-mers; unset uses MEGAHIT default.",
)
@click.option("--megahit-kmin-1pass", is_flag=True, help="Build the smallest-k graph in one pass to reduce peak memory.")
@click.option("--megahit-no-mercy", is_flag=True, help="Recover low-depth k-mers while assembling complex regions.")
@click.option(
    "--metaspades-k",
    default="21,33,55,77",
    show_default=True,
    metavar="ODD_KMERS",
    help="Increasing comma-separated odd k-mer sizes for metaSPAdes.",
)
@click.option(
    "--metaspades-memory-gb",
    type=click.IntRange(min=1),
    default=300,
    show_default=True,
    metavar="GB",
    help="metaSPAdes RAM limit in gigabytes.",
)
@click.option(
    "--metaspades-only-assembler/--metaspades-error-correction",
    default=True,
    show_default=True,
    help="Skip read error correction as in the supplied workflow, or enable it.",
)
@click.option(
    "--keep-assembler-tmp",
    is_flag=True,
    help="MEGAHIT only: retain intermediate assembly files.",
)
@click.option("--dry-run", is_flag=True, help="Print the planned Conda commands without running tools.")
@click.option("--resume", is_flag=True, help="Resume an identical run and skip fingerprint-verified steps.")
@click.option("--force", is_flag=True, help="Remove only module-managed outputs and restart.")
def qc_assembly_cmd(
    input_reads,
    input_contigs,
    metaquast,
    metaquast_min_contig,
    output_dir,
    conda_env_dir,
    assembler,
    threads,
    sample_jobs,
    fastp_qualified_quality_phred,
    fastp_length_required,
    fastp_unqualified_percent_limit,
    fastp_n_base_limit,
    fastp_average_qual,
    fastp_detect_adapter_for_pe,
    fastp_correction,
    fastp_low_complexity_filter,
    fastp_complexity_threshold,
    fastp_trim_front1,
    fastp_trim_front2,
    fastp_trim_tail1,
    fastp_trim_tail2,
    megahit_memory,
    megahit_min_contig_len,
    megahit_preset,
    megahit_k_list,
    megahit_min_count,
    megahit_kmin_1pass,
    megahit_no_mercy,
    metaspades_k,
    metaspades_memory_gb,
    metaspades_only_assembler,
    keep_assembler_tmp,
    dry_run,
    resume,
    force,
):
    """Run standalone paired-end read QC and assembly."""
    if resume and force:
        raise click.UsageError("--resume and --force cannot be used together.")
    if bool(input_reads) == bool(input_contigs):
        raise click.UsageError("Supply exactly one of -r/--reads or -i/--contigs.")
    if not metaquast and input_contigs:
        raise click.UsageError("--no-metaquast cannot be used with -i/--contigs.")
    if not metaquast and metaquast_min_contig is not None:
        raise click.UsageError("--metaquast-min-contig cannot be used with --no-metaquast.")
    try:
        read_pairs = parse_input_reads(input_reads) if input_reads else ()
        config = QCAssemblyConfig(
            read_pairs=tuple(read_pairs),
            input_contigs=discover_assemblies(input_contigs) if input_contigs else (),
            metaquast=metaquast,
            metaquast_min_contig=metaquast_min_contig or 500,
            output_dir=output_dir.resolve(),
            conda_environment_root=conda_env_dir.resolve(),
            assembler=assembler,
            threads=threads,
            sample_jobs=sample_jobs,
            fastp_qualified_quality_phred=fastp_qualified_quality_phred,
            fastp_length_required=fastp_length_required,
            fastp_unqualified_percent_limit=fastp_unqualified_percent_limit,
            fastp_n_base_limit=fastp_n_base_limit,
            fastp_average_qual=fastp_average_qual,
            fastp_detect_adapter_for_pe=fastp_detect_adapter_for_pe,
            fastp_correction=fastp_correction,
            fastp_low_complexity_filter=fastp_low_complexity_filter,
            fastp_complexity_threshold=fastp_complexity_threshold,
            fastp_trim_front1=fastp_trim_front1,
            fastp_trim_front2=fastp_trim_front2,
            fastp_trim_tail1=fastp_trim_tail1,
            fastp_trim_tail2=fastp_trim_tail2,
            megahit_memory=megahit_memory,
            megahit_min_contig_len=megahit_min_contig_len,
            megahit_preset=megahit_preset,
            megahit_k_list=megahit_k_list,
            megahit_min_count=megahit_min_count,
            megahit_kmin_1pass=megahit_kmin_1pass,
            megahit_no_mercy=megahit_no_mercy,
            keep_assembler_tmp=keep_assembler_tmp,
            metaspades_k=metaspades_k,
            metaspades_memory_gb=metaspades_memory_gb,
            metaspades_only_assembler=metaspades_only_assembler,
        )
        commands = run_qc_assembly(
            config,
            dry_run=dry_run,
            resume=resume,
            force=force,
        )
    except Exception as error:
        detailed_log = output_dir.resolve() / "logs" / ("metaquast_assessment.log" if input_contigs else "qc_assembly.log")
        message = f"qc-assembly failed: {error}"
        if detailed_log.is_file():
            message += f"\nDetailed log: {detailed_log}"
        raise click.ClickException(message) from error

    if dry_run:
        click.echo("qc-assembly execution plan:")
        for command in commands:
            click.echo(f"  {command.display_command()}")
    else:
        if config.read_pairs:
            click.echo(f"qc-assembly completed: {config.assembled_contigs_dir}")
        if config.metaquast:
            click.echo(f"MetaQUAST reports: {config.output_dir / 'metaquast'}")
        click.echo(f"Detailed log: {workflow_log_path(config)}")
