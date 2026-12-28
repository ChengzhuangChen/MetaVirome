"""Small local fixtures for download integrity and database installation plans."""

import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


DATABASES = Path(__file__).resolve().parents[1] / "databases"
sys.path.insert(0, str(DATABASES))
import database_utils as utils
import database_plan as plan


class DatabaseDownloadTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def fake_download(self, command, **kwargs):
        Path(command[command.index("--output") + 1]).write_bytes(b"reference")

    def test_new_download_hashes_before_publication(self):
        target = self.root / "reference.tar"
        digest = hashlib.md5(b"reference").hexdigest()
        with patch.object(utils.shutil, "which", return_value="curl"), patch.object(utils.subprocess, "run", side_effect=self.fake_download) as run:
            record = utils.download_file("https://example.org/reference", target, md5=digest)
            self.assertEqual(run.call_count, 1)
        self.assertTrue(target.is_file())
        self.assertEqual(record["md5"], digest)
        self.assertEqual(record["sha256"], hashlib.sha256(b"reference").hexdigest())
        self.assertTrue(record["trusted_checksum_supplied"])
        with patch.object(utils.subprocess, "run", side_effect=AssertionError("No second download")):
            self.assertEqual(utils.download_file(record["url"], target, md5=digest), record)

    def test_wrong_hash_retains_partial_but_never_publishes(self):
        target = self.root / "reference.tar"
        with patch.object(utils.shutil, "which", return_value="curl"), patch.object(utils.subprocess, "run", side_effect=self.fake_download):
            with self.assertRaisesRegex(ValueError, "MD5 checksum mismatch"):
                utils.download_file("https://example.org/reference", target, md5="0" * 32)
        self.assertFalse(target.exists())
        self.assertFalse(target.with_name(target.name + ".download.json").exists())
        self.assertTrue(target.with_name(target.name + ".part").exists())

    def test_old_url_only_cache_is_checked_and_migrated(self):
        target = self.root / "reference.tar"
        target.write_bytes(b"reference")
        target.with_name(target.name + ".source").write_text("https://example.org/reference\n")
        with patch.object(utils.subprocess, "run", side_effect=AssertionError("Unexpected download")):
            record = utils.download_file("https://example.org/reference", target)
        self.assertEqual(record["bytes"], 9)
        self.assertTrue(target.with_name(target.name + ".download.json").is_file())

    def test_foreign_partial_is_never_appended(self):
        target = self.root / "reference.tar"
        target.with_name(target.name + ".part").write_bytes(b"unrelated")
        target.with_name(target.name + ".part.source").write_text("https://other.example/file")
        with patch.object(utils.subprocess, "run") as process:
            with self.assertRaisesRegex(ValueError, "another URL"):
                utils.download_file("https://example.org/reference", target)
        process.assert_not_called()

    def test_corrupted_cached_content_is_rejected(self):
        target = self.root / "reference.tar"
        target.write_bytes(b"changed")
        target.with_name(target.name + ".download.json").write_text(json.dumps({"url": "https://example.org/reference", "sha256": "0" * 64}))
        with self.assertRaisesRegex(ValueError, "checksum changed"):
            utils.download_file("https://example.org/reference", target)

    def test_plan_preview_does_not_create_installation_roots(self):
        db, envs = self.root / "db", self.root / "envs"
        result = subprocess.run([sys.executable, str(DATABASES / "database_plan.py"), str(db), str(envs), "genomad", "checkv", "tax", "vcontact3"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("DATABASE_INSTALL_PLAN", result.stdout)
        self.assertIn("Virome-Tax", result.stdout)
        self.assertIn("Virome-vConTACT3", result.stdout)
        self.assertFalse(db.exists())
        self.assertFalse(envs.exists())

    def test_complete_partial_is_recovered_after_http_range_failure(self):
        target = self.root / "reference.tar"
        partial = target.with_name(target.name + ".part")
        partial.write_bytes(b"reference")
        partial.with_name(partial.name + ".source").write_text("https://example.org/reference")
        with patch.object(utils.shutil, "which", return_value="curl"), patch.object(utils.subprocess, "run", side_effect=subprocess.CalledProcessError(22, "curl")), patch.object(utils, "file_digests", wraps=utils.file_digests) as hashes:
            record = utils.download_file("https://example.org/reference", target, md5=hashlib.md5(b"reference").hexdigest())
        self.assertTrue(target.is_file())
        self.assertFalse(partial.exists())
        self.assertEqual(record["bytes"], 9)
        self.assertEqual(hashes.call_count, 1)

    def test_partial_is_not_recovered_without_trusted_checksum(self):
        target = self.root / "reference.tar"
        partial = target.with_name(target.name + ".part")
        partial.write_bytes(b"reference")
        partial.with_name(partial.name + ".source").write_text("https://example.org/reference")
        with patch.object(utils.shutil, "which", return_value="curl"), patch.object(utils.subprocess, "run", side_effect=subprocess.CalledProcessError(22, "curl")):
            with self.assertRaises(subprocess.CalledProcessError):
                utils.download_file("https://example.org/reference", target)
        self.assertFalse(target.exists())

    def test_incomplete_partial_is_not_published_after_range_failure(self):
        target = self.root / "reference.tar"
        partial = target.with_name(target.name + ".part")
        partial.write_bytes(b"ref")
        partial.with_name(partial.name + ".source").write_text("https://example.org/reference")
        with patch.object(utils.shutil, "which", return_value="curl"), patch.object(utils.subprocess, "run", side_effect=subprocess.CalledProcessError(22, "curl")):
            with self.assertRaises(subprocess.CalledProcessError):
                utils.download_file("https://example.org/reference", target, md5=hashlib.md5(b"reference").hexdigest())
        self.assertFalse(target.exists())
        self.assertTrue(partial.exists())

    def test_environment_preflight_reports_all_missing_prefixes(self):
        problems = plan.inspect_setup_environments(self.root, ["vibrant", "genomad"])
        self.assertEqual(len(problems), 2)
        self.assertTrue(any("Virome-VIBRANT" in value for value in problems))
        self.assertTrue(any("Virome-geNomad" in value for value in problems))

    def test_conda_metadata_does_not_hide_missing_setup_programs(self):
        prefix = self.root / "Virome-Tax"
        (prefix / "conda-meta").mkdir(parents=True)
        with patch.dict(plan.os.environ, {}, clear=True):
            problems = plan.inspect_setup_environments(self.root, ["tax"])
        self.assertEqual(len(problems), 3)
        self.assertTrue(any("hmmpress" in value for value in problems))

    def test_imported_tax_database_does_not_require_setup_environment(self):
        with patch.dict(plan.os.environ, {"METAVIROME_TAX_DB_SOURCE": str(self.root / "existing")}):
            self.assertEqual(plan.inspect_setup_environments(self.root, ["tax", "gtdb", "phabox2"]), [])

    def test_environment_preflight_checks_programs_without_running_them(self):
        prefix = self.root / "Virome-geNomad"
        (prefix / "conda-meta").mkdir(parents=True)
        (prefix / "bin").mkdir()
        for name in ("genomad", "python"):
            executable = prefix / "bin" / name
            executable.write_text("#!/usr/bin/env bash\nexit 99\n")
            executable.chmod(0o755)
        self.assertEqual(plan.inspect_setup_environments(self.root, ["genomad"]), [])

    def test_preflight_error_preserves_installation_profile_in_repair_hint(self):
        db, envs = self.root / "db", self.root / "envs"
        result = subprocess.run([sys.executable, str(DATABASES / "database_plan.py"), str(db), str(envs), "genomad", "--check-environments", "--profile", "main-run", "--with-mags"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("PREFLIGHT_FAIL", result.stdout)
        self.assertIn("--profile main-run --with-mags", result.stdout)
        self.assertFalse(db.exists())


if __name__ == "__main__":
    unittest.main()
