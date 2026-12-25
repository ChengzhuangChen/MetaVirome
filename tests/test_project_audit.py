"""Offline regressions for the installation and workflow audit."""

from dataclasses import replace
import importlib
import importlib.util
import io
import json
from pathlib import Path
import sys
from contextlib import redirect_stdout
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from MetaVirome.cli import cli
from MetaVirome.core.output_safety import validate_cleanup_targets
from MetaVirome.host_prediction.iphop import IphopHostPredictionConfig, prepare_iphop_output
from MetaVirome.votus_amg.workflow import VOTUAMGConfig, prepare_output_directory
from MetaVirome.taxonomy_classification.workflow import TaxonomyClassificationConfig, _validate_config


def write(path, text="payload\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_amg_force_rejects_input_inside_output_before_any_cleanup(tmp_path):
    root = tmp_path / "out"
    fasta = write(root / "02_dramv_annotate/input.fasta", ">v\nAAAA\n")
    earlier = write(root / "01_virsorter2_prep_for_dramv/keep.txt")
    config = VOTUAMGConfig(fasta, root, tmp_path / "db", tmp_path / "env")
    with pytest.raises(ValueError, match="protected"):
        prepare_output_directory(config, force=True, resume=False, dry_run=False)
    assert fasta.is_file() and earlier.is_file()


@pytest.mark.parametrize("field", ["prepared_fasta", "affi_table", "dram_config", "custom_distillate", "database_root", "conda_environment_root"])
def test_amg_force_protects_optional_inputs_and_resources(tmp_path, field):
    root = tmp_path / "out"
    fasta = write(tmp_path / "input.fasta", ">v\nAAAA\n")
    source = write(root / "logs/resource.txt")
    config = VOTUAMGConfig(fasta, root, tmp_path / "db", tmp_path / "env")
    config = replace(config, **{field: source})
    with pytest.raises(ValueError, match="protected"):
        prepare_output_directory(config, force=True, resume=False, dry_run=False)
    assert source.is_file()


def test_iphop_force_preserves_nested_input_and_previous_outputs(tmp_path):
    root = tmp_path / "out"
    fasta = write(root / "02_iphop_prediction/input.fasta", ">v\nAAAA\n")
    previous = write(root / "01_custom_iphop_database/keep.txt")
    config = IphopHostPredictionConfig(fasta, root, tmp_path / "db", tmp_path / "env")
    with pytest.raises(ValueError, match="protected"):
        prepare_iphop_output(config, force=True, resume=False, dry_run=False)
    assert fasta.is_file() and previous.is_file()


def test_phabox_automatic_gtdb_cleanup_protects_original_mags(tmp_path):
    from MetaVirome.host_prediction.workflow import HostPredictionConfig
    from MetaVirome.host_prediction.orchestrator import _preflight_output_state
    root = tmp_path / "out"
    fasta = write(tmp_path / "v.fasta", ">v\nAAAA\n")
    mag = write(root / "gtdbtk_classification/mags/M1.fa", ">m\nAAAA\n")
    config = HostPredictionConfig(fasta, root, tmp_path / "db", tmp_path / "env",
                                  mode="mag", mag_dir=mag.parent)
    with pytest.raises(ValueError, match="protected"):
        _preflight_output_state(config, force=True, resume=False, generated_gtdb=True)
    assert mag.is_file()


def main_args(tmp_path):
    for name in ("db", "env"):
        (tmp_path / name).mkdir(exist_ok=True)
    fasta = write(tmp_path / "contigs.fa", ">v\nAAAA\n")
    for mate in (1, 2):
        write(tmp_path / f"reads/S_R{mate}.fastq", "@s\nAAAA\n+\nIIII\n")
    return ["main-run", "-i", str(fasta), "-r", str(tmp_path / "reads"),
            "-o", str(tmp_path / "out"), "-d", str(tmp_path / "db"),
            "-c", str(tmp_path / "env")]


@pytest.mark.parametrize("extra", [[], ["--plan-only"]])
def test_mainrun_rejected_reuse_preserves_plan_and_execution(tmp_path, extra):
    args = main_args(tmp_path)
    old_plan = write(tmp_path / "out/MetaVirome_plan.json", '{"old":"plan"}')
    old_run = write(tmp_path / "out/MetaVirome_execution.json", '{"status":"completed"}')
    result = CliRunner().invoke(cli, args + extra)
    assert result.exit_code != 0 and "not changed" in result.output
    assert old_plan.read_text() == '{"old":"plan"}'
    assert old_run.read_text() == '{"status":"completed"}'


def test_separate_qc_results_do_not_block_mainrun_plan(tmp_path):
    args = main_args(tmp_path)
    write(tmp_path / "out/00_qc_assembly/qc_assembly_run.json", "{}")
    result = CliRunner().invoke(cli, args + ["--plan-only"])
    assert result.exit_code == 0, result.output


@pytest.mark.parametrize("changed", [False, True])
def test_mainrun_resume_checks_the_plan_before_replacing_records(tmp_path, changed):
    args = main_args(tmp_path)
    assert CliRunner().invoke(cli, args + ["--plan-only"]).exit_code == 0
    old_plan = (tmp_path / "out/MetaVirome_plan.json").read_text()
    old_run = write(tmp_path / "out/MetaVirome_execution.json", '{"status":"completed"}')
    mainrun = importlib.import_module("MetaVirome.commands.mainrun")
    options = ["--resume", "-l", "1000"] if changed else ["--resume"]
    with patch.object(mainrun, "_preflight_ready_modules"), patch.object(mainrun, "run_ready_main_workflow", return_value=[]) as run:
        result = CliRunner().invoke(cli, args + options)
    if changed:
        assert result.exit_code != 0 and "not changed" in result.output
        assert (tmp_path / "out/MetaVirome_plan.json").read_text() == old_plan
        assert old_run.read_text() == '{"status":"completed"}'
        run.assert_not_called()
    else:
        assert result.exit_code == 0, result.output
        run.assert_called_once()


def test_mainrun_protected_input_is_rejected_before_plan_write(tmp_path):
    args = main_args(tmp_path)
    fasta = write(tmp_path / "out/01_virus_identification/input.fa", ">v\nAAAA\n")
    args[args.index("-i") + 1] = str(fasta)
    result = CliRunner().invoke(cli, args + ["--force"])
    assert result.exit_code != 0 and "overlaps a protected" in result.output
    assert not (tmp_path / "out/MetaVirome_plan.json").exists()
    assert fasta.is_file()


def test_mainrun_protects_original_qc_reads_without_changing_them(tmp_path):
    args = main_args(tmp_path)
    # A QC output directory is an input to main-run, never its cleanup target.
    reads = tmp_path / "out/00_qc_assembly/clean_reads"
    for mate in (1, 2):
        write(reads / f"S_R{mate}.fastq", "@s\nAAAA\n+\nIIII\n")
    args[args.index("-r") + 1] = str(reads)
    result = CliRunner().invoke(cli, args + ["--plan-only"])
    assert result.exit_code == 0, result.output


def test_cleanup_rejects_all_targets_before_caller_removes_any(tmp_path):
    inside = write(tmp_path / "out/valid/file")
    with pytest.raises(ValueError, match="Unsafe"):
        validate_cleanup_targets(tmp_path / "out", [inside.parent, tmp_path / "outside"])
    assert inside.is_file()


@pytest.mark.parametrize("state", ["running", "failed", "malformed", "completed", "untracked"])
def test_database_check_only_includes_installation_state(tmp_path, state):
    path = Path(__file__).resolve().parents[1] / "databases/verify_databases.py"
    spec = importlib.util.spec_from_file_location("audit_verifier", path)
    verifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verifier)
    if state != "untracked":
        write(tmp_path / ".install/genomad.json", "bad-json" if state == "malformed" else json.dumps({"status": state}))
    with patch.object(sys, "argv", [str(path), str(tmp_path), "genomad", "--check-install-state"]), \
         patch.object(verifier, "validate_database", return_value=[]), redirect_stdout(io.StringIO()):
        code = verifier.main()
    assert code == (0 if state in ("completed", "untracked") else 1)


