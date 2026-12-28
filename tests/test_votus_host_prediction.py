import ast
from pathlib import Path

from MetaVirome.host_prediction.iphop import (
    IphopHostPredictionConfig,
    build_iphop_commands,
    run_iphop_host_prediction,
)
from MetaVirome.workflows.main_run import build_main_run_plan


def _config(tmp_path, *, mags=False):
    votus = tmp_path / "vOTUs.fasta"
    votus.write_text(">vOTU_1\n" + "A" * 5000 + "\n", encoding="utf-8")
    db_root = tmp_path / "MetaVirome_db"
    (db_root / "iPHoP_db").mkdir(parents=True)
    env_root = tmp_path / "MetaVirome_conda_environments"
    (env_root / "Virome-host_prediction").mkdir(parents=True)
    mag_dir = None
    if mags:
        mag_dir = tmp_path / "MAGs"
        mag_dir.mkdir()
        (mag_dir / "1.fa").write_text(">contig_1\nACGT\n", encoding="utf-8")
        (db_root / "GTDB_R232_db").mkdir()
        (env_root / "Virome-gtdb-tk").mkdir()
    return IphopHostPredictionConfig(
        input_votus=votus,
        output_dir=tmp_path / "09_votus_host_prediction",
        database_root=db_root,
        conda_environment_root=env_root,
        mag_dir=mag_dir,
        threads=20,
    )


def test_iphop_paths_and_basic_command(tmp_path):
    config = _config(tmp_path)
    commands = build_iphop_commands(config)
    assert config.environment.name == "Virome-host_prediction"
    assert config.database.name == "iPHoP_db"
    assert len(commands) == 1
    command = commands[0]
    assert command.name == "Predict vOTU hosts with iPHoP"
    assert "--no-qc" in command.argv
    assert command.argv[command.argv.index("--min-score") + 1] == "90"


def test_iphop_mag_mode_builds_official_custom_database_sequence(tmp_path):
    config = _config(tmp_path, mags=True)
    commands = build_iphop_commands(config)
    assert [command.name for command in commands] == [
        "Prepare custom MAG FASTA files for iPHoP",
        "Build GTDB-Tk de novo trees for iPHoP",
        "Add custom MAGs to the iPHoP database",
        "Predict vOTU hosts with iPHoP",
    ]
    assert "run_gtdbtk_denovo.py" in commands[1].argv[1]
    assert commands[1].environment.name == "Virome-gtdb-tk"
    assert commands[2].environment.name == "Virome-host_prediction"
    assert str(config.custom_database) in commands[3].argv


def test_basic_iphop_run_publishes_canonical_tsv_and_manifest(tmp_path):
    config = _config(tmp_path)

    class Executor:
        def validate(self, command):
            return None

        def run(self, command):
            config.prediction_dir.mkdir(parents=True)
            config.genus_csv.write_text(
                "Virus,Host genus,Confidence score\n"
                "vOTU_1,Testus,95\n",
                encoding="utf-8",
            )
            config.genome_csv.write_text(
                "Virus,Host genome,Confidence score\n"
                "vOTU_1,MAG_1,95\n",
                encoding="utf-8",
            )
            config.detailed_csv.write_text(
                "Virus,Tool,Score\nvOTU_1,RaFAH,95\n",
                encoding="utf-8",
            )

    run_iphop_host_prediction(config, executor=Executor())
    assert config.canonical_result.read_text(encoding="utf-8").startswith(
        "Virus\tHost genus\tConfidence score"
    )
    assert '"status": "completed"' in (
        config.output_dir / "votus_host_prediction_run.json"
    ).read_text(encoding="utf-8")
    assert "genus_predictions\t1" in config.summary_tsv.read_text(encoding="utf-8")


def test_main_run_defaults_to_iphop_host_prediction(tmp_path):
    plan = build_main_run_plan(tmp_path / "out", "all")
    host = next(
        step for step in plan.steps if step.step_id == "votus_host_prediction"
    )
    assert host.module == "votus-host-prediction"
    assert host.output_dir.name == "09_votus_host_prediction"
    assert host.environments == ("Virome-host_prediction",)
    assert plan.metadata["votus_host_prediction"]["method"] == "iphop"


def test_host_prediction_python_sources_parse_and_use_english_comments():
    root = Path(__file__).resolve().parents[1] / "MetaVirome"
    paths = (
        root / "host_prediction" / "iphop.py",
        root / "scripts" / "prepare_iphop_mags.py",
        root / "scripts" / "run_gtdbtk_denovo.py",
        root / "scripts" / "run_iphop.py",
    )
    for path in paths:
        source = path.read_text(encoding="utf-8")
        ast.parse(source)
        for line in source.splitlines():
            if line.lstrip().startswith("#") and not line.startswith("#!"):
                assert not any("\u4e00" <= character <= "\u9fff" for character in line)
