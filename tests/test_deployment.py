"""Offline checks for deployment validation and bundled release resources."""

import hashlib
import importlib.util
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch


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
        for expected, name in records:
            self.assertEqual(hashlib.sha256((root / name).read_bytes()).hexdigest(), expected)


if __name__ == "__main__":
    unittest.main()
