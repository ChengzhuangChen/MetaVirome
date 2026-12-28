"""Keep the anti-defense environment name consistent across deployment layers."""

import importlib.util
from pathlib import Path
import sys
import unittest

from click.testing import CliRunner

from MetaVirome.cli import cli
from MetaVirome.config import DATABASE_SUBDIRECTORIES, MODULE_ENVIRONMENTS
from MetaVirome.votus_anti_defense.workflow import AntiDefenseConfig
from MetaVirome.workflows.main_run import build_main_run_plan


ROOT = Path(__file__).resolve().parents[1]
ENVIRONMENT = "Virome-AntiDefenseFinder"


class AntiDefenseEnvironmentTests(unittest.TestCase):
    def test_runtime_and_main_plan_use_the_canonical_environment(self):
        self.assertEqual(MODULE_ENVIRONMENTS["votus-anti-defense"], (ENVIRONMENT,))
        step = build_main_run_plan(ROOT / "unused", "all").steps[-1]
        self.assertEqual(step.environments, (ENVIRONMENT,))
        config = AntiDefenseConfig(
            input_votus=ROOT / "unused.fasta", output_dir=ROOT / "unused",
            database_root=ROOT / "db", conda_environment_root=ROOT / "envs",
        )
        self.assertEqual(config.environment, ROOT / "envs" / ENVIRONMENT)
        self.assertEqual(DATABASE_SUBDIRECTORIES["votus-anti-defense"], "antidefense-finder_db")

    def test_yaml_is_renamed_without_changing_software_versions(self):
        yaml = ROOT / "environments" / (ENVIRONMENT + ".yml")
        self.assertIn("name: " + ENVIRONMENT, yaml.read_text(encoding="utf-8"))
        self.assertIn("mdmparis-defense-finder==3.0.0", yaml.read_text(encoding="utf-8"))
        self.assertFalse((ROOT / "environments" / "antidefense.yml").exists())

    def test_environment_and_database_installers_agree(self):
        setup = (ROOT / "environments/install_environments.sh").read_text(encoding="utf-8")
        download = (ROOT / "databases/install_databases.sh").read_text(encoding="utf-8")
        self.assertIn("    " + ENVIRONMENT + "\n", setup)
        self.assertIn("require_environment " + ENVIRONMENT, download)
        self.assertIn("run_in_environment " + ENVIRONMENT + " defense-finder", download)
        self.assertNotIn("require_environment antidefense", download)
        self.assertIn('local target="${DB_ROOT}/antidefense-finder_db"', download)
        sys.path.insert(0, str(ROOT / "databases"))
        try:
            spec = importlib.util.spec_from_file_location("antidefense_database_plan", ROOT / "databases/database_plan.py")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            self.assertEqual(module.setup_environment("antidefense"), ENVIRONMENT)
        finally:
            sys.path.pop(0)

    def test_help_uses_the_new_environment_and_unchanged_database(self):
        for flag in ("--help", "-h"):
            result = CliRunner().invoke(cli, ["run", "votus-anti-defense", flag])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertIn("CONDA_ENV_DIR/" + ENVIRONMENT, result.output)
            self.assertIn("DB_DIR/antidefense-finder_db", result.output)


if __name__ == "__main__":
    unittest.main()
