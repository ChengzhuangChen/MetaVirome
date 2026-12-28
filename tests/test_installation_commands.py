"""Offline checks for the public one-command deployment interfaces."""

from importlib import import_module, metadata
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from click.testing import CliRunner

from MetaVirome.cli import cli


download = import_module("MetaVirome.commands.download")
setup = import_module("MetaVirome.commands.set_up_env")


class InstallationCommandTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.environments = self.root / "envs"
        self.environments.mkdir()
        self.database = self.root / "db"
        self.args = ["--db_dir", str(self.database), "--conda_env_dir", str(self.environments)]

    def tearDown(self):
        self.temporary.cleanup()

    @unittest.skipUnless(sys.platform.startswith("linux"), "Bash installer requires Linux")
    def test_real_database_previews_match_profile_docs_without_writes(self):
        envs = self.root / "new-envs"
        db = self.root / "new-db"
        for options, count in (([], 9), (["--with-mags"], 10), (["--profile", "all"], 12)):
            with self.subTest(options=options):
                result = subprocess.run(
                    [sys.executable, "-m", "MetaVirome.cli", "download", "--plan",
                     "-c", str(envs), "-d", str(db), *options],
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.count("  Setup environment:"), count)
                self.assertIn("[vcontact3]", result.stdout)
                self.assertEqual("[gtdb]" in result.stdout, count >= 10)
                self.assertEqual("[phabox2]" in result.stdout, count == 12)
                self.assertFalse(envs.exists())
                self.assertFalse(db.exists())

    def test_help_exposes_both_installation_commands(self):
        for command in ([], ["download"], ["set_up_env"]):
            for flag in ("--help", "-h"):
                result = CliRunner().invoke(cli, command + [flag])
                self.assertEqual(result.exit_code, 0, result.output)
                self.assertNotRegex(result.output, r"[\u4e00-\u9fff]")
        result = CliRunner().invoke(cli, ["--help"])
        self.assertIn("download", result.output)
        self.assertIn("set_up_env", result.output)

    def invoke_download(self, extra=(), failure=None):
        with patch.object(sys, "platform", "linux"), patch.object(download.shutil, "which", return_value="/bin/bash"), patch.object(download.subprocess, "run", side_effect=failure) as process:
            result = CliRunner().invoke(cli, ["download"] + self.args + list(extra))
        return result, process

    def test_download_defaults_to_main_run_and_reuses_existing(self):
        result, process = self.invoke_download()
        self.assertEqual(result.exit_code, 0, result.output)
        command = process.call_args.args[0]
        self.assertIn("--skip-existing", command)
        self.assertIn("--main-run", command)
        self.assertEqual(process.call_args.kwargs["env"]["THREADS"], "8")
        self.assertEqual(process.call_args.kwargs["env"]["METAVIROME_PYTHON"], sys.executable)
        self.assertFalse(self.database.exists())

    def test_full_scope_remains_available(self):
        result, process = self.invoke_download(["--profile", "all"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertNotIn("--main-run", process.call_args.args[0])

    def test_download_forwards_main_run_mags_and_threads(self):
        result, process = self.invoke_download(["--profile", "main-run", "--with-mags", "-t", "16"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("--main-run", process.call_args.args[0])
        self.assertIn("--with-mags", process.call_args.args[0])
        self.assertEqual(process.call_args.kwargs["env"]["THREADS"], "16")

    def test_custom_roots_are_independent_and_preserve_spaces(self):
        self.environments = self.root / "software disk/custom env parent"
        self.environments.mkdir(parents=True)
        self.database = self.root / "data disk/custom database root"
        self.args = ["--db_dir", str(self.database), "--conda_env_dir", str(self.environments)]
        result, process = self.invoke_download()
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(process.call_args.args[0][2:4], [str(self.database.resolve()), str(self.environments.resolve())])
        self.assertFalse(self.database.exists())

    def test_preview_does_not_require_environment_directory(self):
        self.environments.rmdir()
        result, process = self.invoke_download(["--plan"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("--plan", process.call_args.args[0])
        self.assertFalse(self.environments.exists())
        self.assertFalse(self.database.exists())

    def test_check_only_is_forwarded_without_creating_directories(self):
        self.environments.rmdir()
        result, process = self.invoke_download(["--check-only"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("--check-only", process.call_args.args[0])
        self.assertFalse(self.database.exists())

    def test_conflicting_modes_and_invalid_threads_do_not_start_process(self):
        for options in (["--plan", "--check-only"], ["-t", "0"]):
            result, process = self.invoke_download(options)
            self.assertNotEqual(result.exit_code, 0)
            process.assert_not_called()

    def test_child_failure_is_not_reported_as_success(self):
        result, _ = self.invoke_download(failure=subprocess.CalledProcessError(23, "installer"))
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("exit 23", result.output)
        self.assertIn("retained", result.output)

    def test_windows_is_rejected_without_starting_any_tool(self):
        with patch.object(sys, "platform", "win32"), patch.object(download.subprocess, "run") as process:
            result = CliRunner().invoke(cli, ["download"] + self.args)
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("Linux only", result.output)
        process.assert_not_called()

    def test_environment_setup_never_reinstalls_core(self):
        (self.environments / "MetaVirome/conda-meta").mkdir(parents=True)
        with patch.object(sys, "platform", "linux"), patch.object(setup.shutil, "which", return_value="/bin/bash"), patch.object(setup.subprocess, "run") as process:
            result = CliRunner().invoke(cli, ["set_up_env", "-c", str(self.environments), "--profile", "main-run", "--with-mags"])
        self.assertEqual(result.exit_code, 0, result.output)
        for flag in ("--skip-core", "--skip-existing", "--main-run", "--with-mags"):
            self.assertIn(flag, process.call_args.args[0])

    def test_setup_and_download_profiles_match(self):
        (self.environments / "MetaVirome/conda-meta").mkdir(parents=True)
        for args, default in (([], True), (["--profile", "all"], False)):
            with patch.object(sys, "platform", "linux"), patch.object(setup.shutil, "which", return_value="/bin/bash"), patch.object(setup.subprocess, "run") as process:
                result = CliRunner().invoke(cli, ["setup-env", *args], env={"METAVIROME_CONDA_ENV_DIR": str(self.environments)})
                self.assertEqual(result.exit_code, 0, result.output)
                self.assertEqual("--main-run" in process.call_args.args[0], default)
            result, process = self.invoke_download([*args, "--dry-run"])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertEqual("--main-run" in process.call_args.args[0], default)
            self.assertIn("--plan", process.call_args.args[0])

    def test_environment_setup_requires_the_bootstrapped_core(self):
        with patch.object(sys, "platform", "linux"), patch.object(setup.subprocess, "run") as process:
            result = CliRunner().invoke(cli, ["set_up_env", "-c", str(self.environments)])
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("Core environment is missing", result.output)
        process.assert_not_called()

    def test_database_command_rejects_single_environment_as_parent(self):
        (self.environments / "conda-meta").mkdir()
        result, process = self.invoke_download()
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("parent of all tool environments", result.output)
        process.assert_not_called()

    def test_installed_resource_lookup_does_not_need_source_checkout(self):
        installed = self.root / "share/MetaVirome/databases/install_databases.sh"
        installed.parent.mkdir(parents=True)
        installed.write_text("#!/usr/bin/env bash\n")
        resource = metadata.PackagePath("../../../share/MetaVirome/databases/install_databases.sh")
        distribution = types.SimpleNamespace(files=[resource], locate_file=lambda item: installed)
        with patch.object(download, "__file__", str(self.root / "lib/site-packages/MetaVirome/commands/download.py")), patch.object(download.metadata, "distribution", return_value=distribution):
            self.assertEqual(download.database_installer(), installed)


if __name__ == "__main__":
    unittest.main()
