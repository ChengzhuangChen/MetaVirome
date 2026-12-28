"""Offline regressions for zero-hit outcomes and standalone output roots."""

import importlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from click.testing import CliRunner

from MetaVirome.cli import cli
from MetaVirome.commands.module_command import module_output_path
from MetaVirome.config import MODULE_OUTPUT_DIRECTORIES, MODULE_RUN_MANIFESTS
from MetaVirome.core.empty_results import archive_managed_outputs
from MetaVirome.core.executor import CondaExecutor
from MetaVirome.scripts import curate_checkv_regions, filter_checkv_sequences
from MetaVirome.votus_cluster.workflow import VOTUClusterConfig, run_votus_cluster


mainrun = importlib.import_module("MetaVirome.commands.mainrun")


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="metavirome-boundary-tests-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def write(self, relative, content):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def main_args(self, *extra):
        contigs = self.write("input/contigs.fasta", ">v1\n" + "A" * 5000 + "\n")
        self.write("reads/S_R1.fastq", "@s\nAAAA\n+\nIIII\n")
        self.write("reads/S_R2.fastq", "@s\nAAAA\n+\nIIII\n")
        for name in ("db", "env"):
            (self.root / name).mkdir(exist_ok=True)
        return ["main-run", "-i", str(contigs), "-r", str(self.root / "reads"),
                "-o", str(self.root / "out"), "-d", str(self.root / "db"),
                "-c", str(self.root / "env"), *extra]

    @staticmethod
    def identify(config, **kwargs):
        config.final_fasta.parent.mkdir(parents=True, exist_ok=True)
        config.final_fasta.write_text("", encoding="utf-8")

    def test_all_registered_modules_resolve_numbered_roots_without_writes(self):
        for name, command in cli.commands["run"].commands.items():
            with self.subTest(module=name):
                with command.make_context(name, ["-o", str(self.root / "new")], resilient_parsing=True) as ctx:
                    self.assertEqual(ctx.params["output_dir"], self.root / "new" / MODULE_OUTPUT_DIRECTORIES[name])
                self.assertIn(MODULE_OUTPUT_DIRECTORIES[name], command.get_help(command.make_context(name, [], resilient_parsing=True)))
        self.assertFalse((self.root / "new").exists())

    def test_canonical_names_are_idempotent_for_every_module(self):
        for module, name in MODULE_OUTPUT_DIRECTORIES.items():
            directory = self.root / name
            self.assertEqual(module_output_path(directory, module), directory)

    def test_recorded_legacy_directories_are_kept(self):
        for module, manifests in MODULE_RUN_MANIFESTS.items():
            directory = self.root / module
            self.write(f"{module}/{manifests[0]}", "{}")
            self.assertEqual(module_output_path(directory, module), directory)

    def test_ambiguous_legacy_and_numbered_layout_is_rejected(self):
        self.write("legacy/virus_identification_run.json", "{}")
        (self.root / "legacy/01_virus_identification").mkdir()
        with self.assertRaisesRegex(ValueError, "Both legacy"):
            module_output_path(self.root / "legacy", "virus-identification")

    def test_legacy_binning_with_only_mapping_records_is_kept(self):
        self.write("legacy_bin/viral_contig_mapping/votus_mapping_run.json", "{}")
        directory = self.root / "legacy_bin"
        self.assertEqual(module_output_path(directory, "virus-binning"), directory)

    def test_archive_keeps_unmanaged_files_and_has_recovery_records(self):
        old = self.write("out/05_votu_mapping/bam/S.bam", "old")
        notes = self.write("out/05_votu_mapping/user_notes.txt", "keep")
        report = archive_managed_outputs(self.root / "out", [old.parent, old])
        self.assertFalse(old.exists())
        self.assertTrue(notes.exists())
        self.assertEqual(len(report["paths"]), 1)
        archived = Path(report["paths"][0]["archived"])
        self.assertEqual((archived / "S.bam").read_text(), "old")
        self.assertTrue((Path(report["archive_dir"]) / "archive_manifest.json").is_file())

    def test_outside_archive_targets_are_rejected_before_any_move(self):
        first = self.write("out/managed/a.txt", "keep")
        outside = self.write("outside.txt", "do not move")
        with self.assertRaisesRegex(ValueError, "outside"):
            archive_managed_outputs(self.root / "out", [first.parent, outside])
        self.assertTrue(first.is_file())
        self.assertFalse((self.root / "out/previous_results").exists())

    def test_protected_inputs_prevent_archiving(self):
        source = self.write("out/managed/source.fasta", ">v\nAAAA\n")
        with self.assertRaisesRegex(ValueError, "protected"):
            archive_managed_outputs(self.root / "out", [source.parent], protected=[source])
        self.assertTrue(source.exists())

    def test_resource_subdirectories_are_protected(self):
        resource = self.write("out/db/checkv_db/model", "reference")
        with self.assertRaisesRegex(ValueError, "protected"):
            archive_managed_outputs(self.root / "out", [resource.parent], protected=[self.root / "out/db"])
        self.assertTrue(resource.exists())

    def test_recovery_archives_cannot_be_archived_into_themselves(self):
        old = self.write("out/previous_results/old/a.txt", "keep")
        with self.assertRaisesRegex(ValueError, "re-archive"):
            archive_managed_outputs(self.root / "out", [old.parent])
        self.assertTrue(old.exists())

    def test_empty_identification_stops_main_and_archives_only_managed_results(self):
        args = self.main_args("--no-host-predictions")
        old = self.write("out/02_votus_cluster/vOTUs.fasta", ">old\nAAAA\n")
        notes = self.write("out/02_votus_cluster/user_notes.txt", "keep")
        host = self.write("out/09_votus_host_prediction/host_prediction.tsv", "unselected backend")
        with patch.object(mainrun, "_preflight_ready_modules"), patch.object(mainrun, "run_virus_identification", side_effect=self.identify), patch.object(mainrun, "run_votus_cluster") as cluster:
            result = CliRunner().invoke(cli, args)
        self.assertEqual(result.exit_code, 0, result.output)
        cluster.assert_not_called()
        record = json.loads((self.root / "out/MetaVirome_execution.json").read_text())
        self.assertEqual(record["status"], "completed-no-viruses")
        self.assertEqual(record["completed_modules"], ["virus-identification"])
        self.assertIn("votus-cluster", record["skipped_modules"])
        self.assertFalse(old.exists())
        self.assertTrue(notes.exists())
        self.assertTrue(host.exists())
        self.assertTrue(record["archived_outputs"]["archive_dir"])

    def test_missing_output_is_a_failure_not_a_zero_hit(self):
        args = self.main_args()
        with patch.object(mainrun, "_preflight_ready_modules"), patch.object(mainrun, "run_virus_identification"):
            result = CliRunner().invoke(cli, args)
        self.assertNotEqual(result.exit_code, 0)
        record = json.loads((self.root / "out/MetaVirome_execution.json").read_text())
        self.assertEqual(record["status"], "failed")
        self.assertEqual(record["error_type"], "FileNotFoundError")

    def test_tool_failure_is_never_masked_by_an_empty_output(self):
        args = self.main_args()

        def failed(config, **kwargs):
            self.identify(config)
            raise RuntimeError("simulated tool failure")

        with patch.object(mainrun, "_preflight_ready_modules"), patch.object(mainrun, "run_virus_identification", side_effect=failed):
            result = CliRunner().invoke(cli, args)
        self.assertNotEqual(result.exit_code, 0)
        record = json.loads((self.root / "out/MetaVirome_execution.json").read_text())
        self.assertEqual(record["status"], "failed")
        self.assertIn("simulated tool failure", record["error"])

    def test_empty_curation_stops_before_mapping(self):
        args = self.main_args("--no-host-predictions")

        def identify(config, **kwargs):
            self.identify(config)
            config.final_fasta.write_text(">v1\n" + "A" * 5000 + "\n")

        def curate(config, **kwargs):
            config.curated_fasta.parent.mkdir(parents=True, exist_ok=True)
            config.curated_fasta.write_text("")

        with patch.object(mainrun, "_preflight_ready_modules"), patch.object(mainrun, "run_virus_identification", side_effect=identify), patch.object(mainrun, "run_votus_cluster", side_effect=curate), patch.object(mainrun, "run_votus_mapping") as mapping:
            result = CliRunner().invoke(cli, args)
        self.assertEqual(result.exit_code, 0, result.output)
        mapping.assert_not_called()
        record = json.loads((self.root / "out/MetaVirome_execution.json").read_text())
        self.assertEqual(record["stop_stage"], "CheckV curation")
        self.assertTrue((self.root / "out/02_votus_cluster/checkv_filter/filtered_viruses.fasta").exists())

    def test_failed_archiving_is_not_reported_as_success(self):
        args = self.main_args()
        with patch.object(mainrun, "_preflight_ready_modules"), patch.object(mainrun, "run_virus_identification", side_effect=self.identify), patch.object(mainrun, "_archive_empty_downstream", side_effect=OSError("archive unavailable")):
            result = CliRunner().invoke(cli, args)
        self.assertNotEqual(result.exit_code, 0)
        record = json.loads((self.root / "out/MetaVirome_execution.json").read_text())
        self.assertEqual(record["status"], "failed")
        self.assertIn("archive unavailable", record["error"])

    def cluster_config(self, policy="retain"):
        source = self.write("viruses.fasta", ">v1\n" + "A" * 5000 + "\n")
        for directory in ("env/Virome-CheckV", "env/Virome-MMseqs2", "db/checkv_db"):
            (self.root / directory).mkdir(parents=True, exist_ok=True)
        return VOTUClusterConfig(source, self.root / "cluster", self.root / "db", self.root / "env", checkv_provirus_policy=policy)

    class EmptyFilterExecutor:
        def __init__(self, mismatch=False):
            self.steps = []
            self.mismatch = mismatch

        def validate(self, command):
            pass

        def run(self, command, **kwargs):
            self.steps.append(command.name)
            if command.name == "Initial CheckV quality assessment":
                for output in command.expected_outputs:
                    output.parent.mkdir(parents=True, exist_ok=True)
                    if output.name == "quality_summary.tsv":
                        identifier = "wrong_id" if self.mismatch else "v1"
                        output.write_text("contig_id\tcontig_length\tprovirus\tviral_genes\thost_genes\tcheckv_quality\tcompleteness\tcontamination\n" + identifier + "\t5000\tNo\t0\t1\tNot-determined\tNA\t0\n")
                    else:
                        output.write_text("contig_id\tregion_types\tregion_coords_bp\n")
            elif command.name == "Filter viruses using CheckV evidence":
                with patch.object(sys, "argv", list(command.argv[1:])):
                    filter_checkv_sequences.main()
            elif command.name == "Curate CheckV provirus regions":
                with patch.object(sys, "argv", list(command.argv[1:])):
                    curate_checkv_regions.main()
            else:
                raise AssertionError("A downstream tool was unexpectedly executed: " + command.name)
            manifest = command.log_file.with_suffix(command.log_file.suffix + ".json")
            manifest.parent.mkdir(parents=True, exist_ok=True)
            manifest.write_text(json.dumps({
                "status": "completed", "expected_outputs": [str(p) for p in command.expected_outputs],
                "output_validation": CondaExecutor._output_details(command.expected_outputs),
            }))

    def test_full_cluster_empty_filter_publishes_explicit_zero_result(self):
        config = self.cluster_config()
        executor = self.EmptyFilterExecutor()
        run_votus_cluster(config, executor=executor)
        self.assertEqual(len(executor.steps), 2)
        self.assertEqual(config.final_fasta.stat().st_size, 0)
        record = json.loads((config.output_dir / "votus_cluster_run.json").read_text())
        self.assertEqual(record["status"], "completed-no-viruses")
        self.assertEqual(record["sequence_count"], 0)
        self.assertIn("MMseqs2 nucleotide vOTU clustering", record["not_run_steps"])
        self.assertEqual(len(config.final_quality_summary.read_text().splitlines()), 1)

    def test_trim_policy_also_handles_zero_filtered_sequences(self):
        config = self.cluster_config("trim")
        executor = self.EmptyFilterExecutor()
        run_votus_cluster(config, executor=executor)
        self.assertEqual(len(executor.steps), 3)
        self.assertEqual(config.final_fasta.stat().st_size, 0)
        self.assertTrue((config.output_dir / "checkv_filter/sequence_regions.tsv").is_file())

    def test_empty_cluster_outcome_can_resume_without_rerunning_tools(self):
        config = self.cluster_config()
        run_votus_cluster(config, executor=self.EmptyFilterExecutor())
        resumed = self.EmptyFilterExecutor()
        run_votus_cluster(config, executor=resumed, resume=True)
        self.assertEqual(resumed.steps, [])
        record = json.loads((config.output_dir / "votus_cluster_run.json").read_text())
        self.assertEqual(record["status"], "completed-no-viruses")
        self.assertEqual(config.final_fasta.stat().st_size, 0)

    def test_mismatched_checkv_ids_still_fail(self):
        config = self.cluster_config()
        with self.assertRaisesRegex(RuntimeError, "identifiers do not match"):
            run_votus_cluster(config, executor=self.EmptyFilterExecutor(mismatch=True))
        record = json.loads((config.output_dir / "votus_cluster_run.json").read_text())
        self.assertEqual(record["status"], "failed")
        self.assertFalse((config.output_dir / "no_viruses.json").exists())


if __name__ == "__main__":
    unittest.main()
