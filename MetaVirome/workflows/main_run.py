"""Define the default main-run topology and output layout."""

from pathlib import Path
from typing import Dict, List, Optional, Tuple

from ..config import GTDB_ENVIRONMENT, MODULE_ENVIRONMENTS, MODULE_OUTPUT_DIRECTORIES
from ..core.workflow import WorkflowPlan, WorkflowStep
from ..lifestyle_prediction.workflow import MAIN_RUN_LIFESTYLE_PROFILE
from ..taxonomy_classification.workflow import MAIN_RUN_TAXONOMY_PROFILE
from ..votus_mapping.workflow import MAIN_RUN_VOTUS_MAPPING_PROFILE
from ..votus_diversity.workflow import MAIN_RUN_VOTU_DIVERSITY_PROFILE
from ..votus_amg.workflow import MAIN_RUN_VOTUS_AMG_PROFILE
from ..votus_anti_defense.workflow import MAIN_RUN_VOTUS_ANTI_DEFENSE_PROFILE
from ..virus_binning.workflow import MAIN_RUN_VIRUS_BINNING_PROFILE


IDENTIFICATION_ENVIRONMENTS = {
    "all": (
        "Virome-VIBRANT",
        "Virome-VirSorter2",
        "Virome-geNomad",
    ),
    "int": (
        "Virome-VIBRANT",
        "Virome-VirSorter2",
        "Virome-geNomad",
    ),
    "un": (
        "Virome-VIBRANT",
        "Virome-VirSorter2",
        "Virome-geNomad",
    ),
    "vb": ("Virome-VIBRANT",),
    "vs2": ("Virome-VirSorter2",),
    "gn": ("Virome-geNomad",),
}


