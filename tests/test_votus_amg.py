from dataclasses import replace
from pathlib import Path

from click.testing import CliRunner

from MetaVirome.config import MODULE_ENVIRONMENTS
from MetaVirome.votus_amg.cli import _prepared_pair_from_directory, votus_amg_cmd
from MetaVirome.votus_amg.workflow import (
    MAIN_RUN_VOTUS_AMG_PROFILE,
    VOTUAMGConfig,
    build_votus_amg_commands,
    run_votus_amg,
)


def make_config(tmp_path, *, prepared=False):
    input_votus = tmp_path / "vOTUs.fasta"
    input_votus.write_text(">vOTU_1\n" + "A" * 5000 + "\n", encoding="utf-8")
    database_root = tmp_path / "db"
    dram_database = database_root / "dram_db"
    virsorter_database = database_root / "VirSorter2_db"
    dram_database.mkdir(parents=True)
    virsorter_database.mkdir()
    dram_config = dram_database / "DRAM_CONFIG.json"
    dram_config.write_text("{}\n", encoding="utf-8")
    environment_root = tmp_path / "envs"
    (environment_root / "Virome-DRAM-v").mkdir(parents=True)
    (environment_root / "Virome-VirSorter2").mkdir()
    prepared_fasta = None
    affi_table = None
    if prepared:
        prepared_dir = tmp_path / "prepared" / "for-dramv"
        prepared_dir.mkdir(parents=True)
        prepared_fasta = prepared_dir / "final-viral-combined-for-dramv.fa"
        prepared_fasta.write_text(">vOTU_1-cat_1\nAAAA\n", encoding="utf-8")
        affi_table = prepared_dir / "viral-affi-contigs-for-dramv.tab"
        affi_table.write_text(">vOTU_1|1|c\n", encoding="utf-8")
    return VOTUAMGConfig(
        input_votus=input_votus,
        output_dir=tmp_path / "08_votus_amg",
        database_root=database_root,
        conda_environment_root=environment_root,
        prepared_fasta=prepared_fasta,
        affi_table=affi_table,
    )


def test_environment_database_and_main_profile(tmp_path):
    config = make_config(tmp_path)

    assert MODULE_ENVIRONMENTS["votus-AMG"] == ("Virome-DRAM-v",)
    assert config.environment.name == "Virome-DRAM-v"
    assert config.dram_database.name == "dram_db"
    assert config.virsorter_database.name == "VirSorter2_db"
    assert config.resolved_dram_config.name == "DRAM_CONFIG.json"
    assert MAIN_RUN_VOTUS_AMG_PROFILE["virsorter_min_length"] == 1000
    assert MAIN_RUN_VOTUS_AMG_PROFILE["virsorter_viral_gene_enrich_off"] is False
    assert MAIN_RUN_VOTUS_AMG_PROFILE["max_auxiliary_score"] == 3


def test_automatic_mode_builds_standard_three_step_workflow(tmp_path):
    config = make_config(tmp_path)
    commands = build_votus_amg_commands(config)

    assert [command.name for command in commands] == [
        "Prepare final vOTUs for DRAM-v with VirSorter2",
        "Annotate vOTUs with DRAM-v",
        "Distill DRAM-v auxiliary metabolic genes",
    ]
    assert commands[0].environment.name == "Virome-VirSorter2"
    assert "--prep-for-dramv" in commands[0].argv
    assert "--viral-gene-enrich-off" not in commands[0].argv
    assert commands[1].environment.name == "Virome-DRAM-v"
    assert str(config.generated_prepared_fasta) in commands[1].argv
    assert str(config.generated_affi_table) in commands[1].argv
    assert "--max-auxiliary-score" in commands[2].argv


def test_prepared_mode_skips_virsorter2(tmp_path):
    config = make_config(tmp_path, prepared=True)
    commands = build_votus_amg_commands(config)

    assert len(commands) == 2
    assert all(command.environment.name == "Virome-DRAM-v" for command in commands)
    assert commands[0].name == "Annotate vOTUs with DRAM-v"
    assert str(config.prepared_fasta) in commands[0].argv


def test_automatic_mode_can_disable_viral_gene_enrichment_filter(tmp_path):
    config = replace(make_config(tmp_path), virsorter_viral_gene_enrich_off=True)

    commands = build_votus_amg_commands(config)

    assert "--viral-gene-enrich-off" in commands[0].argv


def test_prepared_directory_accepts_common_virsorter_layout(tmp_path):
    config = make_config(tmp_path, prepared=True)
    fasta, affi = _prepared_pair_from_directory(config.prepared_fasta.parent.parent)

    assert fasta == config.prepared_fasta
    assert affi == config.affi_table


class FakeExecutor:
    def validate(self, command):
        assert command.environment.is_dir()

    def run(self, command):
        for output in command.expected_outputs:
            output.parent.mkdir(parents=True, exist_ok=True)
            if output.name == "final-viral-combined-for-dramv.fa":
                output.write_text(">vOTU_1-cat_1\nAAAA\n", encoding="utf-8")
            elif output.name == "viral-affi-contigs-for-dramv.tab":
                output.write_text(">vOTU_1|1|c\n", encoding="utf-8")
            elif output.name == "annotations.tsv":
                output.write_text(
                    "gene\tscaffold\tauxiliary_score\tamg_flags\n"
                    "g1\tvOTU_1\t1\tM\n",
                    encoding="utf-8",
                )
            elif output.name == "amg_summary.tsv":
                output.write_text(
                    "gene\tscaffold\tauxiliary_score\n"
                    "g1\tvOTU_1\t1\n",
                    encoding="utf-8",
                )


def test_completed_workflow_publishes_canonical_results(tmp_path):
    config = make_config(tmp_path)
    run_votus_amg(config, executor=FakeExecutor())

    assert config.canonical_amg_summary.is_file()
    assert config.run_summary.is_file()
    assert "amg_rows\t1" in config.run_summary.read_text(encoding="utf-8")
    manifest = config.output_dir / "votus_amg_run.json"
    assert '"status": "completed"' in manifest.read_text(encoding="utf-8")


def test_cli_help_documents_inputs_and_official_controls():
    result = CliRunner().invoke(votus_amg_cmd, ["--help"])

    assert result.exit_code == 0
    assert "\x08" not in result.output
    assert "--virsorter-dramv-dir" in result.output
    assert "--virsorter-viral-gene-enrich-off" in result.output
    assert "--dramv-min-contig-size" in result.output
    assert "--dramv-max-auxiliary-score" in result.output
    assert "--dramv-remove-transposons" in result.output
    assert "08_votus_amg" in result.output
    assert "vOTUs_AMGs.tsv" in result.output


def test_dramv_wrapper_uses_english_comments_only():
    script = Path(__file__).resolve().parents[1] / "MetaVirome" / "scripts" / "run_dramv.py"
    source = script.read_text(encoding="utf-8")
    assert "DRAM-v" in source
    assert not any("\u4e00" <= character <= "\u9fff" for character in source)
