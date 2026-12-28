import csv
from pathlib import Path

from click.testing import CliRunner

from MetaVirome.config import DATABASE_SUBDIRECTORIES, MODULE_ENVIRONMENTS
from MetaVirome.scripts.prepare_antidefense_input import prepare_input
from MetaVirome.scripts.summarize_antidefense import summarize
from MetaVirome.votus_anti_defense.cli import votus_anti_defense_cmd
from MetaVirome.votus_anti_defense.workflow import (
    AntiDefenseConfig,
    build_antidefense_commands,
    run_votus_anti_defense,
)
from MetaVirome.workflows.main_run import build_main_run_plan


def make_config(tmp_path):
    input_votus = tmp_path / "02_votus_cluster" / "vOTUs.fasta"
    input_votus.parent.mkdir(parents=True)
    input_votus.write_text(
        ">vOTU_1 first record\n" + "ACGT" * 1000 + "\n",
        encoding="utf-8",
    )
    environment_root = tmp_path / "envs"
    (environment_root / "Virome-AntiDefenseFinder").mkdir(parents=True)
    database_root = tmp_path / "MetaVirome_db"
    model_root = database_root / "antidefense-finder_db"
    (model_root / "defense-finder-models" / "definitions" / "ADF").mkdir(
        parents=True
    )
    (model_root / "defense-finder-models" / "definitions" / "ADF" / "Acr.xml").write_text(
        "<model/>\n", encoding="utf-8"
    )
    (model_root / "defense-finder-models" / "profiles").mkdir()
    (model_root / "CasFinder").mkdir()
    return AntiDefenseConfig(
        input_votus=input_votus,
        output_dir=tmp_path / "10_votus_anti_defense",
        database_root=database_root,
        conda_environment_root=environment_root,
        threads=12,
    )


def test_environment_database_and_default_command(tmp_path):
    config = make_config(tmp_path)
    commands = build_antidefense_commands(config)

    assert MODULE_ENVIRONMENTS["votus-anti-defense"] == ("Virome-AntiDefenseFinder",)
    assert DATABASE_SUBDIRECTORIES["votus-anti-defense"] == "antidefense-finder_db"
    assert config.environment.name == "Virome-AntiDefenseFinder"
    assert config.model_database.name == "antidefense-finder_db"
    assert [command.name for command in commands] == [
        "Validate AntiDefenseFinder runtime compatibility",
        "Prepare vOTU nucleotide input for AntiDefenseFinder",
        "Predict vOTU anti-defense systems with AntiDefenseFinder",
        "Map and summarize vOTU anti-defense predictions",
    ]
    tool = commands[2]
    assert "--antidefensefinder-only" in tool.argv
    assert tool.argv[tool.argv.index("--db-type") + 1] == "gembase"
    assert tool.argv[tool.argv.index("--coverage") + 1] == "0.4"
    assert tool.argv[tool.argv.index("--workers") + 1] == "12"
    assert "--preserve-raw" in tool.argv
    assert "--skip-model-version-check" in tool.argv
    assert "--no-cut-ga" not in tool.argv


def test_main_run_includes_default_antidefense_step(tmp_path):
    plan = build_main_run_plan(tmp_path / "out", "all", False, None)
    step = next(
        item for item in plan.steps if item.step_id == "votus_anti_defense"
    )

    assert step.module == "votus-anti-defense"
    assert step.output_dir.name == "10_votus_anti_defense"
    assert step.environments == ("Virome-AntiDefenseFinder",)
    assert step.dependencies == ("votus_cluster",)
    metadata = plan.metadata["votus_anti_defense"]
    assert Path(metadata["input_votus"]).name == "vOTUs.fasta"
    assert metadata["profile"]["coverage"] == 0.4
    assert metadata["profile"]["db_type"] == "gembase"


