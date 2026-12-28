"""Command-line interface for vOTU taxonomy classification."""

from pathlib import Path

import click

from ..commands.module_command import CONTEXT_SETTINGS
from .workflow import (
    TaxonomyClassificationConfig,
    run_taxonomy_classification,
    workflow_log_path,
)


@click.command(
    name="tax-classification",
    short_help="Assign taxonomy to vOTU representative sequences",
    context_settings=CONTEXT_SETTINGS,
    help=r"""
    Assign viral taxonomy to the vOTUs.fasta produced by votus-cluster.

    METHOD=integrated is the MetaVirome multi-evidence workflow and the default
    used by main-run. It combines RefSeq viral-protein similarity, marker VOGs,
    vContact2 reference-network evidence, and current geNomad taxonomy. For each
    vOTU, the deepest supported lineage is selected; evidence priority resolves
    ties only.

    METHOD=genomad runs the current geNomad annotate module and converts its
    taxonomy output into the same canonical MetaVirome tables. This mode does
    not run DIAMOND, HMMER, or vContact2.

    The integrated workflow is implemented by MetaVirome and produces stable,
    auditable evidence and canonical taxonomy tables.

    Required database layout:
      integrated: DB_DIR/Tax_db and DB_DIR/geNomad_db
      genomad:    DB_DIR/geNomad_db only

    Required integrated-mode environments:
      CONDA_ENV_DIR/Virome-Tax
      CONDA_ENV_DIR/Virome-vContact2
      CONDA_ENV_DIR/Virome-geNomad

    Detailed English logs are written below OUTPUT_DIR/logs.
    """,
    epilog=r"""
    Example:

      MetaVirome run tax-classification \
        -i /path/to/02_votus_cluster/vOTUs.fasta \
        -o /path/to/03_taxonomy_classification \
        -m integrated -t 20 \
        -d /path/to/MetaVirome_db \
        -c /path/to/MetaVirome_conda_environments

    Canonical output: OUTPUT_DIR/vOTU_taxonomy.tsv
    """,
)
@click.option(
    "--input_votus", "--input-votus", "--input", "-i",
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Input vOTU nucleotide FASTA from votus-cluster.",
)
@click.option(
    "--output_dir", "--out", "-o",
    required=True,
    type=click.Path(file_okay=False, path_type=Path),
    help="Output directory for taxonomy evidence and canonical results.",
)
@click.option(
    "--method", "--methods", "-m",
    type=click.Choice(("integrated", "genomad"), case_sensitive=False),
    default="integrated",
    show_default=True,
    help="Taxonomy method: MetaVirome multi-evidence integration or geNomad only.",
)
@click.option(
    "--threads", "-t", type=click.IntRange(min=1), default=8,
    show_default=True, help="Number of threads for geNomad, DIAMOND, HMMER, and vContact2.",
)
@click.option(
    "--db_dir", "--db", "-d", required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="MetaVirome database root containing taxonomy and geNomad databases.",
)
@click.option(
    "--conda_env_dir", "-c", required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Parent directory containing the dedicated MetaVirome Conda environments.",
)
@click.option(
    "--genomad-splits", type=click.IntRange(min=0), default=0,
    show_default=True, help="Number of geNomad marker-database splits; higher values reduce memory use.",
)
@click.option(
    "--genomad-sensitivity", type=click.FloatRange(min=0), default=4.2,
    show_default=True, help="geNomad annotate MMseqs2 marker-search sensitivity.",
)
@click.option(
    "--genomad-evalue", type=click.FloatRange(min=0, min_open=True),
    default=1e-3, show_default=True, help="Maximum geNomad marker-search E-value.",
)
@click.option(
    "--genomad-lenient-taxonomy", is_flag=True,
    help="Allow geNomad assignments below family rank using its current official option.",
)
@click.option(
    "--genomad-full-ictv-lineage", is_flag=True,
    help="Request all ICTV ranks from geNomad; MetaVirome retains the eight canonical major ranks.",
)
@click.option(
    "--genomad-use-minimal-db", is_flag=True,
    help="Use geNomad's smaller marker database with reduced sensitivity.",
)
@click.option(
    "--genomad-cleanup", is_flag=True,
    help="Ask geNomad annotate to remove intermediate files after completion.",
)
@click.option(
    "--genomad-verbose/--genomad-quiet", default=True, show_default=True,
    help="Enable or suppress geNomad's own execution messages in the step log.",
)
@click.option(
    "--refseq-evalue", type=click.FloatRange(min=0, min_open=True),
    default=1e-5, show_default=True, help="Maximum DIAMOND E-value for RefSeq viral proteins.",
)
@click.option(
    "--refseq-query-cover", type=click.FloatRange(0, 100), default=50.0,
    show_default=True, help="Minimum DIAMOND query coverage percentage.",
)
@click.option(
    "--refseq-subject-cover", type=click.FloatRange(0, 100), default=50.0,
    show_default=True, help="Minimum DIAMOND subject coverage percentage.",
)
@click.option(
    "--refseq-max-targets", type=click.IntRange(min=1), default=10000,
    show_default=True, help="Maximum DIAMOND target sequences reported per protein.",
)
@click.option(
    "--refseq-sensitivity",
    type=click.Choice(
        ("default", "faster", "fast", "mid-sensitive", "sensitive",
         "more-sensitive", "very-sensitive", "ultra-sensitive"),
        case_sensitive=False,
    ),
    default="default", show_default=True,
    help="DIAMOND search sensitivity preset; default adds no sensitivity flag.",
)
@click.option(
    "--refseq-min-identity", type=click.FloatRange(0, 100), default=None,
    metavar="PERCENT", help="Optional minimum DIAMOND amino-acid identity percentage.",
)
@click.option(
    "--refseq-top", type=click.FloatRange(0, 100), default=None,
    metavar="PERCENT",
    help="Report hits within this percentage of the best DIAMOND score; overrides max targets.",
)
@click.option(
    "--refseq-block-size", type=click.FloatRange(min=0, min_open=True), default=None,
    metavar="BILLIONS", help="Optional DIAMOND block size for memory/performance tuning.",
)
@click.option(
    "--refseq-index-chunks", type=click.IntRange(min=1), default=None,
    metavar="N", help="Optional number of DIAMOND index chunks.",
)
@click.option(
    "--refseq-matrix",
    type=click.Choice(
        ("BLOSUM45", "BLOSUM50", "BLOSUM62", "BLOSUM80", "BLOSUM90",
         "PAM30", "PAM70", "PAM250"),
        case_sensitive=False,
    ),
    default="BLOSUM62", show_default=True, help="DIAMOND amino-acid scoring matrix.",
)
@click.option(
    "--refseq-min-protein-fraction", type=click.FloatRange(0, 1), default=0.30,
    show_default=True, help="Minimum fraction of a vOTU's proteins with RefSeq best hits.",
)
@click.option(
    "--refseq-min-consensus", type=click.FloatRange(0, 1), default=0.50,
    show_default=True, help="Minimum fraction supporting the dominant RefSeq lineage.",
)
@click.option(
    "--vog-report-evalue", type=click.FloatRange(min=0, min_open=True),
    default=0.01, show_default=True, help="HMMER reporting E-value used for marker VOG search.",
)
@click.option(
    "--vog-hit-evalue", type=click.FloatRange(min=0, min_open=True),
    default=1e-5, show_default=True, help="Maximum E-value retained for a marker VOG hit.",
)
@click.option(
    "--vog-min-bitscore", type=float, default=40.0, show_default=True,
    help="Minimum full-sequence HMMER bit score retained for marker VOG evidence.",
)
@click.option(
    "--vog-max-sensitivity", is_flag=True,
    help="Use HMMER --max for maximum sensitivity at a substantial speed cost.",
)
@click.option(
    "--vog-disable-bias-filter", is_flag=True,
    help="Use HMMER --nobias to disable composition-bias filtering.",
)
@click.option(
    "--vcontact-min-confidence", type=click.FloatRange(0, 1), default=0.90,
    show_default=True, help="Minimum vContact2 genus confidence used as network evidence.",
)
@click.option(
    "--vcontact-rel-mode",
    type=click.Choice(("Diamond", "BLASTP"), case_sensitive=False),
    default="Diamond", show_default=True,
    help="vContact2 protein relationship method. MMSeqs2 is not implemented by the bundled vContact2 0.11.3.",
)
@click.option(
    "--vcontact-pcs-mode",
    type=click.Choice(("MCL", "ClusterONE"), case_sensitive=False),
    default="MCL", show_default=True, help="vContact2 protein-cluster algorithm.",
)
@click.option(
    "--vcontact-vcs-mode",
    type=click.Choice(("ClusterONE", "MCL"), case_sensitive=False),
    default="ClusterONE", show_default=True, help="vContact2 viral-cluster algorithm.",
)
@click.option(
    "--vcontact-cluster-one-jar",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    default=None,
    help="Optional ClusterONE JAR override; default is Virome-vContact2/bin/cluster_one-1.0.jar.",
)
@click.option(
    "--evidence-priority", default="refseq,vog,vcontact2,genomad",
    show_default=True, metavar="SOURCES",
    help="Comma-separated tie-break priority containing each integrated evidence source once.",
)
@click.option("--dry-run", is_flag=True, help="Print the execution plan without running tools.")
@click.option("--resume", is_flag=True, help="Resume an identical run from verified outputs.")
@click.option("--force", is_flag=True, help="Remove module-owned outputs and restart.")
@click.pass_context
def taxonomy_classification_cmd(ctx, **kwargs):
    """Run standalone vOTU taxonomy classification."""
    method = kwargs["method"].lower()

    integrated_options = (
        "refseq_evalue",
        "refseq_query_cover",
        "refseq_subject_cover",
        "refseq_max_targets",
        "refseq_sensitivity",
        "refseq_min_identity",
        "refseq_top",
        "refseq_block_size",
        "refseq_index_chunks",
        "refseq_matrix",
        "refseq_min_protein_fraction",
        "refseq_min_consensus",
        "vog_report_evalue",
        "vog_hit_evalue",
        "vog_min_bitscore",
        "vog_max_sensitivity",
        "vog_disable_bias_filter",
        "vcontact_min_confidence",
        "vcontact_rel_mode",
        "vcontact_pcs_mode",
        "vcontact_vcs_mode",
        "vcontact_cluster_one_jar",
        "evidence_priority",
    )
    if method != "integrated" and any(
        ctx.get_parameter_source(name) is click.core.ParameterSource.COMMANDLINE
        for name in integrated_options
    ):
        raise click.UsageError(
            "RefSeq, marker VOG, vContact2, and evidence-priority options "
            "require --method integrated."
        )
    if kwargs["resume"] and kwargs["force"]:
        raise click.UsageError("--resume and --force cannot be used together.")
    config_values = dict(kwargs)
    config_values["method"] = method
    config_values["database_root"] = config_values.pop("db_dir")
    config_values["conda_environment_root"] = config_values.pop("conda_env_dir")
    config_keys = set(TaxonomyClassificationConfig.__dataclass_fields__)
    config = TaxonomyClassificationConfig(
        **{
            key: value.resolve() if isinstance(value, Path) else value
            for key, value in config_values.items()
            if key in config_keys
        }
    )
    try:
        commands = run_taxonomy_classification(
            config,
            dry_run=kwargs["dry_run"],
            resume=kwargs["resume"],
            force=kwargs["force"],
        )
    except (ValueError, FileNotFoundError, FileExistsError, RuntimeError) as error:
        raise click.ClickException(str(error)) from error

    if kwargs["dry_run"]:
        click.echo("tax-classification execution plan:")
        for command in commands:
            click.echo(f"[{command.name}] {command.display_command()}")
    else:
        click.echo("Taxonomy classification completed successfully.")
        click.echo(f"Canonical taxonomy: {config.final_taxonomy}")
        click.echo(f"Evidence table: {config.evidence_table}")
        click.echo(f"Detailed log: {workflow_log_path(config)}")
