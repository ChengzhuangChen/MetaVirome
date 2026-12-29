"""Offline checks for deployment validation and bundled release resources."""

import hashlib
import importlib.util
import os
import shutil
import subprocess
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from MetaVirome.lifestyle_prediction import deephage


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_environment", ROOT / "environments/check_environment.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class DeploymentTests(unittest.TestCase):
    def test_all_yaml_environments_have_runtime_checks(self):
        names = {path.stem for path in (ROOT / "environments").glob("*.yml")}
        self.assertEqual(set(probe.REQUIREMENTS), names)

    def test_missing_interpreter_prefix_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "conda-meta").mkdir()
            with patch.object(probe.importlib, "import_module", return_value=types.SimpleNamespace()):
                result = probe.inspect_environment("MetaVirome", root)
            self.assertEqual(result["status"], "failed")
            self.assertTrue(any("Wrong Python" in message for message in result["problems"]))

    def test_program_from_another_environment_does_not_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "conda-meta").mkdir()
            with patch.object(sys, "prefix", str(root)), patch.object(probe.shutil, "which", return_value=str(root.parent / "other/bin/mmseqs")):
                result = probe.inspect_environment("Virome-MMseqs2", root)
            self.assertEqual(result["status"], "failed")
            self.assertTrue(any("mmseqs" in message for message in result["problems"]))

    def test_import_failure_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "conda-meta").mkdir()
            with patch.object(sys, "prefix", str(root)), patch.object(probe.importlib, "import_module", side_effect=ImportError("broken binary dependency")):
                result = probe.inspect_environment("MetaVirome", root)
            self.assertEqual(result["status"], "failed")
            self.assertTrue(any("broken binary dependency" in message for message in result["problems"]))

    def test_four_bundled_models_match_release_manifest(self):
        root = ROOT / "MetaVirome/lifestyle_prediction/deephage_models"
        records = [line.split() for line in (root / "SHA256SUMS").read_text().splitlines() if line.strip()]
        self.assertEqual(len(records), 4)
        self.assertEqual({name for _, name in records}, set(deephage.MODEL_FILES.values()))
        for expected, name in records:
            self.assertEqual(hashlib.sha256((root / name).read_bytes()).hexdigest(), expected)

    def test_checksum_manifest_must_cover_each_expected_file_once(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "SHA256SUMS"
            digest = hashlib.sha256(b"fixture").hexdigest()
            rows = []
            for name in deephage.MODEL_FILES.values():
                (root / name).write_bytes(b"fixture")
                rows.append(f"{digest}  {name}\n")
            self.assertEqual(deephage.verify_model_checksums(root), "not_available")
            for entries in ([], rows[:-1], rows[:1] * 4, ["malformed"], rows + [f"{digest}  other.h5"]):
                with self.subTest(entries=entries):
                    manifest.write_text("".join(entries))
                    with self.assertRaises(deephage.DeePhageError):
                        deephage.verify_model_checksums(root)
            manifest.write_text("".join(rows))
            self.assertEqual(deephage.verify_model_checksums(root), "verified")
            (root / next(iter(deephage.MODEL_FILES.values()))).write_bytes(b"changed")
            with self.assertRaisesRegex(deephage.DeePhageError, "Checksum mismatch"):
                deephage.verify_model_checksums(root)


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux Bash installer")
class InstallerStagesTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.prefix = self.root / "new disk" / "MetaVirome-install"
        self.shell = self.root / "etc/profile.d/conda.sh"
        self.shell.parent.mkdir(parents=True)
        self.shell.write_text('conda() { [[ $1 == activate && -x "$2/bin/python" ]]; }\n')
        conda = self.root / "conda"
        conda.write_text('#!/bin/bash\n[[ "$*" == "info --base" ]] || exit 1\necho "$PWD"\n')
        conda.chmod(0o755)
        self.env = dict(os.environ, PATH=f"{self.root}:{os.environ['PATH']}")
        shutil.copy(ROOT / "install.sh", self.root)

    def install(self, *args):
        return subprocess.run(
            ["bash", "install.sh", "--prefix", str(self.prefix), *args],
            cwd=self.root, env=self.env, capture_output=True, text=True, timeout=20,
        )

    def test_preflight_is_read_only_and_checks_activation(self):
        result = self.install("--stage", "preflight")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("DEPLOYMENT_STATUS=PREFLIGHT_OK", result.stdout)
        self.assertIn(str(self.prefix / "MetaVirome_db"), result.stdout)
        self.assertFalse(self.prefix.parent.exists())
        self.shell.unlink()
        result = self.install("--stage", "preflight")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Conda activation", result.stderr)
        self.assertFalse(self.prefix.parent.exists())

    def test_bad_prefix_and_missing_installation_fail_without_writes(self):
        for args in [("--stage", "check"), ("--stage", "databases"),
                     ("--prefix", "/path/to/MetaVirome-install")]:
            with self.subTest(args=args):
                result = self.install(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.prefix.parent.exists())
        self.prefix.parent.write_text("not a directory")
        self.assertIn("writable directory", self.install("--stage", "preflight").stderr)

    def test_core_only_creates_activation_without_databases(self):
        models = Path("MetaVirome/lifestyle_prediction/deephage_models")
        shutil.copytree(ROOT / models, self.root / models)
        installer = self.root / "environments/install_environments.sh"
        installer.parent.mkdir()
        installer.write_text(
            'set -eu\n[[ "$#" == 3 && "$2" == MetaVirome && "$3" == --skip-existing ]]\n'
            'mkdir -p "$1/MetaVirome/bin"\nln -s "$(command -v python)" "$1/MetaVirome/bin/python"\n'
        )
        result = self.install("--stage", "core")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("DEPLOYMENT_STATUS=STAGE_COMPLETED", result.stdout)
        self.assertNotIn("DEPLOYMENT_STATUS=VALIDATED", result.stdout)
        self.assertFalse((self.prefix / "MetaVirome_db").exists())
        result = subprocess.run(
            ["bash", "-c", 'source "$1/activate_metavirome.sh" && '
             '[[ "$METAVIROME_CONDA_ENV_DIR" == "$1/MetaVirome_conda_environments" && '
             '"$METAVIROME_DB_DIR" == "$1/MetaVirome_db" ]]', "bash", str(self.prefix)],
            cwd=self.root, env=self.env, capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_default_install_and_retry_use_the_same_paths(self):
        models = Path("MetaVirome/lifestyle_prediction/deephage_models")
        shutil.copytree(ROOT / models, self.root / models)
        env = self.root / "environments/install_environments.sh"
        db = self.root / "databases/install_databases.sh"
        env.parent.mkdir()
        db.parent.mkdir()
        env.write_text(
            'set -eu\n[[ $2 == --skip-existing && $3 == --main-run ]]\n'
            'mkdir -p "$1/MetaVirome/bin"\ntouch "$1/MetaVirome/bin/python"\n'
            'chmod +x "$1/MetaVirome/bin/python"\n'
        )
        db.write_text('exit 7\n')
        result = self.install()
        self.assertEqual(result.returncode, 7, result.stdout + result.stderr)
        self.assertIn("DEPLOYMENT_STATUS=FAILED", result.stdout)
        self.assertFalse((self.prefix / "activate_metavirome.sh").exists())
        db.write_text(
            'set -eu\n[[ $3 == --skip-existing && $4 == --main-run ]]\n'
            '[[ "$METAVIROME_PYTHON" == "$2/MetaVirome/bin/python" ]]\n'
            '[[ "$1" == "$(dirname "$2")/MetaVirome_db" ]]\n'
        )
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("DEPLOYMENT_STATUS=VALIDATED", result.stdout)
        self.assertTrue((self.prefix / "activate_metavirome.sh").is_file())


if __name__ == "__main__":
    unittest.main()
