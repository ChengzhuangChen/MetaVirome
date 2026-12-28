"""Command group for standalone MetaVirome modules."""

import click

from ..config import MODULE_ENVIRONMENTS
from ..host_prediction.cli import host_prediction_cmd
from ..lifestyle_prediction.cli import lifestyle_prediction_cmd
from ..qc_assembly.cli import qc_assembly_cmd
from ..taxonomy_classification.cli import taxonomy_classification_cmd
from ..virus_identification.cli import virus_identification_cmd
from ..virus_binning.cli import virus_binning_cmd
from ..votus_cluster.cli import votus_cluster_cmd
from ..votus_diversity.cli import votu_diversity_cmd
from ..votus_mapping.cli import votus_mapping_cmd
from ..votus_amg.cli import votus_amg_cmd
from ..votus_anti_defense.cli import votus_anti_defense_cmd
from .module_command import CONTEXT_SETTINGS, configure_module_output


class OrderedGroup(click.Group):
    """Display module commands in registration order."""

    def get_command(self, ctx, cmd_name):
        aliases = {"qc-assembly": "qc_assembly", "votus-amg": "votus-AMG"}
        return super().get_command(ctx, aliases.get(cmd_name, cmd_name))

    def list_commands(self, ctx):
        return list(self.commands)


@click.group(
    name="run",
    cls=OrderedGroup,
    short_help="Run an individual analysis module.",
    context_settings=CONTEXT_SETTINGS,
    help="Run one MetaVirome analysis module. Use MODULE --help for its parameters and examples. Aliases: qc-assembly, votus-amg.",
)
def run_group():
    """Entry point for standalone modules."""


MODULE_SUMMARIES = {
    "qc_assembly": "Quality-control paired reads and assemble contigs",
    "virus-identification": "Identify viral sequences with selected tools",
    "votus-cluster": "Curate viral sequences and construct vOTUs",
    "votus-tax-classification": "Annotate viral taxonomy",
    "votus-lifestyle-prediction": "Predict viral lifestyle",
    "virus-binning": "Reconstruct viral genomes by binning",
    "votus-mapping": "Map reads and quantify vOTU abundance",
    "votus-diversity": "Calculate viral population diversity",
    "votus-AMG": "Identify candidate auxiliary metabolic genes",
    "votus-anti-defense": "Identify viral anti-defense systems",
    "votus-host-prediction": "Predict hosts with iPHoP or PhaBOX2",
}


run_group.add_command(qc_assembly_cmd)
run_group.add_command(virus_identification_cmd)
run_group.add_command(votus_cluster_cmd)
run_group.add_command(taxonomy_classification_cmd)
run_group.add_command(lifestyle_prediction_cmd)
run_group.add_command(votus_mapping_cmd)
run_group.add_command(virus_binning_cmd)
run_group.add_command(votu_diversity_cmd)
run_group.add_command(votus_amg_cmd)
run_group.add_command(votus_anti_defense_cmd)
run_group.add_command(host_prediction_cmd)

for module_command in run_group.commands.values():
    configure_module_output(module_command)
