from argparse import Namespace
import csv
from dataclasses import replace
import json
from pathlib import Path

import numpy as np

from MetaVirome.config import MODULE_ENVIRONMENTS
from MetaVirome.core.executor import CondaExecutor
from MetaVirome.lifestyle_prediction import deephage
from MetaVirome.lifestyle_prediction.workflow import (
    MAIN_RUN_LIFESTYLE_PROFILE,
    LifestylePredictionConfig,
    build_lifestyle_commands,
    run_lifestyle_prediction,
)
from MetaVirome.scripts.normalize_lifestyle_predictions import (
    normalize_predictions,
)
from MetaVirome.scripts.run_phatyp import (
    build_command,
    find_result_table,
    validate_midfolder,
    validate_protein_mapping,
)
from MetaVirome.workflows.main_run import build_main_run_plan


def write_fasta(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for identifier, sequence in records:
            handle.write(f">{identifier}\n{sequence}\n")


def make_config(tmp_path, method="deephage"):
    input_votus = tmp_path / "02_votus_cluster" / "vOTUs.fasta"
    write_fasta(
        input_votus,
        [("vOTU_1", "A" * 6000), ("vOTU_2", "C" * 3000)],
    )
    env_root = tmp_path / "envs"
    (env_root / "Virome-DeePhage").mkdir(parents=True)
    (env_root / "Virome-PhaBOX2").mkdir(parents=True)
    db_root = tmp_path / "MetaVirome_db"
    (db_root / "phabox2_db").mkdir(parents=True)
    return LifestylePredictionConfig(
        input_votus=input_votus,
        output_dir=tmp_path / "04_lifestyle_prediction",
        database_root=db_root,
        conda_environment_root=env_root,
        method=method,
        deephage_verify_checksums=False,
    )


def test_deephage_does_not_require_database_root(tmp_path):
    config = make_config(tmp_path)
    config = LifestylePredictionConfig(
        input_votus=config.input_votus,
        output_dir=config.output_dir,
        database_root=None,
        conda_environment_root=config.conda_environment_root,
        method="deephage",
        deephage_verify_checksums=False,
    )

    commands = build_lifestyle_commands(config)
    assert commands[0].name == "DeePhage lifestyle prediction"


def test_phatyp_requires_database_root(tmp_path):
    config = make_config(tmp_path, method="phatyp")
    config = LifestylePredictionConfig(
        input_votus=config.input_votus,
        output_dir=config.output_dir,
        database_root=None,
        conda_environment_root=config.conda_environment_root,
        method="phatyp",
    )

    try:
        run_lifestyle_prediction(config, dry_run=True)
    except ValueError as error:
        assert "database_root" in str(error)
    else:
        raise AssertionError("PhaTYP accepted a missing database root")


def test_deephage_default_command_and_main_run_profile(tmp_path):
    config = make_config(tmp_path)
    commands = build_lifestyle_commands(config)

    assert MODULE_ENVIRONMENTS["votus-lifestyle-prediction"] == (
        "Virome-DeePhage",
        "Virome-PhaBOX2",
    )
    assert MAIN_RUN_LIFESTYLE_PROFILE["method"] == "deephage"
    assert MAIN_RUN_LIFESTYLE_PROFILE["deephage_cutoff"] == 0.4
    assert [command.name for command in commands] == [
        "DeePhage lifestyle prediction",
        "Publish canonical lifestyle predictions",
    ]
    tool = commands[0]
    assert tool.environment.name == "Virome-DeePhage"
    assert tool.argv[tool.argv.index("--model-dir") + 1] == str(
        config.deephage_model_dir
    )
    assert config.deephage_model_dir == (
        Path(deephage.__file__).resolve().parent / "deephage_models"
    )
    assert tool.argv[tool.argv.index("--cutoff") + 1] == "0.4"
    assert tool.argv[tool.argv.index("--batch-size") + 1] == "128"
    assert "--skip-checksum-verification" in tool.argv
    assert tool.extra_environment["OMP_NUM_THREADS"] == "8"
    assert config.final_table in commands[1].expected_outputs

    plan = build_main_run_plan(tmp_path / "main", "all", False, None)
    step = next(item for item in plan.steps if item.module == "votus-lifestyle-prediction")
    assert step.output_dir.name == "04_lifestyle_prediction"
    assert step.environments == ("Virome-DeePhage",)
    assert plan.metadata["lifestyle_prediction"]["method"] == "deephage"


def test_deephage_models_are_bundled_and_checksum_verified(tmp_path):
    config = make_config(tmp_path)
    assert config.deephage_model_dir.is_dir()
    assert {
        path.name for path in config.deephage_model_dir.glob("*.h5")
    } == set(deephage.MODEL_FILES.values())
    assert deephage.verify_model_checksums(config.deephage_model_dir) == "verified"


def test_phatyp_command_uses_phabox2_environment_and_database(tmp_path):
    base = make_config(tmp_path, method="phatyp")
    proteins = tmp_path / "vOTUs_proteins.faa"
    write_fasta(proteins, [("vOTU_1_1", "M" * 100)])
    config = LifestylePredictionConfig(
        input_votus=base.input_votus,
        output_dir=base.output_dir,
        database_root=base.database_root,
        conda_environment_root=base.conda_environment_root,
        method="phatyp",
        threads=20,
        phatyp_min_length=4000,
        phatyp_proteins=proteins,
        phatyp_midfolder="custom_intermediate",
        phatyp_protein_coverage=65.0,
        phatyp_result_file=Path("final_prediction.csv"),
        phatyp_runtime_check=False,
    )
    commands = build_lifestyle_commands(config)
    tool = commands[0]

    assert tool.name == "PhaTYP lifestyle prediction"
    assert tool.environment.name == "Virome-PhaBOX2"
    assert config.phabox2_database == base.database_root / "phabox2_db"
    assert tool.argv[tool.argv.index("--database") + 1] == str(
        base.database_root / "phabox2_db"
    )
    assert tool.argv[tool.argv.index("--threads") + 1] == "20"
    assert tool.argv[tool.argv.index("--min-length") + 1] == "4000"
    assert tool.argv[tool.argv.index("--proteins") + 1] == str(proteins)
    assert tool.argv[tool.argv.index("--midfolder") + 1] == "custom_intermediate"
    assert tool.argv[tool.argv.index("--protein-coverage") + 1] == "65.0"
    assert tool.argv[tool.argv.index("--result-file") + 1] == "final_prediction.csv"
    assert "--skip-runtime-check" in tool.argv
    publish = commands[1].argv
    assert publish[publish.index("--minimum-predicted-length") + 1] == "4000"

    phabox_command = build_command(
        Namespace(
            input=config.input_votus,
            output_dir=tmp_path / "phabox_output",
            database=config.phabox2_database,
            threads=config.threads,
            min_length=config.phatyp_min_length,
            proteins=config.phatyp_proteins,
            midfolder=config.phatyp_midfolder,
            protein_coverage=config.phatyp_protein_coverage,
        ),
        "/env/bin/phabox2",
    )
    assert phabox_command[phabox_command.index("--proteins") + 1] == str(proteins)
    assert phabox_command[phabox_command.index("--midfolder") + 1] == (
        "custom_intermediate"
    )
    assert phabox_command[phabox_command.index("--cov") + 1] == "65.0"

    default_arguments = build_lifestyle_commands(
        make_config(tmp_path / "defaults", method="phatyp")
    )[0].argv
    assert "--proteins" not in default_arguments
    assert "--midfolder" not in default_arguments
    assert "--protein-coverage" not in default_arguments


def test_phatyp_midfolder_cannot_escape_managed_output(tmp_path):
    config = replace(
        make_config(tmp_path, method="phatyp"),
        phatyp_midfolder="../outside",
    )
    try:
        run_lifestyle_prediction(config, dry_run=True)
    except ValueError as error:
        assert "safe relative path" in str(error)
    else:
        raise AssertionError("Unsafe PhaTYP midfolder was accepted")


def test_phatyp_precomputed_proteins_map_by_final_underscore(tmp_path):
    config = make_config(tmp_path, method="phatyp")
    proteins = tmp_path / "mixed_proteins.faa"
    write_fasta(
        proteins,
        [
            ("vOTU_1_1", "M" * 20),
            ("vOTU_2_4", "M" * 20),
            ("other_contig_1", "M" * 20),
            ("malformed", "M" * 20),
        ],
    )

    summary = validate_protein_mapping(config.input_votus, proteins)

    assert summary == {
        "total": 4,
        "mapped": 2,
        "unmatched": 1,
        "malformed": 1,
    }


def test_phatyp_precomputed_proteins_require_at_least_one_matching_votu(tmp_path):
    config = make_config(tmp_path, method="phatyp")
    proteins = tmp_path / "unmatched_proteins.faa"
    write_fasta(proteins, [("other_contig_1", "M" * 20)])

    try:
        run_lifestyle_prediction(
            replace(config, phatyp_proteins=proteins),
            dry_run=True,
        )
    except ValueError as error:
        assert "<vOTU_ID>_<ORF_ID>" in str(error)
    else:
        raise AssertionError("Unmapped PhaTYP proteins were accepted")


def test_phatyp_midfolder_rejects_reserved_phabox2_outputs():
    for value in (
        "final_prediction",
        "final_prediction/custom",
        "filtered_contigs.fa",
    ):
        try:
            validate_midfolder(value)
        except ValueError as error:
            assert "reserved PhaBOX2 output path" in str(error)
        else:
            raise AssertionError(f"Reserved PhaTYP midfolder was accepted: {value}")


class ConstantModel:
    def __init__(self, value):
        self.value = value

    def predict(self, inputs, batch_size=None, verbose=0):
        return np.full((len(inputs), 1), self.value, dtype=np.float32)


def test_deephage_preprocessing_and_cutoff_boundaries():
    matrix, unknown = deephage.encode_one_hot("ACGTZ", 5)
    np.testing.assert_array_equal(matrix[0], [0, 0, 0, 1])
    np.testing.assert_array_equal(matrix[1], [0, 0, 1, 0])
    np.testing.assert_array_equal(matrix[2], [0, 1, 0, 0])
    np.testing.assert_array_equal(matrix[3], [1, 0, 0, 0])
    np.testing.assert_array_equal(matrix[4], [0, 0, 0, 0])
    assert unknown == {"Z"}
    assert deephage.classify_score(0.3, 0.4) == "temperate"
    assert deephage.classify_score(0.4, 0.4) == "uncertain_temperate"
    assert deephage.classify_score(0.6, 0.4) == "uncertain_virulent"
    assert deephage.classify_score(0.7, 0.4) == "virulent"

    models = {
        400: ConstantModel(0.2),
        800: ConstantModel(0.3),
        1200: ConstantModel(0.4),
        1800: ConstantModel(0.8),
    }
    score, _ = deephage.predict_sequence("A" * 1801, models)
    assert abs(score - ((1800 * 0.8 + 400 * 0.2) / 2200.0)) < 1e-6


def test_deephage_normalization_requires_all_votu_ids(tmp_path):
    input_fasta = tmp_path / "vOTUs.fasta"
    write_fasta(input_fasta, [("v1", "A" * 1000), ("v2", "C" * 1200)])
    raw = tmp_path / "deephage.csv"
    raw.write_text(
        "Header,Length,lifestyle_score,possible_lifestyle\n"
        "v1,1000,0.2,temperate\n"
        "v2,1200,0.8,virulent\n",
        encoding="utf-8",
    )
    output = tmp_path / "vOTU_lifestyle.tsv"
    summary = tmp_path / "summary.tsv"
    normalize_predictions(input_fasta, raw, output, summary, "deephage")

    with output.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))
    assert [row["votu_id"] for row in rows] == ["v1", "v2"]
    assert [row["lifestyle"] for row in rows] == ["temperate", "virulent"]
    assert all(row["status"] == "predicted" for row in rows)


