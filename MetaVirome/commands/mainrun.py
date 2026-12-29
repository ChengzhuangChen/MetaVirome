"""MetaVirome default end-to-end workflow command."""

from datetime import datetime, timezone
import json
import importlib
import importlib.util
from pathlib import Path
from typing import List, Tuple

import click

from ..config import (
    CORE_ENVIRONMENT,
    MODULE_OUTPUT_DIRECTORIES,
    MODULE_RUN_MANIFESTS,
    environment_path,
)
from ..core.empty_results import NoViralSequences, archive_managed_outputs, stop_if_empty
from ..core.output_safety import validate_cleanup_targets, write_json_atomic
from ..workflows import build_main_run_plan
from ..workflows.host_branch import (
    MainRunHostBranchConfig,
    run_main_run_host_branch,
    validate_main_run_host_preflight,
)
from ..virus_identification.workflow import MAIN_RUN_IDENTIFICATION_PROFILE
from ..virus_identification.workflow import (
    VirusIdentificationConfig,
    required_database_paths as virus_database_paths,
    run_virus_identification,
)
from ..votus_cluster.workflow import (
    MAIN_RUN_VOTUS_CLUSTER_PROFILE,
    VOTUClusterConfig,
    run_votus_cluster,
)
from ..taxonomy_classification.workflow import (
    TaxonomyClassificationConfig,
    required_resource_paths as taxonomy_resource_paths,
    run_taxonomy_classification,
)
from ..lifestyle_prediction.workflow import (
    MAIN_RUN_LIFESTYLE_PROFILE,
    LifestylePredictionConfig,
    required_resource_paths as lifestyle_resource_paths,
    run_lifestyle_prediction,
)
from ..votus_mapping.workflow import (
    MAIN_RUN_VOTUS_MAPPING_PROFILE,
    VOTUSMappingConfig,
    parse_input_reads,
    read_pairs_from_paths,
    required_resource_paths as mapping_resource_paths,
    run_votus_mapping,
)
from ..votus_diversity.workflow import (
    MAIN_RUN_VOTU_DIVERSITY_PROFILE,
    VOTUDiversityConfig,
    required_resource_paths as diversity_resource_paths,
    run_votu_diversity,
)
from ..virus_binning.workflow import (
    MAIN_RUN_VIRUS_BINNING_PROFILE,
    VirusBinningConfig,
    required_resource_paths as binning_resource_paths,
    run_virus_binning,
)
from ..votus_amg.workflow import (
    MAIN_RUN_VOTUS_AMG_PROFILE,
    VOTUAMGConfig,
    required_resource_paths as amg_resource_paths,
    run_votus_amg,
)
from ..votus_anti_defense.workflow import (
    MAIN_RUN_VOTUS_ANTI_DEFENSE_PROFILE,
    AntiDefenseConfig,
    required_resource_paths as anti_defense_resource_paths,
    run_votus_anti_defense,
    validate_adf_models,
)
from .module_command import CONTEXT_SETTINGS


CONTIG_SUFFIXES = (".fa", ".fasta")
MAG_SUFFIXES = (".fa", ".fna", ".fasta")
METHOD_NAMES = {
    "all": ("VIBRANT", "VirSorter2", "geNomad"),
    "int": ("VIBRANT", "VirSorter2", "geNomad"),
    "un": ("VIBRANT", "VirSorter2", "geNomad"),
    "vb": ("VIBRANT",),
    "vs2": ("VirSorter2",),
    "gn": ("geNomad",),
}


def _validate_contigs(ctx, param, value):
    path = Path(value)
    if path.suffix.lower() not in CONTIG_SUFFIXES:
        raise click.BadParameter("Only .fa and .fasta files are supported.")
    return path.resolve()


def _parse_read_pairs(value: str) -> List[Tuple[Path, Path]]:
    """Parse a reads directory or explicit paired-read expression."""
    try:
        pairs = parse_input_reads(value)
    except (OSError, ValueError) as error:
        raise click.BadParameter(str(error)) from error
    return [(pair.read1, pair.read2) for pair in pairs]


def _validate_mags(ctx, param, value):
    if value is None:
        return None
    path = Path(value)
    if not path.is_absolute():
        raise click.BadParameter("Provide an absolute path to the MAG directory.")
    fasta_files = [
        item for item in path.iterdir()
        if item.is_file() and item.suffix.lower() in MAG_SUFFIXES
    ]
    if not fasta_files:
        raise click.BadParameter("The MAG directory contains no .fa, .fna or .fasta files.")
    return path.resolve()


def _format_reads(read_pairs: List[Tuple[Path, Path]]) -> str:
    return ";".join(f"{r1},{r2}" for r1, r2 in read_pairs)


