"""Offline regression coverage for resource preflight and verified resume."""

import importlib
import importlib.util
import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from MetaVirome.cli import cli
from MetaVirome.core.executor import CommandExecutionError, CommandSpec, CondaExecutor, completed_step_outputs_are_valid
from MetaVirome.host_prediction.workflow import (
    BASE_DATABASE_FILES, HostPredictionConfig, run_host_prediction,
    preflight_host_prediction_runtime, run_manifest_path,
)
from MetaVirome.votus_mapping.workflow import parse_input_reads, ReadPair, _validate_unique_pairs


ROOT = Path(__file__).resolve().parents[1]
mainrun = importlib.import_module("MetaVirome.commands.mainrun")


def write(path, content="payload\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def host_config(tmp_path):
    fasta = write(tmp_path / "v.fasta", ">v\n" + "A" * 5000 + "\n")
    config = HostPredictionConfig(fasta, tmp_path / "out", tmp_path / "db", tmp_path / "env")
    write(config.environment / "conda-meta/diamond.json", '{"name":"diamond","version":"1"}')
    for name in (*BASE_DATABASE_FILES, "CRISPRs_acc2host.pkl"):
        write(config.database / name)
    for suffix in (".nhr", ".nin", ".nsq"):
        write(config.database / ("crispr_db/allCRISPRs" + suffix))
    return config


class HostExecutor:
    def __init__(self, config):
        self.config, self.calls = config, 0

    def validate(self, command):
        pass

    def run(self, command):
        self.calls += 1
        write(self.config.result_tsv, "accession\thost\nv\tunknown\n")
        write(self.config.summary_json, '{"predictions":0}\n')


def test_phabox_repeated_resume_keeps_original_completion_record(tmp_path):
    config = host_config(tmp_path)
    executor = HostExecutor(config)
    run_host_prediction(config, executor=executor)
    saved = run_manifest_path(config).read_bytes()
    for _ in range(2):
        run_host_prediction(config, resume=True, executor=executor)
        assert run_manifest_path(config).read_bytes() == saved
    assert executor.calls == 1


@pytest.mark.parametrize("changed", ["result", "summary", "database", "environment"])
def test_phabox_resume_rejects_changed_outputs_or_resources_without_writes(tmp_path, changed):
    config = host_config(tmp_path)
    executor = HostExecutor(config)
    run_host_prediction(config, executor=executor)
    old_record = run_manifest_path(config).read_bytes()
    paths = {"result": config.result_tsv, "summary": config.summary_json,
             "database": config.database / BASE_DATABASE_FILES[0],
             "environment": config.environment / "conda-meta/diamond.json"}
    path = paths[changed]
    previous_stat = path.stat()
    content = path.read_bytes()
    path.write_bytes(bytes([content[0] ^ 1]) + content[1:])
    if changed in ("result", "summary", "environment"):
        os.utime(path, ns=(previous_stat.st_atime_ns, previous_stat.st_mtime_ns))
    with pytest.raises(RuntimeError, match="changed"):
        run_host_prediction(config, resume=True, executor=executor)
    assert executor.calls == 1
    assert run_manifest_path(config).read_bytes() == old_record


def test_phabox_legacy_unfingerprinted_results_are_not_silently_adopted(tmp_path):
    config = host_config(tmp_path)
    executor = HostExecutor(config)
    run_host_prediction(config, executor=executor)
    manifest = run_manifest_path(config)
    record = json.loads(manifest.read_text())
    del record["output_fingerprints"]
    manifest.write_text(json.dumps(record))
    with pytest.raises(RuntimeError, match="no saved fingerprints"):
        run_host_prediction(config, resume=True, executor=executor)
    assert executor.calls == 1


@pytest.mark.parametrize("suffix", [".nhr", ".nin", ".nsq"])
def test_phabox_rejects_incomplete_blast_database_before_execution(tmp_path, suffix):
    config = host_config(tmp_path)
    (config.database / ("crispr_db/allCRISPRs" + suffix)).unlink()
    with pytest.raises(FileNotFoundError, match="crispr_db"):
        preflight_host_prediction_runtime(config)


def test_phabox_rejects_empty_reference_payload(tmp_path):
    config = host_config(tmp_path)
    (config.database / "RefVirus.dmnd").write_text("")
    with pytest.raises(FileNotFoundError, match="RefVirus.dmnd"):
        preflight_host_prediction_runtime(config)


@pytest.mark.parametrize("method,mags,expected", [(None, False, None), ("iphop", False, "iphop"),
                                                ("iphop", True, "gtdb"), ("phabox2", True, "cherry")])
def test_main_database_preflight_selects_all_default_downstream_resources(tmp_path, method, mags, expected):
    virus = SimpleNamespace(database_root=tmp_path / "db", selected_methods=("geNomad",))
    host = None if method is None else SimpleNamespace(method=method, provide_mags=tmp_path / "mags" if mags else None)
    with pytest.raises(FileNotFoundError) as error:
        mainrun._preflight_installed_databases([virus], host)
    message = str(error.value)
    for key in ("genomad", "checkv", "tax", "vcontact3", "virsorter2", "dram", "antidefense"):
        assert f"{key}:" in message
    assert "vibrant:" not in message
    if expected:
        assert f"{expected}:" in message
    else:
        assert "iphop:" not in message and "cherry:" not in message


def test_main_database_preflight_rejects_failed_install_with_complete_genomad_files(tmp_path):
    source = ROOT / "databases/verify_databases.py"
    spec = importlib.util.spec_from_file_location("second_audit_verifier", source)
    verifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verifier)
    for name in verifier.REQUIRED_PATHS["genomad"]:
        write(tmp_path / "db/geNomad_db" / name)
    write(tmp_path / "db/.install/genomad.json", '{"status":"failed"}')
    assert verifier.validate_database(tmp_path / "db", "genomad") == []
    virus = SimpleNamespace(database_root=tmp_path / "db", selected_methods=("geNomad",))
    with pytest.raises(FileNotFoundError, match="genomad: installation did not complete"):
        mainrun._preflight_installed_databases([virus])