def test_phatyp_normalization_retains_short_unpredicted_votus(tmp_path):
    input_fasta = tmp_path / "vOTUs.fasta"
    write_fasta(input_fasta, [("long", "A" * 6000), ("short", "C" * 3000)])
    raw = tmp_path / "phatyp.tsv"
    raw.write_text(
        "Accession\tLifestyle\tScore\nlong\tLytic\t0.95\n",
        encoding="utf-8",
    )
    output = tmp_path / "vOTU_lifestyle.tsv"
    summary = tmp_path / "summary.tsv"
    normalize_predictions(
        input_fasta,
        raw,
        output,
        summary,
        "phatyp",
        minimum_predicted_length=5000,
    )

    with output.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))
    assert rows[0]["lifestyle"] == "virulent"
    assert rows[1]["lifestyle"] == "not_predicted"
    assert rows[1]["status"] == "below_minimum_length"


def test_phatyp_result_discovery_uses_table_schema(tmp_path):
    output_dir = tmp_path / "phabox"
    output_dir.mkdir()
    (output_dir / "unrelated.tsv").write_text("name\tvalue\na\t1\n", encoding="utf-8")
    result = output_dir / "final_prediction.csv"
    result.write_text("Accession,Lifestyle,Score\nv1,Temperate,0.9\n", encoding="utf-8")
    assert find_result_table(output_dir) == result.resolve()


