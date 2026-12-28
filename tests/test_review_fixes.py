"""Offline regressions for deployment, legacy interpreters and workflow boundaries."""

from argparse import Namespace
import ast
import builtins
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
import importlib.util
import io
import json
from pathlib import Path
import runpy
import shlex
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from click.testing import CliRunner
from MetaVirome.cli import cli
from MetaVirome.host_prediction.iphop import IphopHostPredictionConfig, preflight_iphop_runtime
from MetaVirome.scripts import (
    build_viral_genome_catalog, curate_checkv_regions, finalize_vrhyme_outputs,
    normalize_lifestyle_predictions, run_gtdbtk_denovo, run_iphop, run_vibrant, run_vrhyme,
)
from MetaVirome.virus_binning.workflow import VirusBinningConfig, _validate_config
from MetaVirome.votus_cluster.workflow import VOTUClusterConfig, build_votus_cluster_commands
from MetaVirome.workflows.main_run import build_main_run_plan


ROOT = Path(__file__).resolve().parents[1]


def load_file(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


verifier = load_file("review_database_verifier", "databases/verify_databases.py")
environment_checker = load_file("review_environment_checker", "environments/check_environment.py")


class ReviewFixTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="metavirome_review_")
        self.root = Path(self.temp.name)
        self.stdout = redirect_stdout(io.StringIO())
        self.stderr = redirect_stderr(io.StringIO())
        self.stdout.__enter__()
        self.stderr.__enter__()

    def tearDown(self):
        self.stderr.__exit__(None, None, None)
        self.stdout.__exit__(None, None, None)
        self.temp.cleanup()

    def write(self, relative, content="payload\n"):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def iphop_payload(self):
        for name in (
            "db/rafah_data/model", "db/rewish_models/model", "db_infos/Host_Genomes.tsv",
            "db_infos/Translate_genus_to_full_taxo.tsv", "db_infos/gtdbtk.bac120.decorated.tree",
            "db_infos/gtdbtk.ar122.decorated.tree",
        ):
            self.write("db/iPHoP_db/" + name)
        return self.root / "db"

    def test_iphop_official_nested_layout_passes(self):
        self.assertEqual(verifier.validate_database(self.iphop_payload(), "iphop"), [])

    def test_iphop_root_level_models_do_not_hide_missing_nested_models(self):
        root = self.iphop_payload()
        for name in ("rafah_data", "rewish_models"):
            (root / "iPHoP_db/db" / name).rename(root / "iPHoP_db" / name)
        self.assertTrue(verifier.validate_database(root, "iphop"))

    def test_iphop_missing_reference_tree_fails(self):
        root = self.iphop_payload()
        (root / "iPHoP_db/db_infos/gtdbtk.bac120.decorated.tree").unlink()
        self.assertTrue(any("reference tree" in x for x in verifier.validate_database(root, "iphop")))

    def test_vibrant_logging_does_not_need_python38_shlex_join(self):
        fasta = self.write("v.fasta", ">v1\n" + "A" * 1000 + "\n")
        (self.root / "db/databases").mkdir(parents=True)
        (self.root / "db/files").mkdir()
        args = Namespace(input=fasta, out_dir=self.root / "out", db_dir=self.root / "db",
                         threads=1, min_length=1000, min_orfs=None, virome=False, no_plot=True)
        old_shlex = types.SimpleNamespace(quote=shlex.quote)
        with patch.object(run_vibrant, "parse_arguments", return_value=args), \
             patch.object(run_vibrant, "shlex", old_shlex), \
             patch.object(run_vibrant.subprocess, "run", return_value=types.SimpleNamespace(returncode=0)), \
             patch.object(run_vibrant, "ensure_expected_output", return_value=fasta):
            self.assertEqual(run_vibrant.main(), 0)

    def test_metapop_imports_without_python38_metadata_or_a_backport(self):
        original_import = builtins.__import__
        def legacy_import(name, globals=None, locals=None, fromlist=(), level=0):
            if name == "importlib_metadata" or (name == "importlib" and "metadata" in (fromlist or ())):
                raise ImportError("Simulated legacy interpreter")
            return original_import(name, globals, locals, fromlist, level)
        with patch("builtins.__import__", side_effect=legacy_import):
            namespace = runpy.run_path(str(ROOT / "MetaVirome/scripts/run_metapop.py"))
        self.assertIsNone(namespace["package_metadata"])
        ast.parse((ROOT / "MetaVirome/scripts/run_metapop.py").read_text(), feature_version=(3, 7))

    def test_lifestyle_summary_does_not_need_str_removeprefix(self):
        fasta = self.write("v.fasta", ">v1\nAAAA\n")
        raw = self.write("raw.csv", "Header,lifestyle_score,possible_lifestyle\nv1,0.8,virulent\n")
        normalizer = normalize_lifestyle_predictions
        class LegacyLabel(str):
            def removeprefix(self, prefix):
                raise AssertionError("Python 3.6 has no str.removeprefix")
        from collections import Counter
        class LegacyCounter(Counter):
            def items(self):
                return ((LegacyLabel(name), value) for name, value in super().items())
        with patch.object(normalizer, "Counter", LegacyCounter):
            normalizer.normalize_predictions(fasta, raw, self.root / "out.tsv", self.root / "summary.tsv", "deephage")
        self.assertIn("status\tpredicted\t1", (self.root / "summary.tsv").read_text())
        ast.parse((ROOT / "MetaVirome/scripts/normalize_lifestyle_predictions.py").read_text(), feature_version=(3, 6))

    def gtdb_args(self):
        self.write("mags/MAG_A.fasta", ">a\nAAAA\n")
        self.write("mags/MAG_B.fasta", ">b\nCCCC\n")
        (self.root / "gtdb_db").mkdir()
        return Namespace(genome_dir=self.root / "mags", out_dir=self.root / "gtdb_out",
                         db_dir=self.root / "gtdb_db", cpus=1, bacteria_outgroup="b", archaea_outgroup="a")

    def run_gtdb(self, args, domains, code=0, publish=True):
        def copy_link(path, target, *unused, **kwargs):
            path.write_bytes(Path(target).read_bytes())
        with patch.object(run_gtdbtk_denovo, "parse_arguments", return_value=args), \
             patch.object(run_gtdbtk_denovo.subprocess, "run", return_value=types.SimpleNamespace(returncode=0)), \
             patch.object(run_gtdbtk_denovo, "classify_domains", return_value=domains), \
             patch.object(run_gtdbtk_denovo, "run_domain", return_value={"return_code": code, "command": ["fake"]}) as run, \
             patch.object(run_gtdbtk_denovo, "publish_domain", side_effect=lambda out, target, domain, ids: ids if publish else set()), \
             patch.object(Path, "symlink_to", copy_link), patch.dict("os.environ"):
            result = run_gtdbtk_denovo.main()
            return result, run.call_count

    def test_gtdb_real_domain_failure_never_becomes_completed(self):
        args = self.gtdb_args()
        with self.assertRaisesRegex(RuntimeError, "137"):
            self.run_gtdb(args, {"bacteria": {"MAG_A"}, "archaea": {"MAG_B"}}, code=137)
        record = json.loads((args.out_dir / "metavirome_gtdbtk_denovo.json").read_text())
        self.assertEqual(record["status"], "failed")

    def test_gtdb_absent_domain_is_skipped_and_mags_are_audited(self):
        args = self.gtdb_args()
        result, calls = self.run_gtdb(args, {"bacteria": {"MAG_A"}, "archaea": set()})
        self.assertEqual((result, calls), (0, 1))
        record = json.loads((args.out_dir / "metavirome_gtdbtk_denovo.json").read_text())
        self.assertEqual(record["domains"]["archaea"]["status"], "skipped")
        self.assertEqual(record["mag_inclusion"]["MAG_A"]["status"], "included")
        self.assertEqual(record["mag_inclusion"]["MAG_B"]["status"], "excluded")

    def test_gtdb_all_mags_without_markers_fail(self):
        args = self.gtdb_args()
        with self.assertRaisesRegex(RuntimeError, "No MAG"):
            self.run_gtdb(args, {"bacteria": set(), "archaea": set()})

    def test_gtdb_domain_preflight_uses_installed_marker_counts(self):
        class BacterialReader:
            genomes = {"A": 20, "B": 10, "C": 0}
            def __init__(self, *args):
                pass
            def read(self):
                pass
            def get_single_copy_hits(self, identifier):
                return range(self.genomes[identifier])
        class ArchaealReader(BacterialReader):
            genomes = {"A": 0, "B": 20, "C": 0}
        copies = types.ModuleType("gtdbtk.files.marker.copy_number")
        copies.CopyNumberFileBAC120 = BacterialReader
        copies.CopyNumberFileAR53 = ArchaealReader
        common = types.ModuleType("gtdbtk.config.common")
        common.CONFIG = types.SimpleNamespace(BAC_MARKER_COUNT=120, AR_MARKER_COUNT=53)
        with patch.dict(sys.modules, {"gtdbtk.config.common": common,
                                      "gtdbtk.files.marker.copy_number": copies}):
            result = run_gtdbtk_denovo.classify_domains(self.root)
        self.assertEqual(result, {"bacteria": {"A"}, "archaea": {"B"}})

    def test_gtdb_requires_paired_tree_taxonomy_and_an_input_mag(self):
        tree = self.write("domain/infer/gtdbtk.bac120.decorated.tree", "(MAG_A,ref);\n")
        target = self.root / "published"
        target.mkdir()
        with self.assertRaisesRegex(RuntimeError, "taxonomy"):
            run_gtdbtk_denovo.publish_domain(tree.parent.parent, target, "bacteria", {"MAG_A"})
        self.write("domain/infer/gtdbtk.bac120.decorated.tree-taxonomy", "MAG_A\td__Bacteria\n")
        included = run_gtdbtk_denovo.publish_domain(tree.parent.parent, target, "bacteria", {"MAG_A"})
        self.assertEqual(included, {"MAG_A"})
        self.assertTrue((target / "infer/gtdbtk.bac120.decorated.tree-taxonomy").is_file())

    def test_iphop_141_rejects_new_wish_option_before_tools(self):
        fasta = self.write("v.fasta", ">v\nAAAA\n")
        self.write("envs/Virome-host_prediction/conda-meta/iphop-1.4.1.json", '{"name":"iphop","version":"1.4.1"}')
        (self.root / "db/iPHoP_db").mkdir(parents=True)
        config = IphopHostPredictionConfig(fasta, self.root / "out", self.root / "db", self.root / "envs", max_thread_wish=2)
        with self.assertRaisesRegex(ValueError, "1.4.2"):
            preflight_iphop_runtime(config)

    def test_iphop_runtime_rejects_unsupported_wish_flag_before_predict(self):
        fasta = self.write("v.fasta", ">v\nAAAA\n")
        (self.root / "db").mkdir()
        args = Namespace(input=fasta, db_dir=self.root / "db", out_dir=self.root / "out",
                         threads=1, min_score=90, max_thread_wish=2, single_thread_wish=False)
        with patch.object(run_iphop.subprocess, "run", return_value=types.SimpleNamespace(returncode=0, stdout="old help")) as run:
            with self.assertRaisesRegex(ValueError, "1.4.2"):
                run_iphop.run_predict(args)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args.args[0], ["iphop", "predict", "--help"])
        self.assertFalse(args.out_dir.exists())

    def test_iphop_142_accepts_new_wish_option_during_preflight(self):
        fasta = self.write("v.fasta", ">v\nAAAA\n")
        self.write("envs/Virome-host_prediction/conda-meta/iphop-1.4.2.json", '{"name":"iphop","version":"1.4.2"}')
        (self.root / "db/iPHoP_db").mkdir(parents=True)
        config = IphopHostPredictionConfig(fasta, self.root / "out", self.root / "db", self.root / "envs", max_thread_wish=2)
        preflight_iphop_runtime(config)

    def test_custom_iphop_database_must_really_include_supplied_mags(self):
        self.write("mags/MAG_A.fasta", ">a\nAAAA\n")
        (self.root / "db").mkdir()
        (self.root / "trees").mkdir()
        args = Namespace(fna_dir=self.root / "mags", gtdb_dir=self.root / "trees",
                         db_dir=self.root / "db", out_dir=self.root / "custom", threads=1)
        def fake_add(command):
            self.write("custom/db_infos/Host_Genomes.tsv", "Genome\tSource\nreference\tGTDB\n")
        with patch.object(run_iphop, "run_command", side_effect=fake_add):
            with self.assertRaisesRegex(RuntimeError, "any supplied MAG"):
                run_iphop.run_add_to_db(args)
        self.assertFalse((args.out_dir / "metavirome_iphop_add_to_db.json").exists())

    def test_short_viral_sequences_bypass_vrhyme_and_reach_unbinned_catalog(self):
        fasta = self.write("short.fasta", ">v1\n" + "A" * 1500 + "\n")
        bam = self.write("s.bam")
        config = VirusBinningConfig(fasta, self.root / "out", self.root / "envs", bam_files=(bam,))
        _validate_config(config)
        args = Namespace(input_votus=fasta, output_dir=self.root / "raw", min_scaffold_length=2000)
        with patch.object(run_vrhyme, "parse_arguments", return_value=args), \
             patch.object(run_vrhyme.subprocess, "run") as run:
            self.assertEqual(run_vrhyme.main(), 0)
            run.assert_not_called()
        marker = json.loads((args.output_dir / "MetaVirome_vRhyme.completed.json").read_text())
        self.assertEqual(marker["skip_reason"], "no_eligible_scaffolds")
        catalog_args = Namespace(
            input_fasta=fasta, bins_dir=args.output_dir / "vRhyme_best_bins_fasta",
            prefix_template="vRhyme_#__", linker_length=10, checkv_linker_length=1500,
            output_fasta=self.root / "catalog.fasta", checkv_output_fasta=self.root / "checkv.fasta",
            output_genomes_dir=self.root / "genomes", output_membership=self.root / "members.tsv",
            summary=self.root / "summary.tsv",
        )
        with patch.object(build_viral_genome_catalog, "parse_arguments", return_value=catalog_args):
            self.assertEqual(build_viral_genome_catalog.main(), 0)
        self.assertIn("A" * 80, catalog_args.output_fasta.read_text())
        self.assertIn("unbinned_single_contig", catalog_args.output_membership.read_text())

    def region_inputs(self):
        sequence = "A" * 10 + "C" * 1000 + "G" * 10 + "T" * 1000
        fasta = self.write("viruses.fasta", ">parent\n" + sequence + "\n>plain\n" + "A" * 1200 + "\n")
        quality = self.write("quality.tsv", "contig_id\tprovirus\nparent\tYes\nplain\tNo\n")
        regions = self.write("contamination.tsv", "contig_id\tregion_types\tregion_coords_bp\nparent\thost,viral,host,viral\t1-10,11-1010,1011-1020,1021-2020\n")
        return fasta, quality, regions

    def test_trim_extracts_viral_regions_with_correct_one_based_coordinates(self):
        count = curate_checkv_regions.curate(*self.region_inputs(), self.root / "out.fa", self.root / "map.tsv", self.root / "sum.tsv", "trim")
        self.assertEqual(count, 3)
        result = (self.root / "out.fa").read_text()
        self.assertIn(">parent__provirus_1\n" + "C" * 1000, result)
        self.assertIn(">parent__provirus_2\n" + "T" * 1000, result)
        self.assertIn("parent__provirus_1\tparent\t11\t1010", (self.root / "map.tsv").read_text())

    def test_exclude_policy_keeps_non_proviruses_and_records_exclusions(self):
        fasta, quality, regions = self.region_inputs()
        count = curate_checkv_regions.curate(fasta, quality, regions, self.root / "out.fa", self.root / "map.tsv", self.root / "sum.tsv", "exclude")
        self.assertEqual(count, 1)
        self.assertNotIn(">parent", (self.root / "out.fa").read_text())
        self.assertIn("excluded_provirus", (self.root / "map.tsv").read_text())

    def test_invalid_region_coordinates_stop_before_publication(self):
        fasta, quality, regions = self.region_inputs()
        regions.write_text("contig_id\tregion_types\tregion_coords_bp\nparent\tviral\t0-99999\n")
        with self.assertRaisesRegex(ValueError, "coordinates"):
            curate_checkv_regions.curate(fasta, quality, regions, self.root / "out.fa", self.root / "map.tsv", self.root / "sum.tsv", "trim")
        self.assertFalse((self.root / "out.fa").exists())

    def test_cluster_default_is_unchanged_and_optional_policy_is_wired(self):
        config = VOTUClusterConfig(self.root / "input.fa", self.root / "out", self.root / "db", self.root / "envs")
        self.assertEqual(len(build_votus_cluster_commands(config)), 5)
        commands = build_votus_cluster_commands(replace(config, checkv_provirus_policy="trim"))
        self.assertEqual(len(commands), 6)
        self.assertIn("contamination.tsv", str(commands[0].expected_outputs))
        self.assertEqual(commands[2].name, "Curate CheckV provirus regions")
        self.assertIn(str(config.curated_fasta), commands[3].argv)

    def test_mainrun_plan_records_the_selected_region_policy(self):
        fasta = self.write("input.fasta", ">v\n" + "A" * 1500 + "\n")
        self.write("reads/S_R1.fastq", "@s\nAAAA\n+\nIIII\n")
        self.write("reads/S_R2.fastq", "@s\nAAAA\n+\nIIII\n")
        (self.root / "db").mkdir()
        (self.root / "envs").mkdir()
        result = CliRunner().invoke(cli, [
            "main-run", "-i", str(fasta), "-r", str(self.root / "reads"),
            "-o", str(self.root / "out"), "-d", str(self.root / "db"),
            "-c", str(self.root / "envs"), "-l", "1000", "--plan-only",
            "--checkv-provirus-policy", "trim",
        ])
        self.assertEqual(result.exit_code, 0, result.output)
        record = json.loads((self.root / "out/MetaVirome_plan.json").read_text())
        self.assertEqual(record["metadata"]["votus_cluster_parameters"]["checkv_provirus_policy"], "trim")
        self.assertEqual(record["metadata"]["votus_cluster_parameters"]["checkv_region_min_length"], 1000)

    def test_all_main_and_module_help_is_english(self):
        paths = [[], ["run"], ["main-run"]] + [["run", name] for name in cli.commands["run"].commands]
        for args in paths:
            for flag in ("--help", "-h"):
                result = CliRunner().invoke(cli, args + [flag])
                self.assertEqual(result.exit_code, 0, result.output)
                self.assertNotRegex(result.output, r"[\u4e00-\u9fff]")

    def test_diversity_plan_uses_the_registered_command_name(self):
        plan = build_main_run_plan(self.root / "out", "all")
        for step in plan.steps:
            self.assertIn(step.module, cli.commands["run"].commands)

    def test_environment_check_reports_wrapper_startup_failure(self):
        prefix = self.root / "env"
        (prefix / "conda-meta").mkdir(parents=True)
        self.write("package/scripts/run_vibrant.py")
        with patch.object(environment_checker.sys, "prefix", str(prefix)), \
             patch.object(environment_checker.shutil, "which", side_effect=lambda name: str(prefix / "bin" / name)), \
             patch.object(environment_checker.importlib, "import_module", return_value=types.SimpleNamespace()), \
             patch.object(environment_checker.subprocess, "run", return_value=types.SimpleNamespace(returncode=1, stdout="ImportError")):
            report = environment_checker.inspect_environment("Virome-VIBRANT", prefix, self.root / "package")
        self.assertEqual(report["status"], "failed")
        self.assertTrue(any("Wrapper startup" in value for value in report["problems"]))


if __name__ == "__main__":
    unittest.main()
