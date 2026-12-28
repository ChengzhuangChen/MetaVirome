"""Offline checks for deployment validation and bundled release resources."""

import hashlib
import importlib.util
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


if __name__ == "__main__":
    unittest.main()