def _write_execution_record(path: Path, record: dict) -> None:
    finished = set(record["completed_modules"]) | set(record.get("skipped_modules", []))
    record["pending_modules"] = [name for name in record["enabled_modules"] if name not in finished]
    write_json_atomic(path, record)


def _ready_module_configs(
    *,
    input_contigs: Path,
    output_dir: Path,
    database_root: Path,
    conda_environment_root: Path,
    methods: str,
    min_length: int,
    threads: int,
    read_pairs: List[Tuple[Path, Path]],
    checkv_provirus_policy: str = "retain",
):
    """Build stable main-run configurations for implemented modules."""
    virus = VirusIdentificationConfig(
        input_contigs=input_contigs,
        output_dir=output_dir / "01_virus_identification",
        database_root=database_root,
        conda_environment_root=conda_environment_root,
        methods=methods,
        min_length=min_length,
        threads=threads,
    )
    curate = VOTUClusterConfig(
        input_viruses=virus.final_fasta,
        output_dir=output_dir / "02_votus_cluster",
        database_root=database_root,
        conda_environment_root=conda_environment_root,
        threads=threads,
        stage="curate",
        checkv_provirus_policy=checkv_provirus_policy,
        checkv_region_min_length=min_length,
    )
    contig_mapping = VOTUSMappingConfig(
        input_votus=curate.curated_fasta,
        read_pairs=tuple(read_pairs_from_paths(read_pairs)),
        output_dir=output_dir / "06_virus_binning" / "viral_contig_mapping",
        conda_environment_root=conda_environment_root,
        threads=threads,
        sample_jobs=MAIN_RUN_VOTUS_MAPPING_PROFILE["sample_jobs"],
        bowtie2_preset=MAIN_RUN_VOTUS_MAPPING_PROFILE["bowtie2_preset"],
        sort_memory=MAIN_RUN_VOTUS_MAPPING_PROFILE["sort_memory"],
        sort_compression_level=MAIN_RUN_VOTUS_MAPPING_PROFILE["sort_compression_level"],
        bowtie2_no_unal=True,
        bowtie2_no_discordant=True,
        output_label="viral_contigs",
        calculate_abundance=False,
    )
    binning = VirusBinningConfig(
        input_votus=curate.curated_fasta,
        output_dir=output_dir / "06_virus_binning",
        conda_environment_root=conda_environment_root,
        bam_files=tuple(
            contig_mapping.bam_dir / f"{pair.sample_id}.sorted.bam"
            for pair in contig_mapping.read_pairs
        ),
        threads=threads,
        min_scaffold_length=MAIN_RUN_VIRUS_BINNING_PROFILE["min_scaffold_length"],
        read_identity=MAIN_RUN_VIRUS_BINNING_PROFILE["read_identity"],
        mask=MAIN_RUN_VIRUS_BINNING_PROFILE["mask"],
        outliers=MAIN_RUN_VIRUS_BINNING_PROFILE["outliers"],
        bin_size=MAIN_RUN_VIRUS_BINNING_PROFILE["bin_size"],
        iterations=MAIN_RUN_VIRUS_BINNING_PROFILE["iterations"],
        max_redundant_proteins=MAIN_RUN_VIRUS_BINNING_PROFILE["max_redundant_proteins"],
        coverage_threshold=MAIN_RUN_VIRUS_BINNING_PROFILE["coverage_threshold"],
        model=MAIN_RUN_VIRUS_BINNING_PROFILE["model"],
        max_gc=MAIN_RUN_VIRUS_BINNING_PROFILE["max_gc"],
        min_kmer=MAIN_RUN_VIRUS_BINNING_PROFILE["min_kmer"],
        max_edges=MAIN_RUN_VIRUS_BINNING_PROFILE["max_edges"],
        penalty_weight=MAIN_RUN_VIRUS_BINNING_PROFILE["penalty_weight"],
        penalty_number=MAIN_RUN_VIRUS_BINNING_PROFILE["penalty_number"],
        refine_members=MAIN_RUN_VIRUS_BINNING_PROFILE["refine_members"],
        keep_circular=MAIN_RUN_VIRUS_BINNING_PROFILE["keep_circular"],
        prefix=MAIN_RUN_VIRUS_BINNING_PROFILE["prefix"],
        speed=MAIN_RUN_VIRUS_BINNING_PROFILE["speed"],
        input_mode="contigs",
        catalog_linker_length=MAIN_RUN_VIRUS_BINNING_PROFILE["catalog_linker_length"],
        checkv_linker_length=MAIN_RUN_VIRUS_BINNING_PROFILE["checkv_linker_length"],
    )
    votus = VOTUClusterConfig(
        input_viruses=binning.viral_genome_catalog,
        output_dir=output_dir / "02_votus_cluster",
        database_root=database_root,
        conda_environment_root=conda_environment_root,
        threads=threads,
        stage="cluster",
        checkv_input_fasta=binning.checkv_linked_catalog,
    )
    taxonomy = TaxonomyClassificationConfig(
        input_votus=votus.final_fasta,
        output_dir=output_dir / "03_taxonomy_classification",
        database_root=database_root,
        conda_environment_root=conda_environment_root,
        method="integrated",
        threads=threads,
    )
    lifestyle = LifestylePredictionConfig(
        input_votus=votus.final_fasta,
        output_dir=output_dir / "04_lifestyle_prediction",
        database_root=database_root,
        conda_environment_root=conda_environment_root,
        method="deephage",
        threads=threads,
    )
    mapping = VOTUSMappingConfig(
        input_votus=votus.final_fasta,
        read_pairs=tuple(read_pairs_from_paths(read_pairs)),
        output_dir=output_dir / "05_votu_mapping",
        conda_environment_root=conda_environment_root,
        threads=threads,
        sample_jobs=MAIN_RUN_VOTUS_MAPPING_PROFILE["sample_jobs"],
        bowtie2_preset=MAIN_RUN_VOTUS_MAPPING_PROFILE["bowtie2_preset"],
        sort_memory=MAIN_RUN_VOTUS_MAPPING_PROFILE["sort_memory"],
        sort_compression_level=MAIN_RUN_VOTUS_MAPPING_PROFILE[
            "sort_compression_level"
        ],
        bowtie2_no_unal=MAIN_RUN_VOTUS_MAPPING_PROFILE["bowtie2_no_unal"],
        coverm_methods=MAIN_RUN_VOTUS_MAPPING_PROFILE["coverm_methods"],
    )
    diversity = VOTUDiversityConfig(
        input_votus=votus.final_fasta,
        bam_files=tuple(
            mapping.bam_dir / f"{pair.sample_id}.sorted.bam"
            for pair in mapping.read_pairs
        ),
        output_dir=output_dir / "07_votu_diversity",
        conda_environment_root=conda_environment_root,
        read_pairs=mapping.read_pairs,
        threads=threads,
        **MAIN_RUN_VOTU_DIVERSITY_PROFILE,
    )
    amg = VOTUAMGConfig(
        input_votus=votus.final_fasta,
        output_dir=output_dir / "08_votus_amg",
        database_root=database_root,
        conda_environment_root=conda_environment_root,
        threads=threads,
        **MAIN_RUN_VOTUS_AMG_PROFILE,
    )
    anti_defense = AntiDefenseConfig(
        input_votus=votus.final_fasta,
        output_dir=output_dir / "10_votus_anti_defense",
        database_root=database_root,
        conda_environment_root=conda_environment_root,
        threads=threads,
        **MAIN_RUN_VOTUS_ANTI_DEFENSE_PROFILE,
    )
    return (
        virus,
        curate,
        contig_mapping,
        binning,
        votus,
        taxonomy,
        lifestyle,
        mapping,
        diversity,
        amg,
        anti_defense,
    )