def build_main_run_plan(
    output_dir: Path,
    identify_method: str,
    host_predictions: bool = True,
    provide_mags: Optional[Path] = None,
    metadata: Optional[Dict[str, object]] = None,
    host_method: str = "iphop",
) -> WorkflowPlan:
    """Build the main-run plan without executing external tools."""
    output_dir = output_dir.resolve()
    steps: List[WorkflowStep] = []

    def add_step(
        number: int,
        step_id: str,
        title: str,
        module: str,
        environments: Tuple[str, ...],
        dependencies: Tuple[str, ...] = (),
    ) -> None:
        steps.append(
            WorkflowStep(
                step_id=step_id,
                title=title,
                module=module,
                output_dir=output_dir / MODULE_OUTPUT_DIRECTORIES[module],
                environments=environments,
                dependencies=dependencies,
            )
        )

    add_step(
        1,
        "virus_identification",
        "Virus identification",
        "virus-identification",
        IDENTIFICATION_ENVIRONMENTS[identify_method],
    )
    add_step(
        6,
        "virus_binning",
        "Curated-contig mapping and virus binning",
        "virus-binning",
        (
            "Virome-CheckV",
            "Virome-mapping",
            *MODULE_ENVIRONMENTS["virus-binning"],
        ),
        ("virus_identification",),
    )
    add_step(
        2,
        "votus_cluster",
        "Post-binning viral genome clustering and final vOTUs",
        "votus-cluster",
        MODULE_ENVIRONMENTS["votus-cluster"],
        ("virus_binning",),
    )
    add_step(
        3,
        "taxonomy_classification",
        "Virus taxonomy classification",
        "votus-tax-classification",
        MODULE_ENVIRONMENTS["votus-tax-classification"],
        ("votus_cluster",),
    )
    add_step(
        4,
        "lifestyle_prediction",
        "Virus lifestyle prediction",
        "votus-lifestyle-prediction",
        ("Virome-DeePhage",),
        ("votus_cluster",),
    )
    add_step(
        5,
        "votu_mapping",
        "Read mapping to vOTUs",
        "votus-mapping",
        MODULE_ENVIRONMENTS["votus-mapping"],
        ("votus_cluster",),
    )
    add_step(
        7,
        "votu_diversity",
        "vOTU abundance and diversity",
        "votus-diversity",
        MODULE_ENVIRONMENTS["votus-diversity"],
        ("votu_mapping",),
    )
    add_step(
        8,
        "votus_amg",
        "vOTU auxiliary metabolic gene identification",
        "votus-AMG",
        ("Virome-VirSorter2", *MODULE_ENVIRONMENTS["votus-AMG"]),
        ("votus_cluster",),
    )

    if host_predictions:
        if host_method not in ("iphop", "phabox2"):
            raise ValueError("host_method must be 'iphop' or 'phabox2'")
        if host_method == "iphop":
            host_environments = ("Virome-iPHoP",)
        else:
            host_environments = ("Virome-CHERRY",)
        if provide_mags is not None:
            host_environments = (*host_environments, GTDB_ENVIRONMENT)
        add_step(
            9,
            "votus_host_prediction",
            f"vOTU host prediction with {host_method}",
            "votus-host-prediction",
            host_environments,
            ("votus_cluster",),
        )

    add_step(
        10,
        "votus_anti_defense",
        "vOTU anti-defense system identification",
        "votus-anti-defense",
        MODULE_ENVIRONMENTS["votus-anti-defense"],
        ("votus_cluster",),
    )

    plan_metadata = dict(metadata or {})
    plan_metadata["taxonomy_classification"] = {
        "method": "integrated",
        "input_votus": str(output_dir / "02_votus_cluster" / "vOTUs.fasta"),
        "output_dir": str(output_dir / "03_taxonomy_classification"),
        "profile": dict(MAIN_RUN_TAXONOMY_PROFILE),
    }
    plan_metadata["lifestyle_prediction"] = {
        "method": "deephage",
        "input_votus": str(output_dir / "02_votus_cluster" / "vOTUs.fasta"),
        "output_dir": str(output_dir / "04_lifestyle_prediction"),
        "profile": dict(MAIN_RUN_LIFESTYLE_PROFILE),
    }
    plan_metadata["votus_mapping"] = {
        "input_votus": str(output_dir / "02_votus_cluster" / "vOTUs.fasta"),
        "input_reads": plan_metadata.get("input_reads"),
        "output_dir": str(output_dir / "05_votu_mapping"),
        "profile": dict(MAIN_RUN_VOTUS_MAPPING_PROFILE),
    }
    plan_metadata["votu_diversity"] = {
        "input_votus": str(output_dir / "02_votus_cluster" / "vOTUs.fasta"),
        "input_bams": str(output_dir / "05_votu_mapping" / "bam" / "*.sorted.bam"),
        "output_dir": str(output_dir / "07_votu_diversity"),
        "profile": dict(MAIN_RUN_VOTU_DIVERSITY_PROFILE),
    }
    plan_metadata["votus_amg"] = {
        "input_votus": str(output_dir / "02_votus_cluster" / "vOTUs.fasta"),
        "output_dir": str(output_dir / "08_votus_amg"),
        "profile": dict(MAIN_RUN_VOTUS_AMG_PROFILE),
    }
    plan_metadata["votus_anti_defense"] = {
        "input_votus": str(output_dir / "02_votus_cluster" / "vOTUs.fasta"),
        "output_dir": str(output_dir / "10_votus_anti_defense"),
        "profile": dict(MAIN_RUN_VOTUS_ANTI_DEFENSE_PROFILE),
    }
    plan_metadata["virus_binning"] = {
        "input_mode": "contigs",
        "input_viral_contigs": str(
            output_dir / "02_votus_cluster" / "checkv_filter" / "filtered_viruses.fasta"
        ),
        "input_bams": str(
            output_dir / "06_virus_binning" / "viral_contig_mapping" / "bam" / "*.sorted.bam"
        ),
        "output_dir": str(output_dir / "06_virus_binning"),
        "viral_genome_catalog": str(
            output_dir / "06_virus_binning" / "viral_genome_catalog.fasta"
        ),
        "profile": dict(MAIN_RUN_VIRUS_BINNING_PROFILE),
    }
    if host_predictions:
        host_metadata = {
            "method": host_method,
            "mode": "mag" if provide_mags is not None else "basic",
            "input_votus": str(output_dir / "02_votus_cluster" / "vOTUs.fasta"),
            "output_dir": str(output_dir / "09_votus_host_prediction"),
            "mag_directory": str(provide_mags) if provide_mags is not None else None,
        }
        plan_metadata["votus_host_prediction"] = host_metadata

    plan = WorkflowPlan(
        name="MetaVirome main-run",
        output_dir=output_dir,
        steps=steps,
        metadata=plan_metadata,
    )
    plan.validate()
    return plan