def test_prepare_and_summarize_restore_original_votu_ids(tmp_path):
    source = tmp_path / "vOTUs.fasta"
    source.write_text(
        ">vOTU_A complete header\n" + "A" * 900 + "\n"
        ">vOTU_B\n" + "C" * 600 + "\n",
        encoding="utf-8",
    )
    clean = tmp_path / "input" / "vOTUs.fasta"
    id_map = tmp_path / "input" / "vOTU_id_map.tsv"
    assert prepare_input(source, clean, id_map) == 2
    assert ">MVV0000001" in clean.read_text(encoding="utf-8")

    result = tmp_path / "result"
    result.mkdir()
    (result / "vOTUs.prt").write_text(
        ">MVV0000001_1 # 1 # 300 # 1 # ID=1_1\n" + "M" * 100 + "\n"
        ">MVV0000002_1 # 1 # 300 # 1 # ID=2_1\n" + "M" * 100 + "\n",
        encoding="utf-8",
    )
    (result / "vOTUs_defense_finder_systems.tsv").write_text(
        "sys_id\ttype\tsubtype\tprotein_in_syst\tsys_beg\tsys_end\tactivity\n"
        "sys_1\tAcr\tAcr_example\tMVV0000001_1\tMVV0000001_1\tMVV0000001_1\tantidefense\n",
        encoding="utf-8",
    )
    (result / "vOTUs_defense_finder_genes.tsv").write_text(
        "sys_id\thit_id\treplicon\tactivity\n"
        "sys_1\tMVV0000001_1\tMVV0000001\tantidefense\n",
        encoding="utf-8",
    )
    (result / "vOTUs_defense_finder_hmmer.tsv").write_text(
        "hit_id\tgene_name\treplicon\n"
        "MVV0000001_1\tAcr_example\tMVV0000001\n",
        encoding="utf-8",
    )

    output = tmp_path / "summary"
    metrics = summarize(id_map, result, output, "vOTUs")
    with (output / "vOTU_antidefense_summary.tsv").open(
        encoding="utf-8", newline=""
    ) as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))
    assert metrics["input_vOTUs"] == 2
    assert metrics["antidefense_systems"] == 1
    assert rows[0]["vOTU_id"] == "vOTU_A"
    assert rows[0]["status"] == "system_detected"
    assert rows[1]["vOTU_id"] == "vOTU_B"
    assert rows[1]["status"] == "no_hit"


def test_summarize_accepts_a_run_with_no_antidefense_hits(tmp_path):
    source = tmp_path / "vOTUs.fasta"
    source.write_text(">vOTU_zero\n" + "A" * 900 + "\n", encoding="utf-8")
    clean = tmp_path / "input" / "vOTUs.fasta"
    id_map = tmp_path / "input" / "vOTU_id_map.tsv"
    prepare_input(source, clean, id_map)

    result = tmp_path / "result"
    result.mkdir()
    (result / "vOTUs.prt").write_text(
        ">MVV0000001_1 # 1 # 300 # 1 # ID=1_1\n" + "M" * 100 + "\n",
        encoding="utf-8",
    )
    (result / "vOTUs_defense_finder_systems.tsv").write_text(
        "sys_id\ttype\tsubtype\tprotein_in_syst\tsys_beg\tsys_end\tactivity\n",
        encoding="utf-8",
    )
    (result / "vOTUs_defense_finder_genes.tsv").write_text(
        "sys_id\thit_id\treplicon\tactivity\n", encoding="utf-8"
    )
    (result / "vOTUs_defense_finder_hmmer.tsv").write_text(
        "hit_id\tgene_name\treplicon\n", encoding="utf-8"
    )

    output = tmp_path / "summary"
    metrics = summarize(id_map, result, output, "vOTUs")
    with (output / "vOTU_antidefense_summary.tsv").open(
        encoding="utf-8", newline=""
    ) as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))

    assert metrics["antidefense_systems"] == 0
    assert metrics["system_positive_vOTUs"] == 0
    assert metrics["hmm_hit_proteins"] == 0
    assert rows[0]["vOTU_id"] == "vOTU_zero"
    assert rows[0]["status"] == "no_hit"
    assert (output / "antidefense_type_summary.tsv").read_text(
        encoding="utf-8"
    ) == "type\tsubtype\tsystems\tpositive_vOTUs\tunique_proteins\n"


def test_cli_help_documents_official_controls_and_resources():
    result = CliRunner().invoke(votus_anti_defense_cmd, ["--help"])

    assert result.exit_code == 0
    assert "--coverage" in result.output
    assert "--db-type" in result.output
    assert "--no-cut-ga" in result.output
    assert "--skip-model-version-check" in result.output
    assert "antidefense-finder_db" in result.output
    assert "vOTU_antidefense_summary.tsv" in result.output


def test_dry_run_builds_plan_without_creating_output(tmp_path):
    config = make_config(tmp_path)

    commands = run_votus_anti_defense(config, dry_run=True)

    assert len(commands) == 4
    assert not config.output_dir.exists()


def test_new_python_scripts_use_english_comments_only():
    scripts = Path(__file__).resolve().parents[1] / "MetaVirome" / "scripts"
    for filename in (
        "check_antidefense_runtime.py",
        "prepare_antidefense_input.py",
        "summarize_antidefense.py",
    ):
        source = (scripts / filename).read_text(encoding="utf-8")
        assert not any("\u4e00" <= character <= "\u9fff" for character in source)
