"""Offline regression tests for automatic taxonomy database preparation."""

import gzip
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch


DATABASES = Path(__file__).resolve().parents[1] / "databases"
sys.path.insert(0, str(DATABASES))
import prepare_tax_database as prepare


class TaxPreparationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def test_discovers_all_numbered_and_wp_pairs(self):
        names = [f"viral.{prefix}protein.{extension}.gz" for prefix in ("1.", "2.", "wp_protein.1.") for extension in ("faa", "gpff")]
        listing = "".join(f'<a href="{name}">{name}</a>' for name in names)
        self.assertEqual(prepare.discover_refseq(listing), sorted(names))

    def test_missing_gpff_shard_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "do not match"):
            prepare.discover_refseq('href="viral.1.protein.faa.gz"')

    def test_missing_fasta_shard_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "No RefSeq"):
            prepare.discover_refseq('href="viral.1.protein.gpff.gz"')

    def test_ictv_ranks_and_unknowns_do_not_shift(self):
        table = self.root / "ictv.tsv"
        table.write_text("# Frozen ICTV table\n" + "\t".join(prepare.RANKS) + "\n" + "RealmA\t\t\t\t\tFamilyA\tGenusA\n", encoding="utf-8")
        ranks = prepare.load_ictv(table)
        self.assertEqual(prepare.taxonomy(["Viruses", "RealmA", "FamilyA", "Unknown"], "VirusA", ranks), "RealmA;NA;NA;NA;NA;FamilyA;NA;VirusA")

    def test_ambiguous_ictv_names_are_rejected(self):
        table = self.root / "ictv.tsv"
        table.write_text("\t".join(prepare.RANKS) + "\nSame\tSame\t\t\t\t\t\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            prepare.load_ictv(table)

    def test_delimiters_in_taxonomy_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "delimiter"):
            prepare.taxonomy([], "Virus;wrong", {})

    def test_git_blob_digest_matches_git_object_format(self):
        data = self.root / "data.txt"
        data.write_bytes(b"test content\n")
        self.assertEqual(prepare.git_blob_hash(data), "d670460b4b4aece5915caf5c68d12f560a9fe3e4")

    def test_complete_cache_is_checked_and_reused_without_network(self):
        data = self.root / "data.txt"
        data.write_bytes(b"data")
        record = {"url": "https://example.org/file", "sha256": hashlib.sha256(b"data").hexdigest()}
        data.with_name(data.name + ".download.json").write_text(json.dumps(record))
        with patch.object(prepare.subprocess, "run", side_effect=AssertionError("Unexpected network access")):
            self.assertEqual(prepare.fetch(record["url"], data), record)
        data.write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "checksum changed"):
            prepare.fetch(record["url"], data)

    def test_wrong_pinned_blob_fails_even_with_matching_cache_sha256(self):
        data = self.root / "data.txt"
        data.write_bytes(b"data")
        record = {"url": "https://example.org/file", "sha256": hashlib.sha256(b"data").hexdigest()}
        data.with_name(data.name + ".download.json").write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, "Git blob"):
            prepare.fetch(record["url"], data, blob="0" * 40)

    def test_untracked_cached_file_is_not_trusted(self):
        data = self.root / "data.txt"
        data.write_bytes(b"data")
        with self.assertRaisesRegex(ValueError, "Untracked"):
            prepare.fetch("https://example.org/file", data)

    def test_marker_archive_selects_only_requested_hmms(self):
        archive = self.root / "vog.tar.gz"
        with tarfile.open(archive, "w:gz") as handle:
            for identifier in ("VOG00001", "VOG00002"):
                value = f"NAME {identifier}\n//\n".encode()
                member = tarfile.TarInfo(f"hmm/{identifier}.hmm")
                member.size = len(value)
                handle.addfile(member, io.BytesIO(value))
        table, output = self.root / "table.tsv", self.root / "marker.hmm"
        table.write_text("#VOG\tFunction\tTaxonomy\nVOG00002\tcapsid\tFamilyA\n")
        self.assertEqual(prepare.prepare_markers(archive, table, output), 1)
        self.assertIn("VOG00002", output.read_text())
        self.assertNotIn("VOG00001", output.read_text())
        table.write_text("VOG99999\tmissing\tNA\n")
        with self.assertRaisesRegex(ValueError, "does not contain"):
            prepare.prepare_markers(archive, table, output)

    @unittest.skipUnless(importlib.util.find_spec("Bio"), "Biopython fixture parser")
    def test_refseq_keeps_versioned_ids_and_excludes_unmatched_records(self):
        from Bio import SeqIO
        from Bio.Seq import Seq
        from Bio.SeqRecord import SeqRecord

        source = self.root / "source"
        source.mkdir()
        fasta = "viral.1.protein.faa.gz"
        gpff = "viral.1.protein.gpff.gz"
        record = SeqRecord(Seq("MAA"), id="YP_000001.2", name="YP_000001", description="example")
        record.annotations.update(molecule_type="protein", organism="VirusA", taxonomy=["Viruses", "FamilyA"])
        with gzip.open(self.root / gpff, "wt") as handle:
            SeqIO.write([record], handle, "genbank")
        with gzip.open(self.root / fasta, "wt") as handle:
            handle.write(">YP_000001.2\nMAA\n>YP_000001.1\nMAA\n")
        result = prepare.prepare_refseq(self.root, [fasta, gpff], source, {"FamilyA": 5})
        self.assertEqual(result, {"retained": 1, "omitted_without_gpff": 1})
        self.assertEqual((source / "NCBI_RefSeq_viral.faa").read_text(), ">YP_000001.2\nMAA\n")
        self.assertTrue((source / "pro2ictv_8_rank_tax.txt").read_text().startswith("YP_000001.2\t"))

    def test_source_manifest_uses_immutable_revision_and_only_required_tables(self):
        config = json.loads((DATABASES / "tax_sources.json").read_text())
        self.assertIn(config["curated_revision"], config["curated_base_url"])
        self.assertEqual(set(config["curated_files"]), {"ICTV_Master_Species_List.txt", "VOG_marker_table.txt"})
        self.assertEqual(config["vog_md5"], "433eaabf1405a10a5170ce3e3d334602")

    def test_refseq_head_requires_a_version_signature(self):
        from unittest.mock import MagicMock
        response = MagicMock()
        response.__enter__.return_value.headers = {"Content-Length": "12"}
        with patch.object(prepare, "urlopen", return_value=response):
            with self.assertRaisesRegex(ValueError, "modification metadata"):
                prepare.remote_signature("https://example.org/viral.1.protein.faa.gz")
        response.__enter__.return_value.headers = {"Content-Length": "12", "ETag": "revision-A"}
        with patch.object(prepare, "urlopen", return_value=response):
            self.assertEqual(prepare.remote_signature("https://example.org/file")["ETag"], "revision-A")


if __name__ == "__main__":
    unittest.main()