def test_phatyp_official_result_path_has_priority(tmp_path):
    output_dir = tmp_path / "phabox"
    official = output_dir / "final_prediction" / "phatyp_prediction.tsv"
    official.parent.mkdir(parents=True)
    official.write_text(
        "Accession\tTYPE\tPhaTYPScore\nv1\ttemperate\t0.91\n",
        encoding="utf-8",
    )
    alternative = output_dir / "alternative.tsv"
    alternative.write_text(
        "Accession\tLifestyle\tScore\nv1\tvirulent\t0.8\n",
        encoding="utf-8",
    )
    assert find_result_table(output_dir) == official.resolve()


def test_phatyp_named_columns_and_extended_labels_are_normalized(tmp_path):
    input_fasta = tmp_path / "vOTUs.fasta"
    write_fasta(
        input_fasta,
        [("temperate_votu", "A" * 6000), ("virulent_votu", "C" * 6000)],
    )
    raw = tmp_path / "phatyp.csv"
    raw.write_text(
        "Accession,PhaTYP,PhaTYP_score\n"
        "temperate_votu,Temperate phage,0.81\n"
        "virulent_votu,Virulent phage,0.93\n",
        encoding="utf-8",
    )
    assert find_result_table(tmp_path, raw) == raw

    output = tmp_path / "vOTU_lifestyle.tsv"
    summary = tmp_path / "summary.tsv"
    normalize_predictions(input_fasta, raw, output, summary, "phatyp", 5000)
    with output.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))
    assert [row["lifestyle"] for row in rows] == ["temperate", "virulent"]
    assert [row["score"] for row in rows] == ["0.81", "0.93"]