def test_vcontact_unimplemented_backend_is_rejected_by_api_and_cli(tmp_path):
    fasta = write(tmp_path / "v.fa", ">v\nAAAA\n")
    config = TaxonomyClassificationConfig(fasta, tmp_path / "out", tmp_path / "db", tmp_path / "env", vcontact_rel_mode="MMSeqs2")
    with pytest.raises(ValueError, match="not implemented"):
        _validate_config(config)
    result = CliRunner().invoke(cli, ["run", "tax-classification", "--vcontact-rel-mode", "MMSeqs2"])
    assert result.exit_code != 0
    assert "MMSeqs2" in result.output


def test_all_public_help_is_english_and_options_are_unambiguous():
    commands = [(cli, []), (cli.commands["main-run"], ["main-run"]),
                (cli.commands["run"], ["run"])]
    commands.extend((command, ["run", name]) for name, command in cli.commands["run"].commands.items())
    commands.extend((cli.commands[name], [name]) for name in ("download", "set_up_env"))
    import re
    for command, prefix in commands:
        names = [name for parameter in command.params for name in (*parameter.opts, *parameter.secondary_opts)]
        assert len(names) == len(set(names)), prefix
        for flag in ("--help", "-h"):
            result = CliRunner().invoke(cli, prefix + [flag])
            assert result.exit_code == 0, result.output
            assert not re.search(r"[\u4e00-\u9fff]", result.output)
