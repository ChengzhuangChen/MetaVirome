import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from click.testing import CliRunner

from MetaVirome.cli import cli
from MetaVirome.qc_assembly.workflow import QCAssemblyConfig, run_qc_assembly
from MetaVirome.votus_mapping.workflow import ReadPair


class MetaQuastTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.envs = self.root / "envs"
        binary = self.envs / "Virome-qc_assembly" / "bin" / "metaquast"
        binary.parent.mkdir(parents=True)
        binary.touch()
        self.out = self.root / "results" / "00_qc_assembly"
        self.inputs = self.out / "assembled_contigs"
        self.inputs.mkdir(parents=True)
        self.first = self.inputs / "A.contigs.fasta"
        self.first.write_text(">a\n" + "A" * 600 + "\n")
        (self.inputs / "B.fna").write_text(">b\n" + "C" * 800 + "\n")

    def invoke(self, *args, output=None):
        return CliRunner().invoke(cli, [
            "run", "qc-assembly", "-c", str(self.envs), "-o", str(output or self.out.parent), *args,
        ])

    def test_existing_assemblies_preview_only(self):
        result = self.invoke("-i", str(self.inputs), "--dry-run", "--metaquast-min-contig", "300")
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("--max-ref-number 0 --min-contig 300", result.output)
        self.assertIn("--labels A,B", result.output)
        self.assertNotIn("fastp", result.output)
        self.assertFalse((self.out / "logs").exists())

    def test_reads_assess_by_default_and_allow_opt_out(self):
        reads = Path(__file__).resolve().parents[1] / "examples" / "reads"

        def preview(*options):
            return self.invoke("-r", str(reads), "--dry-run", *options, output=self.root / "preview")

        default = preview()
        self.assertEqual(default.exit_code, 0, default.output)
        self.assertEqual(default.output.count(" metaquast "), 1)
        self.assertIn("--labels Demo01,Demo02,Demo03,Demo04,Demo05", default.output.splitlines()[-1])
        self.assertEqual(preview("--metaquast").output, default.output)
        custom = preview("--metaquast-min-contig", "300")
        self.assertEqual(custom.exit_code, 0, custom.output)
        self.assertIn("--min-contig 300", custom.output.splitlines()[-1])
        skipped = preview("--no-metaquast")
        self.assertEqual(skipped.exit_code, 0, skipped.output)
        self.assertEqual(skipped.output.splitlines(), default.output.splitlines()[:-1])

    def test_invalid_inputs(self):
        for args in ([], ["-r", "reads", "-i", str(self.first)],
                     ["-i", str(self.first), "--metaquast-min-contig", "0"],
                     ["-i", str(self.first), "--no-metaquast"],
                     ["-r", "reads", "--no-metaquast", "--metaquast-min-contig", "500"]):
            self.assertEqual(self.invoke(*args, "--dry-run").exit_code, 2)
        (self.inputs / "A.fa").write_text(">a\nAAA\n")
        self.assertIn("Duplicate assembly labels", self.invoke("-i", str(self.inputs), "--dry-run").output)
        self.first.write_text(">empty\n")
        self.assertIn("FASTA", self.invoke("-i", str(self.first), "--dry-run").output)

    @staticmethod
    def report(argv, **kwargs):
        directory = Path(argv[argv.index("--output-dir") + 1])
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "report.tsv").write_text("Assembly\tA\tB\nN50\t600\t800\n")
        (directory / "report.html").write_text("<html>report</html>")
        return subprocess.CompletedProcess(argv, 0)

    def test_assessment_resume_and_force_preserve_assembly(self):
        manifest = self.out / "qc_assembly_run.json"
        manifest.write_text("{}")
        args = ["-i", str(self.inputs)]
        with patch("MetaVirome.core.executor.subprocess.run", side_effect=self.report) as run:
            for options, count in [([], 1), (["--resume"], 1), (["--force"], 2)]:
                result = self.invoke(*args, *options)
                self.assertEqual(result.exit_code, 0, result.output)
                self.assertEqual(run.call_count, count)
            (self.out / "metaquast" / "report.html").unlink()
            result = self.invoke(*args, "--resume")
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertEqual(run.call_count, 3)
            self.assertEqual(manifest.read_text(), "{}")
            self.assertTrue(self.first.is_file())
            self.first.write_text(">a\nAAA\n")
            self.assertIn("Cannot resume", self.invoke(*args, "--resume").output)
            self.assertEqual(run.call_count, 3)

    def test_incomplete_table_fails_even_with_zero_exit_code(self):
        with patch("MetaVirome.core.executor.subprocess.run", side_effect=self.report):
            result = self.invoke("-i", str(self.first))
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("did not report all assemblies", result.output)
        self.assertEqual(json.loads((self.out / "metaquast_run.json").read_text())["status"], "failed")

    def test_one_assessment_after_all_samples(self):
        pairs = []
        for sample in ("A", "B"):
            mates = [self.root / f"{sample}_R{i}.fastq" for i in (1, 2)]
            for path in mates:
                path.write_text("placeholder")
            pairs.append(ReadPair(sample, *mates))
        config = QCAssemblyConfig(tuple(pairs), self.root / "joint", self.envs,
                                  threads=8, sample_jobs=2)
        calls = []

        def simulate(command):
            if command.argv[0] == "metaquast":
                self.assertTrue(all(path.is_file() for path in config.assemblies))
                self.assertEqual(command.argv[-2:], tuple(map(str, config.assemblies)))
                self.assertEqual(command.argv[command.argv.index("--threads") + 1], "8")
                self.report(command.argv)
            else:
                for path in command.expected_outputs:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("placeholder")
            calls.append(command.argv[0])

        with patch("MetaVirome.qc_assembly.workflow.CondaExecutor.run", side_effect=simulate):
            run_qc_assembly(config)
        self.assertEqual(len(calls), 7)
        self.assertEqual(calls[-1], "metaquast")
        self.assertEqual(calls.count("metaquast"), 1)
