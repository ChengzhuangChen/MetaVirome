"""Environment, module, and database layout conventions for MetaVirome."""

from pathlib import Path
from typing import Dict, Tuple


CORE_ENVIRONMENT = "MetaVirome"

# Standalone commands and main-run share one numbered output convention.
MODULE_OUTPUT_DIRECTORIES = {
    "qc-assembly": "00_qc_assembly",
    "virus-identification": "01_virus_identification",
    "votus-cluster": "02_votus_cluster",
    "votus-tax-classification": "03_taxonomy_classification",
    "votus-lifestyle-prediction": "04_lifestyle_prediction",
    "votus-mapping": "05_votu_mapping",
    "virus-binning": "06_virus_binning",
    "votus-diversity": "07_votu_diversity",
    "votus-AMG": "08_votus_amg",
    "votus-host-prediction": "09_votus_host_prediction",
    "votus-anti-defense": "10_votus_anti_defense",
}

MODULE_RUN_MANIFESTS = {
    "qc-assembly": ("qc_assembly_run.json", "metaquast_run.json"),
    "virus-identification": ("virus_identification_run.json",),
    "votus-cluster": ("votus_cluster_run.json", "votus_cluster_curate_run.json", "votus_cluster_cluster_run.json"),
    "votus-tax-classification": ("taxonomy_classification_run.json",),
    "votus-lifestyle-prediction": ("lifestyle_prediction_run.json",),
    "votus-mapping": ("votus_mapping_run.json",),
    "virus-binning": (
        "virus_binning_run.json",
        "viral_contig_mapping/votus_mapping_run.json",
        "votu_mapping/votus_mapping_run.json",
    ),
    "votus-diversity": ("votu_diversity_run.json",),
    "votus-AMG": ("votus_amg_run.json",),
    "votus-host-prediction": (
        "votus_host_prediction_run.json", "host_prediction_run.json",
        "gtdbtk_classification.executor.log.json",
    ),
    "votus-anti-defense": ("votus_anti_defense_run.json",),
}

# Canonical mapping from commands to dedicated Conda environment names.
MODULE_ENVIRONMENTS: Dict[str, Tuple[str, ...]] = {
    "qc-assembly": ("Virome-qc_assembly",),
    "virus-identification": (
        "Virome-VIBRANT",
        "Virome-VirSorter2",
        "Virome-geNomad",
    ),
    "votus-cluster": (
        "Virome-CheckV",
        "Virome-MMseqs2",
    ),
    "votus-tax-classification": (
        "Virome-Tax",
        "Virome-vConTACT3",
        "Virome-geNomad",
    ),
    "votus-lifestyle-prediction": ("Virome-DeePhage", "Virome-PhaBOX2"),
    "virus-binning": ("Virome-vRhyme",),
    "votus-mapping": ("Virome-mapping",),
    "votus-diversity": ("Virome-MetaPop",),
    "votus-AMG": ("Virome-DRAM-v",),
    "votus-anti-defense": ("Virome-AntiDefenseFinder",),
    "votus-host-prediction": (
        "Virome-iPHoP",
        "Virome-CHERRY",
    ),
}

# Default main-run module order. Assembly is not part of the default workflow.
MAIN_RUN_MODULES = (
    "virus-identification",
    "virus-binning",
    "votus-cluster",
    "votus-tax-classification",
    "votus-lifestyle-prediction",
    "votus-mapping",
    "votus-diversity",
    "votus-AMG",
    "votus-host-prediction",
    "votus-anti-defense",
)

# GTDB-Tk is required before host prediction when custom MAGs are provided.
GTDB_ENVIRONMENT = "Virome-GTDB-Tk"

# Databases live under one MetaVirome_db root. Keep only declared directory
# conventions here and avoid hard-coded absolute paths in command modules.
DATABASE_SUBDIRECTORIES = {
    "VIBRANT": "VIBRANT_db",
    "VirSorter2": "VirSorter2_db",
    "genomad": "geNomad_db",
    "checkv": "checkv_db",
    "votus-tax-classification": "Tax_db",
    "vcontact3": "vConTACT3_db",
    "lifestyle-phatyp": "phabox2_db",
    "gtdb": "GTDB_R232_db",
    "iphop": "iPHoP_db",
    "phabox2-host": "cherry_db",
    "votus-AMG": "dram_db",
    "votus-anti-defense": "antidefense-finder_db",
}


def environment_path(conda_env_dir: Path, environment_name: str) -> Path:
    """Return the path of a dedicated Conda environment."""
    return conda_env_dir / environment_name


def module_environment_paths(
    conda_env_dir: Path, module_name: str
) -> Tuple[Path, ...]:
    """Return all Conda environment paths required by a module."""
    return tuple(
        environment_path(conda_env_dir, name)
        for name in MODULE_ENVIRONMENTS[module_name]
    )


def database_path(db_dir: Path, database_name: str) -> Path:
    """Resolve a module database path below the shared database root."""
    subdirectory = DATABASE_SUBDIRECTORIES.get(
        database_name, f"{database_name}_db"
    )
    return db_dir / subdirectory
