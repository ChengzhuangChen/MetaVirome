"""Offline checks for published workflow assets; no analysis tools run."""

from pathlib import Path
import re
import struct
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs/assets"
STEM = "metavirome-workflow"
NS = {"svg": "http://www.w3.org/2000/svg"}


class VisualAssetTests(unittest.TestCase):
    def test_current_workflow_is_editable_and_complete(self):
        root = ET.parse(ASSETS / (STEM + ".svg")).getroot()
        labels = " ".join("".join(n.itertext()) for n in root.findall(".//svg:text", NS))
        self.assertNotRegex(labels, r"[\u4e00-\u9fff]")
        self.assertFalse(root.findall(".//svg:image", NS))
        for term in ("MetaVirome Workflow", "vOTUs.fasta", "VIBRANT", "VirSorter2",
                     "geNomad", "vRhyme", "MMseqs2", "DeePhage", "MetaPop", "DRAM-v",
                     "iPHoP", "AntiDefenseFinder", "vConTACT3", "RefSeq v230", "v0.1.2", "MetaQUAST", "Bowtie2", "CoverM"):
            self.assertIn(term, labels)
        self.assertEqual(labels.count("CheckV"), 2)

    def test_documentation_uses_current_assets(self):
        for name in ("README.md", "README.zh-CN.md", "README.zh-TW.md", "docs/VISUALS.md", "docs/VISUALS.zh-TW.md"):
            content = (ROOT / name).read_text(encoding="utf-8")
            for ext in ("svg", "png"):
                self.assertIn(STEM + "." + ext, content)
            for link in re.findall(r"\]\(([^)]*metavirome-[^)]*)\)", content):
                self.assertTrue((ROOT / name).parent.joinpath(link).is_file(), link)

    def test_png_dimensions_and_transparent_brand_assets(self):
        for name, width, height, alpha in (
            (STEM + ".png", 3200, 2760, False),
            ("metavirome-icon.png", 1024, 1024, True),
            ("metavirome-wordmark.png", 2048, 480, True),
        ):
            data = (ASSETS / name).read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", data[16:24]), (width, height))
            if alpha:
                self.assertEqual(data[25], 6)