def _preflight_ready_modules(configs, host_branch_config=None) -> None:
    """Validate every implemented module before starting any expensive tool."""
    (
        virus,
        curate,
        contig_mapping,
        binning,
        votus,
        taxonomy,
        lifestyle,
        mapping,
        diversity,
        amg,
        anti_defense,
    ) = configs
    requirements = []
    for method, paths in virus_database_paths(virus).items():
        requirements.extend(
            (f"{method} database", path, "directory") for path in paths
        )
    requirements.append(
        (
            "MetaVirome core Conda environment",
            environment_path(virus.conda_environment_root, CORE_ENVIRONMENT),
            "directory",
        )
    )
    requirements.extend(
        (
            f"{method} Conda environment",
            environment_path(
                virus.conda_environment_root,
                {
                    "VIBRANT": "Virome-VIBRANT",
                    "VirSorter2": "Virome-VirSorter2",
                    "geNomad": "Virome-geNomad",
                }[method],
            ),
            "directory",
        )
        for method in virus.selected_methods
    )
    requirements.extend(
        (
            ("CheckV database", curate.checkv_database, "directory"),
            ("CheckV Conda environment", curate.checkv_environment, "directory"),
            ("MMseqs2 Conda environment", votus.mmseqs_environment, "directory"),
        )
    )
    for label, path in taxonomy_resource_paths(taxonomy):
        kind = "file" if "file" in label.lower() else "directory"
        requirements.append((label, path, kind))
    requirements.extend(lifestyle_resource_paths(lifestyle))
    requirements.extend(mapping_resource_paths(contig_mapping))
    requirements.extend(mapping_resource_paths(mapping))
    requirements.extend(diversity_resource_paths(diversity))
    requirements.extend(binning_resource_paths(binning))
    requirements.extend(amg_resource_paths(amg))
    requirements.extend(
        (label, path, "directory")
        for label, path in anti_defense_resource_paths(anti_defense)
    )

    if host_branch_config is not None:
        validate_main_run_host_preflight(host_branch_config)

    missing = []
    seen = set()
    for label, path, kind in requirements:
        key = (str(path.resolve()), kind)
        if key in seen:
            continue
        seen.add(key)
        exists = (
            path.is_file() and path.stat().st_size > 0
            if kind == "file"
            else path.is_dir()
        )
        if not exists:
            missing.append(f"{label}: {path}")
    anti_defense_models = anti_defense.model_database / "defense-finder-models"
    if anti_defense_models.is_dir():
        try:
            validate_adf_models(anti_defense)
        except FileNotFoundError as error:
            missing.append(str(error))
    if missing:
        raise FileNotFoundError(
            "main-run preflight failed before step 1; missing resources:\n  - "
            + "\n  - ".join(missing)
        )
    _preflight_installed_databases(configs, host_branch_config)


