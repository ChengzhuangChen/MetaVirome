"""Offline public CLI checks with placeholders and no analysis tools."""
import gzip
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch

from Bio.SeqIO.QualityIO import FastqGeneralIterator
from click.testing import CliRunner
from MetaVirome.cli import cli
from MetaVirome.commands import mainrun
from MetaVirome.core.executor import CommandSpec, CondaExecutor
from MetaVirome.core.output_safety import write_json_atomic
from MetaVirome.scripts.publish_assembly import validate_fasta


class ReleaseCLI(TestCase):
    def setUp(self):
        self.runner = CliRunner()
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(sandbox.name)
        for d in ("reads", "env", "db", "other"):
            Path(d).mkdir()
        for f in ("sample.fa", "reads/a_R1.fastq", "reads/a_R2.fastq"):
            Path(f).write_text("placeholder")
        self.args = ["main-run", "-i", "sample.fa", "-r", "reads", "-o", "out"]
        self.env = {"METAVIROME_CONDA_ENV_DIR": "env", "METAVIROME_DB_DIR": "db"}
        self.plan = Path("out/MetaVirome_plan.json")
        self.record = Path("out/MetaVirome_execution.json")

    def call(self, *options):
        return self.runner.invoke(cli, self.args + list(options), env=self.env)

    def test_five_sample_preview(self):
        examples = Path(__file__).resolve().parents[1] / "examples"
        assembly, reads = examples / "contigs.fasta", examples / "reads"
        self.assertEqual(validate_fasta(assembly), 3)
        result = self.runner.invoke(cli, [
            "main-run", "-i", str(assembly), "-r", str(reads), "-o", "out", "--plan-only",
        ], env=self.env)
        self.assertEqual(result.exit_code, 0, result.output)
        pairs = json.loads(self.plan.read_text(encoding="utf-8"))["metadata"]["input_reads"].split(";")
        self.assertEqual(len(pairs), 5)
        for index, pair in enumerate(pairs, 1):
            sample = f"Demo{index:02d}"
            paths = [reads / f"{sample}_R{mate}.fastq.gz" for mate in (1, 2)]
            self.assertEqual([Path(name) for name in pair.split(",")], paths)
            for mate, path in enumerate(paths, 1):
                with gzip.open(path, "rt", encoding="ascii") as handle:
                    records = list(FastqGeneralIterator(handle))
                self.assertEqual(len(records), 1000)
                for number, (name, sequence, _) in enumerate(records, 1):
                    self.assertEqual(name, f"{sample}_{number:06d}/{mate}")
                    self.assertEqual(len(sequence), 150)
        self.assertFalse(self.record.exists())

    def test_preview_preserves_existing_temporary_file(self):
        self.plan.parent.mkdir()
        other = self.plan.with_suffix(".json.tmp")
        other.write_text("existing")
        result = self.call("--plan-only")
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(other.read_text(), "existing")
        self.assertTrue(self.plan.is_file())

    def test_failed_write_keeps_previous_record_and_removes_temporary_file(self):
        write_json_atomic(self.record, {"status": "previous"})
        with patch.object(Path, "replace", side_effect=OSError("cannot publish")):
            with self.assertRaisesRegex(OSError, "cannot publish"):
                write_json_atomic(self.record, {"status": "next"})
        self.assertEqual(json.loads(self.record.read_text()), {"status": "previous"})
        self.assertEqual(list(self.record.parent.iterdir()), [self.record])

    def test_interrupted_run_records_finished_state(self):
        with patch.object(mainrun, "_preflight_ready_modules"), \
             patch.object(mainrun, "run_ready_main_workflow", side_effect=KeyboardInterrupt):
            result = self.call()
        self.assertNotEqual(result.exit_code, 0)
        state = json.loads(self.record.read_text())
        self.assertEqual(state["status"], "failed")
        self.assertEqual(state["error_type"], "KeyboardInterrupt")
        self.assertTrue(state["finished_at"])
        self.assertEqual(state["pending_modules"], state["enabled_modules"])

    def test_interrupted_step_records_failure_and_propagates_interrupt(self):
        spec = CommandSpec("test", Path("env"), ("dummy",), Path.cwd(), Path("step.log"))
        with patch.object(subprocess, "run", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                CondaExecutor().run(spec)
        state = json.loads(Path("step.log.json").read_text())
        self.assertEqual(state["status"], "failed")
        self.assertEqual(state["error_type"], "KeyboardInterrupt")
        self.assertTrue(state["finished_at"])

    def test_source_launcher_uses_its_own_checkout(self):
        checkout = Path("checkout")
        for package in (Path("MetaVirome"), checkout / "MetaVirome"):
            package.mkdir(parents=True)
            (package / "__init__.py").touch()
        (checkout / "MetaVirome/cli.py").write_text("def main(): print('local CLI')\n")
        script = shutil.copy(Path(__file__).resolve().parents[1] / "run_meta.py", checkout)
        result = subprocess.run([sys.executable, "-E", script, "--version"],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "local CLI")

    def test_preview_rejects_restart_options_before_writing(self):
        for preview in ("--plan-only", "--dry-run"):
            for action in ("--resume", "--force"):
                with self.subTest(preview=preview, action=action):
                    result = self.call(preview, action)
                    self.assertEqual(result.exit_code, 2, result.output)
                    self.assertIn("cannot be combined", result.output)
                    self.assertFalse(self.plan.parent.exists())

    def test_aliases_and_environment_precedence(self):
        for args in (["setup-env"], ["run", "qc-assembly"], ["run", "votus-amg"]):
            r = self.runner.invoke(cli, args + ["--help"])
            self.assertEqual(r.exit_code, 0, r.output)
        r = self.call("--dry-run", "--db-dir", "other")
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertIn("not validated", r.output)
        self.assertEqual(json.loads(self.plan.read_text())["metadata"]["database_root"],
                         str(Path("other").resolve()))
        self.assertFalse(self.record.exists())
        for command in cli.commands["run"].commands.values():
            for option in command.params:
                if option.name in ("db_dir", "conda_env_dir"):
                    self.assertEqual(option.envvar, "METAVIROME_" + option.name.upper())
                    self.assertIn("--" + option.name.replace("_", "-"), option.opts)

    def test_preflight_does_not_create_results_or_prevent_retry(self):
        with patch.object(mainrun, "_preflight_ready_modules",
                          side_effect=[FileNotFoundError("missing resource"), None, None]), \
             patch.object(mainrun, "run_ready_main_workflow", return_value=[]) as run:
            self.assertEqual(self.call().exit_code, 1)
            self.assertFalse(Path("out").exists())
            self.assertEqual(self.call("--check-only").exit_code, 0)
            self.assertFalse(Path("out").exists())
            run.assert_not_called()
            self.assertEqual(self.call().exit_code, 0)
            run.assert_called_once()
            self.assertEqual(len(json.loads(self.record.read_text())["enabled_modules"]), 10)

    def test_disabled_host_and_existing_record_preservation(self):
        with patch.object(mainrun, "_preflight_ready_modules"), \
             patch.object(mainrun, "run_ready_main_workflow", side_effect=RuntimeError("stop")):
            self.assertEqual(self.call("--no-host-predictions").exit_code, 1)
        before = (self.plan.read_bytes(), self.record.read_bytes())
        state = json.loads(before[1])
        self.assertIn("without-host", state["scope"])
        self.assertEqual(len(state["enabled_modules"]), 9)
        self.assertNotIn("votus-host-prediction", state["enabled_modules"])
        self.assertEqual(state["pending_modules"], state["enabled_modules"])
        self.assertEqual(self.call().exit_code, 2)
        self.assertEqual(self.call("--check-only", "--force").exit_code, 2)
        self.assertEqual(self.call("--force").exit_code, 1)
        self.assertEqual(before, (self.plan.read_bytes(), self.record.read_bytes()))