@pytest.mark.parametrize("value", [[], None, 3, "completed"])
def test_executor_rejects_non_object_step_records(tmp_path, value):
    output = write(tmp_path / "result.txt")
    spec = CommandSpec("test", tmp_path, ("true",), tmp_path, tmp_path / "step.log", (output,))
    write(tmp_path / "step.log.json", json.dumps(value))
    assert not completed_step_outputs_are_valid(spec)


def test_missing_output_cannot_pass_even_when_saved_record_also_says_missing(tmp_path):
    output = tmp_path / "missing.txt"
    spec = CommandSpec("test", tmp_path, ("true",), tmp_path, tmp_path / "step.log", (output,))
    write(tmp_path / "step.log.json", json.dumps({"status": "completed", "expected_outputs": [str(output)],
          "output_validation": CondaExecutor._output_details((output,))}))
    assert not completed_step_outputs_are_valid(spec)


@pytest.mark.parametrize("error_name", ["stat_error", "sha256_error"])
def test_executor_does_not_complete_unreadable_output(tmp_path, error_name):
    output = write(tmp_path / "result.txt")
    spec = CommandSpec("test", tmp_path, ("true",), tmp_path, tmp_path / "step.log", (output,))
    details = [{"path": str(output), "exists": True, "kind": "file", error_name: "permission denied"}]
    with patch("MetaVirome.core.executor.subprocess.run", return_value=subprocess.CompletedProcess([], 0)), \
         patch.object(CondaExecutor, "_output_details", return_value=details):
        with pytest.raises(CommandExecutionError, match="output validation failed"):
            CondaExecutor().run(spec)
    record = json.loads((tmp_path / "step.log.json").read_text())
    assert record["status"] == "failed"


@pytest.mark.parametrize("option", [["--virsorter-min-score", "0.7"], ["--virsorter-keep-tmpdir"],
                                    ["--virsorter-include-groups", "dsDNAphage"]])
def test_amg_does_not_silently_ignore_preparation_parameters(tmp_path, option):
    fasta = write(tmp_path / "v.fa", ">v\nAAAA\n")
    prepared = tmp_path / "prepared"
    prepared.mkdir()
    for directory in ("db", "env"):
        (tmp_path / directory).mkdir()
    args = ["run", "votus-AMG", "-i", str(fasta), "-o", str(tmp_path / "out"),
            "-d", str(tmp_path / "db"), "-c", str(tmp_path / "env"),
            "--virsorter-dramv-dir", str(prepared), *option]
    result = CliRunner().invoke(cli, args)
    assert result.exit_code != 0 and "skip VirSorter2" in result.output
    assert not (tmp_path / "out").exists()


def test_duplicate_explicit_reads_are_not_renamed_and_counted_again(tmp_path):
    r1 = write(tmp_path / "S_R1.fastq")
    r2 = write(tmp_path / "S_R2.fastq")
    with pytest.raises(ValueError, match="reused"):
        parse_input_reads(f"{r1},{r2};{r1},{r2}")


def test_sample_ids_are_case_insensitively_unique_for_api_inputs(tmp_path):
    pairs = [ReadPair(name, tmp_path / f"{i}_R1.fastq", tmp_path / f"{i}_R2.fastq")
             for i, name in enumerate(("Sample", "sample"))]
    with pytest.raises(ValueError, match="case-insensitive"):
        _validate_unique_pairs(pairs)


def test_environment_probes_cover_every_tool_and_verify_bundled_core_models():
    source = ROOT / "environments/check_environment.py"
    spec = importlib.util.spec_from_file_location("second_audit_environments", source)
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    assert set(checker.WRAPPER_SCRIPTS) == set(checker.REQUIREMENTS) - {"MetaVirome"}
    for paths in checker.WRAPPER_SCRIPTS.values():
        for path in paths:
            assert (ROOT / "MetaVirome" / path).is_file()
    installer = (ROOT / "environments/install_environments.sh").read_text()
    assert "check_core_package()" in installer
    assert installer.count("    check_core_package") == 2
    assert "Bundled DeePhage models are missing or corrupted" in installer