def _preflight_installed_databases(configs, host_branch_config=None):
    """Reuse installation layout/state checks before any main-run tool starts."""
    from .download import installation_resource

    verifier_path = installation_resource("databases", "verify_databases.py")
    spec = importlib.util.spec_from_file_location("metavirome_database_preflight", verifier_path)
    verifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verifier)
    virus = configs[0]
    # geNomad taxonomy and VirSorter2 DRAM-v preparation remain required even
    # when identification itself selects a single other tool.
    keys = ["genomad", "checkv", "tax", "vcontact3", "virsorter2", "dram", "antidefense"]
    if "VIBRANT" in virus.selected_methods:
        keys.append("vibrant")
    if host_branch_config is not None:
        keys.append("iphop" if host_branch_config.method == "iphop" else "cherry")
        if host_branch_config.provide_mags is not None:
            keys.append("gtdb")
    problems = []
    for key in keys:
        try:
            issues = verifier.validate_database(virus.database_root, key)
            issues.extend(verifier.validate_installation_state(virus.database_root, key))
        except (OSError, ValueError) as error:
            issues = [f"cannot inspect database: {error}"]
        problems.extend(f"{key}: {issue}" for issue in issues)
    if problems:
        raise FileNotFoundError("main-run database preflight failed before step 1:\n  - " + "\n  - ".join(problems))


def _archive_empty_downstream(configs, host_branch_config, *, preserve_curation):
    """Preserve obsolete managed results without moving user inputs or resources."""
    paths = []
    for config in configs[1:]:
        module = importlib.import_module(type(config).__module__)
        names = getattr(module, "MANAGED_OUTPUT_NAMES", ())
        if isinstance(config, VOTUClusterConfig) and preserve_curation:
            if config.stage == "curate":
                continue
            names = tuple(name for name in names if name not in (
                "checkv_initial", "checkv_filter", "logs", "no_viruses.json"))
        paths.extend(config.output_dir / name for name in names)
        manifest_name = getattr(module, "RUN_MANIFEST_NAME", None)
        if manifest_name:
            paths.append(config.output_dir / manifest_name)
        if isinstance(config, VOTUClusterConfig):
            for stage in (("cluster",) if preserve_curation else ("curate", "cluster")):
                paths.append(config.output_dir / f"votus_cluster_{stage}_run.json")
        if isinstance(config, VOTUAMGConfig):
            paths.extend((config.virsorter_dir, config.annotate_dir, config.distill_dir,
                          config.output_dir / "logs", config.canonical_amg_summary, config.run_summary))
    root = configs[0].output_dir.parent
    # Both host backends share one module directory; neither old result is current.
    host_root = root / "09_votus_host_prediction"
    host_names = (
        "01_custom_iphop_database", "02_iphop_prediction", "logs", "work",
        "vOTU_host_predictions.tsv", "votus_host_prediction_summary.tsv",
        "host_prediction.tsv", "host_prediction_summary.json", "gtdbtk_classification",
        "gtdbtk_classification.executor.log", "gtdbtk_classification.executor.log.json",
        *MODULE_RUN_MANIFESTS["votus-host-prediction"],
    )
    if host_branch_config is not None:
        paths.extend(host_root / name for name in host_names)
    protected = [configs[0].input_contigs, configs[0].database_root,
                 configs[0].conda_environment_root]
    for pair in configs[2].read_pairs:
        protected.extend((pair.read1, pair.read2))
    if host_branch_config is not None and host_branch_config.provide_mags is not None:
        protected.append(host_branch_config.provide_mags)
    return archive_managed_outputs(root, paths, protected=protected)