def test_current_phatyp_type_schema_and_filtered_rows_are_normalized(tmp_path):
    input_fasta = tmp_path / "vOTUs.fasta"
    write_fasta(input_fasta, [("long", "A" * 6000), ("short", "C" * 3000)])
    raw = tmp_path / "phatyp_prediction.tsv"
    raw.write_text(
        "Accession\tLength\tTYPE\tPhaTYPScore\n"
        "long\t6000\tvirulent\t0.94\n"
        "short\t3000\tfiltered by length\t0\n",
        encoding="utf-8",
    )
    output = tmp_path / "vOTU_lifestyle.tsv"
    summary = tmp_path / "summary.tsv"
    normalize_predictions(input_fasta, raw, output, summary, "phatyp", 5000)
    with output.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))
    assert rows[0]["lifestyle"] == "virulent"
    assert rows[0]["score"] == "0.94"
    assert rows[1]["lifestyle"] == "not_predicted"
    assert rows[1]["status"] == "below_minimum_length"


class CreatingExecutor:
    def __init__(self):
        self.ran = []

    def validate(self, command):
        assert command.environment.is_dir()
        assert command.work_dir.is_dir()

    def run(self, command, dry_run=False):
        self.ran.append(command.name)
        for output in command.expected_outputs:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text("test output\n", encoding="utf-8")
        manifest = command.log_file.with_suffix(command.log_file.suffix + ".json")
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(
            json.dumps(
                {
                    "status": "completed",
                    "expected_outputs": [str(path) for path in command.expected_outputs],
                    "output_validation": CondaExecutor._output_details(
                        command.expected_outputs
                    ),
                }
            ),
            encoding="utf-8",
        )


def test_workflow_resume_detects_tampered_tool_output(tmp_path):
    config = make_config(tmp_path)
    commands = run_lifestyle_prediction(config, executor=CreatingExecutor())
    resume_executor = CreatingExecutor()
    run_lifestyle_prediction(config, executor=resume_executor, resume=True)
    assert resume_executor.ran == []

    commands[0].expected_outputs[0].write_text("tampered\n", encoding="utf-8")
    tampered_executor = CreatingExecutor()
    run_lifestyle_prediction(config, executor=tampered_executor, resume=True)
    assert tampered_executor.ran == [
        "DeePhage lifestyle prediction",
        "Publish canonical lifestyle predictions",
    ]


def test_help_source_is_detailed_english_and_registered():
    project_root = Path(__file__).resolve().parents[1]
    cli_source = (
        project_root / "MetaVirome" / "lifestyle_prediction" / "cli.py"
    ).read_text(encoding="utf-8")
    run_source = (
        project_root / "MetaVirome" / "commands" / "run.py"
    ).read_text(encoding="utf-8")
    for text in (
        "METHOD=deephage",
        "METHOD=phatyp",
        "--deephage-cutoff",
        "--phatyp-min-length",
        "--phatyp-proteins",
        "--phatyp-midfolder",
        "--phatyp-protein-coverage",
        "OUTPUT/vOTU_lifestyle.tsv",
    ):
        assert text in cli_source
    assert "run_group.add_command(lifestyle_prediction_cmd)" in run_source
