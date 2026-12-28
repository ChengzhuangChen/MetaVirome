"""Offline regression checks for database integrity and archive handling."""

import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile


DATABASES = Path(__file__).resolve().parents[1] / "databases"


def load_module(name):
    spec = importlib.util.spec_from_file_location(name, DATABASES / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


utils = load_module("database_utils")
verifier = load_module("verify_databases")
builder = load_module("build_tax_database")


class DatabaseToolsTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def test_extracts_regular_tar_and_zip_files(self):
        archive = self.root / "db.tar.gz"
        with tarfile.open(archive, "w:gz") as handle:
            member = tarfile.TarInfo("db/reference.txt")
            member.size = 4
            handle.addfile(member, io.BytesIO(b"data"))
        utils.extract_archive(archive, self.root / "tar")
        self.assertEqual((self.root / "tar/db/reference.txt").read_bytes(), b"data")
        archive = self.root / "db.zip"
        with zipfile.ZipFile(archive, "w") as handle:
            handle.writestr("db/reference.txt", "data")
        utils.extract_archive(archive, self.root / "zip")
        self.assertEqual((self.root / "zip/db/reference.txt").read_bytes(), b"data")

    def test_rejects_archive_traversal_and_external_links(self):
        for index, (name, link) in enumerate((("../escape", None), ("db/link", "../../escape"))):
            archive = self.root / f"bad-{index}.tar.gz"
            with tarfile.open(archive, "w:gz") as handle:
                member = tarfile.TarInfo(name)
                if link:
                    member.type = tarfile.SYMTYPE
                    member.linkname = link
                    handle.addfile(member)
                else:
                    member.size = 4
                    handle.addfile(member, io.BytesIO(b"data"))
            with self.assertRaises(ValueError):
                utils.extract_archive(archive, self.root / f"extract-{index}")
        self.assertFalse((self.root / "escape").exists())

    def test_rejects_zip_traversal(self):
        archive = self.root / "bad.zip"
        with zipfile.ZipFile(archive, "w") as handle:
            handle.writestr("../escape", "bad")
        with self.assertRaises(ValueError):
            utils.extract_archive(archive, self.root / "extract")

    def test_state_tracks_failure_without_completion(self):
        path = self.root / "state.json"
        utils.write_state(path, "tax", "running", "install.log")
        utils.write_state(path, "tax", "failed", "install.log")
        record = json.loads(path.read_text())
        self.assertEqual(record["status"], "failed")
        self.assertIn("started_at", record)

    def test_empty_dram_config_is_not_a_valid_database(self):
        target = self.root / "dram_db"
        target.mkdir()
        (target / "DRAM_CONFIG.json").write_text("{}")
        self.assertTrue(verifier.validate_database(self.root, "dram"))

    def test_dram_reports_missing_absolute_resource(self):
        target = self.root / "dram_db"
        target.mkdir()
        config = {"search_databases": {}, "database_descriptions": {}, "dram_sheets": {}}
        (target / "DRAM_CONFIG.json").write_text(json.dumps(config))
        problems = verifier.validate_database(self.root, "dram")
        self.assertTrue(any("kofam_hmm" in problem for problem in problems))
        self.assertTrue(any("amg_database" in problem for problem in problems))

    def test_checkv_requires_real_hmm_profiles(self):
        target = self.root / "checkv_db"
        for name in verifier.REQUIRED_PATHS["checkv"]:
            path = target / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("data")
        self.assertTrue(any("HMM profiles" in problem for problem in verifier.validate_database(self.root, "checkv")))
        hmm = target / "hmm_db/checkv_hmms/1.hmm"
        hmm.parent.mkdir()
        hmm.write_text("HMMER3/f\n")
        self.assertEqual(verifier.validate_database(self.root, "checkv"), [])

    def test_default_verifier_cli_accepts_no_database_keys(self):
        from unittest.mock import patch
        with patch.object(sys, "argv", ["verify_databases.py", str(self.root)]):
            self.assertEqual(verifier.parse_arguments().databases, [])

    def make_tax_sources(self):
        source = self.root / "source"
        source.mkdir()
        (source / "NCBI_RefSeq_viral.faa").write_text(">REF_1.1\nMKK\n")
        (source / "pro2ictv_8_rank_tax.txt").write_text("REF_1.1\tR;K;P;C;O;F;G;S\n")
        (source / "IMGVR_high-quality_phage_vOTU_representatives.faa").write_text(">IMG_1\nMAA\n")
        (source / "IMGVR_high-quality_phage_vOTU_representatives_pro2viral_gn_map.csv").write_text(
            "protein_id,contig_id,keywords\nIMG_1,genome_1,R;K;P;C;O;F;G;S\n"
        )
        (source / "marker_VOG.hmm").write_text("HMMER3/f\nNAME  VOG00001\n//\n")
        (source / "VOG_marker_table.txt").write_text("#VOG\tFunction\tTaxonomy\nVOG00001\tCapsid\tR;K;P;C;O;F\n")
        return source

    def test_tax_builder_matches_all_reference_ids(self):
        source = self.make_tax_sources()
        self.assertEqual(builder.validate_inputs(source), {"refseq_proteins": 1, "imgvr_proteins": 1, "marker_vogs": 1})

    def test_tax_builder_rejects_accession_version_mismatch(self):
        source = self.make_tax_sources()
        (source / "pro2ictv_8_rank_tax.txt").write_text("REF_1\tR;K;P;C;O;F;G;S\n")
        with self.assertRaisesRegex(ValueError, "must match exactly"):
            builder.validate_inputs(source)

    def test_tax_builder_rejects_missing_imgvr_mapping(self):
        source = self.make_tax_sources()
        (source / "IMGVR_high-quality_phage_vOTU_representatives_pro2viral_gn_map.csv").write_text("protein_id,contig_id,keywords\n")
        with self.assertRaisesRegex(ValueError, "identical IDs"):
            builder.validate_inputs(source)

    @unittest.skipUnless(os.name == "posix" and shutil.which("bash") and shutil.which("flock"), "Linux Bash/flock integration check")
    def test_installer_validates_and_skips_existing_payload(self):
        database_root, environment_root = self.root / "db", self.root / "envs"
        environment_root.mkdir()
        for name in verifier.REQUIRED_PATHS["tax"]:
            path = database_root / "Tax_db" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("data")
        mock_bin = self.root / "bin"
        mock_bin.mkdir()
        conda = mock_bin / "conda"
        conda.write_text("#!/usr/bin/env bash\nexit 99\n")
        conda.chmod(0o755)
        shutil.copy2(conda, mock_bin / "mamba")
        environment = {**os.environ, "PATH": str(mock_bin) + os.pathsep + os.environ["PATH"], "METAVIROME_PYTHON": sys.executable}
        result = subprocess.run(["bash", str(DATABASES / "install_databases.sh"), str(database_root), str(environment_root), "tax", "--skip-existing"], env=environment, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("[SKIP]", result.stdout)
        self.assertFalse((database_root / ".install/tax.json").exists())

    @unittest.skipUnless(os.name == "posix" and shutil.which("bash") and shutil.which("flock"), "Linux Bash/flock integration check")
    def test_zero_exit_downloader_with_incomplete_payload_is_recorded_failed(self):
        database_root, environment_root = self.root / "db", self.root / "envs"
        (environment_root / "Virome-VIBRANT/conda-meta").mkdir(parents=True)
        setup_bin = environment_root / "Virome-VIBRANT/bin"
        setup_bin.mkdir()
        for name in ("python", "download-db.sh"):
            program = setup_bin / name
            program.write_text("#!/usr/bin/env bash\nexit 0\n")
            program.chmod(0o755)
        mock_bin = self.root / "bin"
        mock_bin.mkdir()
        conda = mock_bin / "conda"
        conda.write_text('#!/usr/bin/env bash\nlast="${@: -1}"\nmkdir -p "$last/databases" "$last/files"\nexit 0\n')
        conda.chmod(0o755)
        shutil.copy2(conda, mock_bin / "mamba")
        environment = {**os.environ, "PATH": str(mock_bin) + os.pathsep + os.environ["PATH"], "METAVIROME_PYTHON": sys.executable}
        result = subprocess.run(["bash", str(DATABASES / "install_databases.sh"), str(database_root), str(environment_root), "vibrant"], env=environment, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        state = json.loads((database_root / ".install/vibrant.json").read_text())
        self.assertEqual(state["status"], "failed")
        self.assertFalse((database_root / "VIBRANT_db").exists())


if __name__ == "__main__":
    unittest.main()