def run_ready_main_workflow(
    configs,
    *,
    resume: bool,
    force: bool,
    executor=None,
    completed_modules=None,
    host_branch_config=None,
    preflight_done: bool = False,
) -> List[str]:
    """Validate resources for direct callers and execute the selected modules."""
    if resume and force:
        raise ValueError("resume and force cannot be enabled together")
    if not preflight_done:
        _preflight_ready_modules(configs, host_branch_config)
    (
        virus,
        curate,
        contig_mapping,
        binning,
        votus,
        taxonomy,
        lifestyle,
        mapping,
        diversity,
        amg,
        anti_defense,
    ) = configs
    completed = completed_modules if completed_modules is not None else []
    run_virus_identification(
        virus, resume=resume, force=force, executor=executor
    )
    completed.append("virus-identification")
    stop_if_empty(virus.final_fasta, "virus-identification")
    run_votus_cluster(curate, resume=resume, force=force, executor=executor)
    stop_if_empty(curate.curated_fasta, "CheckV curation")
    run_votus_mapping(contig_mapping, resume=resume, force=force, executor=executor)
    run_virus_binning(binning, resume=resume, force=force, executor=executor)
    completed.append("virus-binning")
    run_votus_cluster(votus, resume=resume, force=force, executor=executor)
    completed.append("votus-cluster")
    run_taxonomy_classification(
        taxonomy, resume=resume, force=force, executor=executor
    )
    completed.append("votus-tax-classification")
    run_lifestyle_prediction(
        lifestyle, resume=resume, force=force, executor=executor
    )
    completed.append("votus-lifestyle-prediction")
    run_votus_mapping(
        mapping, resume=resume, force=force, executor=executor
    )
    completed.append("votus-mapping")
    run_votu_diversity(
        diversity, resume=resume, force=force, executor=executor
    )
    completed.append("votus-diversity")
    run_votus_amg(amg, resume=resume, force=force, executor=executor)
    completed.append("votus-AMG")
    if host_branch_config is not None:
        run_main_run_host_branch(
            host_branch_config,
            resume=resume,
            force=force,
            executor=executor,
        )
        completed.append("votus-host-prediction")
    run_votus_anti_defense(
        anti_defense, resume=resume, force=force, executor=executor
    )
    completed.append("votus-anti-defense")
    return completed


@click.command(
    name="main-run",
    short_help="Run the default complete analysis workflow.",
    context_settings=CONTEXT_SETTINGS,
    help=r"""
    Run the default workflow from assembled metagenomic or virome contigs.

    Assembly is not included. Run qc-assembly separately when starting from raw
    reads. This workflow runs identification, initial CheckV filtering, viral
    contig mapping, binning, final vOTU clustering and QC, taxonomy, lifestyle,
    vOTU mapping, MetaPop diversity, DRAM-v AMGs, host prediction (iPHoP by
    default), and anti-defense prediction. Modules execute sequentially.

    --plan-only writes MetaVirome_plan.json without executing tools. A plan is
    not proof that environments or databases are ready. Normal execution
    preflights selected resources before starting the first analysis tool.

    A valid zero-hit identification or CheckV filter outcome stops successfully
    with status completed-no-viruses. Downstream modules are skipped. Superseded
    managed outputs are preserved in previous_results rather than presented as
    results of the current run. Missing outputs and tool failures remain errors.

    \b
    READS DIRECTORY (recommended):
      -r /path/to/clean_reads
      clean_reads/
        Sample1_R1.fastq.gz
        Sample1_R2.fastq.gz
        Sample2_R1_001.fastq.gz
        Sample2_R2_001.fastq.gz

    Only the top directory level is scanned. Supported suffixes are .fastq,
    .fastq.gz, .fq and .fq.gz. Every FASTQ must have one unique, non-empty
    partner. Naming conventions include _R1/_R2, _R1_001/_R2_001 and .1/.2.
    Explicit pairs are also accepted: -r 'R1,R2;R1,R2'. Quote this expression
    in the shell, and do not put spaces beside commas or semicolons.

    Identification accepts --len >= 1000. vRhyme never bins scaffolds below
    2000 bp; when none qualify, all sequences pass to the unbinned catalog.
    The default CheckV policy retains whole contigs. Choose trim to extract
    explicit viral regions with an ID/coordinate map, or exclude to remove
    proviruses. Extracted regions must also meet --len.

    \b
    EXAMPLE:
      MetaVirome main-run \
        -i /path/to/contigs.fasta -r /path/to/clean_reads \
        -o /path/to/MetaVirome_output -m all -l 5000 -t 20 \
        -d /path/to/MetaVirome_db \
        -c /path/to/MetaVirome_conda_environments
    """,
)
@click.option(
    "--input_contigs", "-i",
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    callback=_validate_contigs,
    help="Assembled metagenomic or virome contigs in .fa or .fasta format.",
)
@click.option(
    "--input_reads", "-r",
    required=True,
    metavar="READS_DIR_OR_PAIRS",
    help=(
        "Paired-read directory (recommended); automatically pairs *_R1.fastq[.gz] and "
        "*_R2.fastq[.gz]. Also accepts quoted R1,R2;R1,R2 expressions."
    ),
)
@click.option(
    "--output_dir", "-o",
    required=True,
    type=click.Path(file_okay=False, path_type=Path),
    help="Root directory for all main-run outputs.",
)
@click.option(
    "--methods", "--method", "-m",
    type=click.Choice(tuple(METHOD_NAMES), case_sensitive=False),
    default="all",
    show_default=True,
    help="Identification: all=at least 2/3, int=3/3 intersection, un=1/3 union; vb/vs2/gn select one tool.",
)
@click.option(
    "--len", "-len", "-l", "min_length",
    type=click.IntRange(min=1000),
    default=5000,
    show_default=True,
    help="Minimum identification input length in bp (at least 1000).",
)
@click.option(
    "--threads", "-t",
    type=click.IntRange(min=1),
    default=8,
    show_default=True,
    help="CPU thread budget passed to each sequential module.",
)
@click.option(
    "--db_dir", "-d",
    required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Database root containing the fixed module database subdirectories.",
)
@click.option(
    "--provide_MAGs", "-p", "provide_mags",
    default=None,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    callback=_validate_mags,
    help="Optional MAG directory from the same metagenomic dataset; requires an absolute path.",
)
@click.option(
    "--conda_env_dir", "-c",
    required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Parent directory containing all isolated MetaVirome Conda environments.",
)
@click.option(
    "--host_predictions", "--host-predictions", "-hp",
    "host_predictions",
    flag_value=True,
    default=True,
    help="Enable host prediction (already enabled by default; retained for compatibility).",
)
@click.option(
    "--no-host-predictions",
    "host_predictions",
    flag_value=False,
    help="Explicitly skip host prediction.",
)
@click.option(
    "--host-method",
    type=click.Choice(("iphop", "phabox2"), case_sensitive=False),
    default="iphop",
    show_default=True,
    help="Host-prediction backend; iPHoP is the default. Use --no-host-predictions to skip.",
)
@click.option(
    "--plan-only", "--dry-run",
    is_flag=True,
    help="Write MetaVirome_plan.json without executing analysis tools.",
)
@click.option("--check-only", is_flag=True, help="Check required resources without writing a plan or running tools.")
@click.option("--resume", is_flag=True, help="Resume only when saved inputs, resources and parameters match.")
@click.option("--force", is_flag=True, help="Remove only module-managed results and restart.")
@click.option(
    "--checkv-provirus-policy", type=click.Choice(("retain", "trim", "exclude")),
    default="retain", show_default=True,
    help="Keep original viral contigs (legacy), trim CheckV viral regions, or exclude proviruses. Trimmed regions must also meet --len.",
)
def mainrun_cmd(
    input_contigs,
    input_reads,
    output_dir,
    methods,
    min_length,
    threads,
    db_dir,
    provide_mags,
    conda_env_dir,
    host_predictions,
    host_method,
    plan_only,
    check_only,
    resume,
    force,
    checkv_provirus_policy,
):
    """Validate the plan and execute the currently implemented main workflow."""
    if resume and force:
        raise click.UsageError("--resume and --force cannot be used together.")
    if check_only and (plan_only or resume or force):
        raise click.UsageError("--check-only cannot be combined with preview, --resume or --force.")
    if plan_only and (resume or force):
        raise click.UsageError("--plan-only/--dry-run cannot be combined with --resume or --force.")
    if provide_mags is not None and not host_predictions:
        raise click.UsageError(
            "--provide_MAGs is only used by host prediction; also provide "
            "--host_predictions."
        )
    if host_method != "iphop" and not host_predictions:
        raise click.UsageError(
            "--host-method is only used when --host_predictions is enabled."
        )
    read_pairs = _parse_read_pairs(input_reads)
    selected_methods = METHOD_NAMES[methods]
    output_dir = output_dir.resolve()
    conda_env_dir = conda_env_dir.resolve()
    db_dir = db_dir.resolve()
    plan_file = output_dir / "MetaVirome_plan.json"
    execution_file = output_dir / "MetaVirome_execution.json"
    existing_records = execution_file.exists() or any(
        (output_dir / MODULE_OUTPUT_DIRECTORIES[module] / name).exists()
        for module, names in MODULE_RUN_MANIFESTS.items()
        if module != "qc-assembly" and (host_predictions or module != "votus-host-prediction")
        for name in names
    )
    if existing_records and not check_only and (plan_only or not (resume or force)):
        raise click.UsageError(
            "Previous analysis records exist. Use --resume for the same run or "
            "--force to restart; write --plan-only previews to a separate output directory. "
            "Existing plan and execution records were not changed."
        )
    try:
        validate_cleanup_targets(output_dir, (
            plan_file, execution_file,
            *(output_dir / name for key, name in MODULE_OUTPUT_DIRECTORIES.items()
              if key != "qc-assembly" and (host_predictions or key != "votus-host-prediction")),
        ), (input_contigs, db_dir, conda_env_dir, provide_mags,
            *(path for pair in read_pairs for path in pair)))
    except ValueError as error:
        raise click.BadParameter(str(error), param_hint="--output_dir") from error
    metadata = {
        "input_contigs": str(input_contigs),
        "input_reads": _format_reads(read_pairs),
        "database_root": str(db_dir),
        "conda_environment_root": str(conda_env_dir),
        "identify_method": methods,
        "virus_identification_profile": "main-run-defaults",
        "virus_identification_tool_parameters": MAIN_RUN_IDENTIFICATION_PROFILE,
        "votus_cluster_profile": "main-run-defaults",
        "votus_cluster_parameters": {**MAIN_RUN_VOTUS_CLUSTER_PROFILE,
                                     "checkv_provirus_policy": checkv_provirus_policy,
                                     "checkv_region_min_length": min_length},
        "lifestyle_prediction_profile": "main-run-defaults",
        "lifestyle_prediction_parameters": MAIN_RUN_LIFESTYLE_PROFILE,
        "votus_mapping_profile": "main-run-defaults",
        "votus_mapping_parameters": MAIN_RUN_VOTUS_MAPPING_PROFILE,
        "votus_amg_profile": "main-run-defaults",
        "votus_amg_parameters": MAIN_RUN_VOTUS_AMG_PROFILE,
        "votus_anti_defense_profile": "main-run-defaults",
        "votus_anti_defense_parameters": MAIN_RUN_VOTUS_ANTI_DEFENSE_PROFILE,
        "minimum_length": min_length,
        "checkv_provirus_policy": checkv_provirus_policy,
        "threads": threads,
        "host_predictions": host_predictions,
        "host_method": host_method,
        "provide_mags": str(provide_mags) if provide_mags else None,
    }
    plan = build_main_run_plan(
        output_dir=output_dir,
        identify_method=methods,
        host_predictions=host_predictions,
        provide_mags=provide_mags,
        metadata=metadata,
        host_method=host_method,
    )
    if resume and existing_records:
        try:
            previous_plan = json.loads(plan_file.read_text(encoding="utf-8"))
            if previous_plan.get("metadata") != json.loads(json.dumps(plan.to_dict()["metadata"])):
                raise ValueError("inputs, options, or the workflow profile changed")
        except (OSError, ValueError, AttributeError) as error:
            raise click.UsageError(
                f"Cannot resume main-run: {error}. Use the original configuration, "
                "--force, or a new output directory. Existing plan and execution "
                "records were not changed."
            ) from error

    required_environments = [CORE_ENVIRONMENT]
    for step in plan.enabled_steps():
        required_environments.extend(step.environments)
    required_environments = list(dict.fromkeys(required_environments))

    click.echo("MetaVirome main-run configuration")
    click.echo(f"  Contigs:       {input_contigs}")
    click.echo(f"  Reads:         {_format_reads(read_pairs)}")
    click.echo(f"  Output:        {output_dir}")
    click.echo(f"  Database root: {db_dir}")
    click.echo(f"  Min length:    {min_length} bp")
    click.echo(f"  Threads:       {threads}")
    click.echo(f"  Identification methods: {', '.join(selected_methods)}")
    click.echo("  Identification profile: main-run-defaults")
    click.echo("  Mapping profile: fixed main-run defaults (rpkm,tpm)")
    if min_length < 5000:
        click.echo(
            "  Note: --len changes identification/region filtering only. "
            "Downstream thresholds remain fixed, including DRAM-v min-contig-size "
            "2500 and MetaPop minimum covered bases 5000; short vOTUs may lack results."
        )
    if methods == "all":
        click.echo("  Identification rule: supported by at least 2 of 3 methods")
    elif methods == "int":
        click.echo("  Identification rule: intersection of all 3 methods")
    elif methods == "un":
        click.echo("  Identification rule: union of all 3 methods")
    click.echo("\nWorkflow steps:")
    for step in plan.enabled_steps():
        click.echo(f"  - {step.step_id}: {step.title} -> {step.output_dir}")

    if host_predictions:
        host_mode = "MAG-enhanced" if provide_mags is not None else "basic"
        click.echo(f"  Host prediction method: {host_method}")
        click.echo(f"  Host prediction mode: {host_mode}")
        click.echo(
            "  Host input vOTUs: "
            f"{output_dir / '02_votus_cluster' / 'vOTUs.fasta'}"
        )
        if provide_mags is not None:
            click.echo(f"  MAG directory: {provide_mags}")

    click.echo("\nRequired Conda environments:")
    for environment_name in required_environments:
        click.echo(
            f"  - {environment_path(conda_env_dir, environment_name)}"
        )

    if plan_only:
        plan.write(plan_file)
        click.echo(f"Plan written: {plan_file}")
        click.echo("Input contents, tools and databases were not validated.")
        return

    configs = _ready_module_configs(
        input_contigs=input_contigs,
        output_dir=output_dir,
        database_root=db_dir,
        conda_environment_root=conda_env_dir,
        methods=methods,
        min_length=min_length,
        threads=threads,
        read_pairs=read_pairs,
        checkv_provirus_policy=checkv_provirus_policy,
    )
    host_branch_config = None
    if host_predictions:
        host_branch_config = MainRunHostBranchConfig(
            votus_fasta=output_dir / "02_votus_cluster" / "vOTUs.fasta",
            output_root=output_dir,
            database_root=db_dir,
            conda_environment_root=conda_env_dir,
            provide_mags=provide_mags,
            threads=threads,
            method=host_method,
        )
    # Leave prior plans and execution records intact if resource checks fail.
    try:
        _preflight_ready_modules(configs, host_branch_config)
    except Exception as error:
        raise click.ClickException(str(error)) from error
    if check_only:
        click.echo("Resource checks passed. No analysis was run.")
        return
    plan.write(plan_file)
    execution = {
        "status": "running",
        "scope": ("implemented-default-modules-with-host-prediction" if host_predictions
                  else "implemented-default-modules-without-host-prediction"),
        "enabled_modules": [step.module for step in plan.enabled_steps()],
        "started_at": datetime.now(timezone.utc).isoformat(),
        "workflow_plan": str(plan_file),
        "completed_modules": [],
    }
    _write_execution_record(execution_file, execution)
    try:
        completed = run_ready_main_workflow(
            configs,
            resume=resume,
            force=force,
            completed_modules=execution["completed_modules"],
            host_branch_config=host_branch_config,
            preflight_done=True,
        )
    except NoViralSequences as empty:
        try:
            archived = _archive_empty_downstream(
                configs, host_branch_config, preserve_curation=empty.stage == "CheckV curation"
            )
        except (Exception, KeyboardInterrupt) as error:
            execution.update(status="failed", error_type=type(error).__name__,
                             error=f"Could not preserve obsolete downstream outputs: {str(error) or type(error).__name__}",
                             finished_at=datetime.now(timezone.utc).isoformat())
            _write_execution_record(execution_file, execution)
            if isinstance(error, KeyboardInterrupt):
                raise
            raise click.ClickException(execution["error"]) from error
        execution.update(
            status="completed-no-viruses", reason=str(empty), stop_stage=empty.stage,
            finished_at=datetime.now(timezone.utc).isoformat(),
            skipped_modules=[step.module for step in plan.enabled_steps()
                             if step.module not in execution["completed_modules"]],
            archived_outputs=archived,
        )
        _write_execution_record(execution_file, execution)
        click.echo(f"\nNo viral sequences remain after {empty.stage}. Downstream analyses were skipped.")
        if archived["archive_dir"]:
            click.echo(f"Previous downstream results were preserved in: {archived['archive_dir']}")
        click.echo(f"Execution status: completed-no-viruses\nExecution record: {execution_file}")
        return
    except (Exception, KeyboardInterrupt) as error:
        execution.update(
            {
                "status": "failed",
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "error_type": type(error).__name__,
                "error": str(error) or type(error).__name__,
            }
        )
        _write_execution_record(execution_file, execution)
        if isinstance(error, KeyboardInterrupt):
            raise
        raise click.ClickException(str(error)) from error

    execution.update(
        {
            "status": "completed-implemented-stage",
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "completed_modules": completed,
        }
    )
    _write_execution_record(execution_file, execution)
    click.echo("\nMetaVirome implemented main-run stage completed successfully.")
    click.echo(f"Execution record: {execution_file}")
    if execution["pending_modules"]:
        click.echo(
            "Pending modules were planned but not executed: "
            + ", ".join(execution["pending_modules"])
        )
