#!/usr/bin/env python3
"""Build Tax_db indexes from matched, curated reference inputs in Virome-Tax."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from database_utils import checksum
from verify_databases import validate_database


def fasta_ids(path: Path) -> set[str]:
    ids = set()
    current = None
    length = 0
    with path.open(encoding="utf-8-sig") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            if line.startswith(">"):
                if current is not None and not length:
                    raise ValueError(f"Empty protein sequence: {current}")
                tokens = line[1:].split()
                if not tokens or tokens[0] in ids:
                    raise ValueError(f"Empty or duplicate FASTA ID in {path}")
                current = tokens[0]
                ids.add(current)
                length = 0
            else:
                if current is None or set(line.upper()) - set("ABCDEFGHIKLMNPQRSTVWXYZJUO*"):
                    raise ValueError(f"Invalid protein FASTA: {path}")
                length += len(line)
    if not ids or not length:
        raise ValueError(f"Missing or empty protein sequence: {path}")
    return ids


def validate_inputs(source: Path) -> dict:
    refseq = fasta_ids(source / "NCBI_RefSeq_viral.faa")
    imgvr = fasta_ids(source / "IMGVR_high-quality_phage_vOTU_representatives.faa")
    overlap = refseq & imgvr
    if overlap:
        raise ValueError(f"RefSeq and IMG/VR contain overlapping protein IDs: {sorted(overlap)[:5]}")
    tax_ids = set()
    with (source / "pro2ictv_8_rank_tax.txt").open(encoding="utf-8-sig") as handle:
        for line in handle:
            fields = line.rstrip("\r\n").split("\t")
            if len(fields) != 2 or len(fields[1].split(";")) != 8 or fields[0] in tax_ids:
                raise ValueError("RefSeq map requires unique protein ID and eight semicolon-separated ranks")
            tax_ids.add(fields[0])
    # The runtime mapper looks up DIAMOND subject IDs without changing them.
    if refseq != tax_ids:
        raise ValueError("RefSeq FASTA IDs and taxonomy map keys must match exactly, including accession versions")
    img_ids = set()
    with (source / "IMGVR_high-quality_phage_vOTU_representatives_pro2viral_gn_map.csv").open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not {"protein_id", "contig_id", "keywords"}.issubset(reader.fieldnames or ()):
            raise ValueError("IMG/VR map requires protein_id, contig_id, keywords columns")
        for row in reader:
            identifier = row["protein_id"]
            if not identifier or identifier in img_ids or not row["contig_id"] or len(row["keywords"].split(";")) != 8:
                raise ValueError("Invalid or duplicate IMG/VR protein mapping")
            img_ids.add(identifier)
    if img_ids != imgvr:
        raise ValueError("IMG/VR protein FASTA and protein-to-genome map do not contain identical IDs")
    hmm_ids = set()
    with (source / "marker_VOG.hmm").open(encoding="utf-8") as handle:
        for line in handle:
            if line.startswith("NAME"):
                identifier = line.split()[1]
                if identifier in hmm_ids:
                    raise ValueError(f"Duplicate marker HMM: {identifier}")
                hmm_ids.add(identifier)
    marker_ids = set()
    with (source / "VOG_marker_table.txt").open(encoding="utf-8-sig") as handle:
        for line in handle:
            if not line.strip() or line.startswith("#"):
                continue
            fields = line.rstrip("\r\n").split("\t")
            if len(fields) < 3 or fields[0] in marker_ids:
                raise ValueError("Invalid VOG marker table")
            marker_ids.add(fields[0])
    if not hmm_ids or hmm_ids != marker_ids:
        raise ValueError("Marker VOG HMM names and taxonomy table must match exactly")
    return {"refseq_proteins": len(refseq), "imgvr_proteins": len(imgvr), "marker_vogs": len(hmm_ids)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="Directory with the six matched source files specified in docs/INSTALL.md")
    parser.add_argument("--output", required=True, type=Path, help="New Tax_db directory")
    parser.add_argument("--release", required=True, help="Maintainer-defined frozen database release ID")
    parser.add_argument("--source-metadata", required=True, type=Path, help="JSON object recording upstream versions, dates, URLs and licenses")
    parser.add_argument("--threads", type=int, default=8)
    args = parser.parse_args()
    source, output = args.source.resolve(), args.output.resolve()
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Output already exists: {output}")
    if args.threads < 1:
        raise ValueError("threads must be positive")
    metadata = json.loads(args.source_metadata.read_text(encoding="utf-8"))
    if not isinstance(metadata, dict) or not all(metadata.get(key) for key in ("refseq", "ictv", "vog", "imgvr")):
        raise ValueError("Source metadata must describe refseq, ictv, vog and imgvr")
    for tool in ("diamond", "hmmpress"):
        if not shutil.which(tool):
            raise FileNotFoundError(f"Required tool is unavailable: {tool}; use Virome-Tax")
    counts = validate_inputs(source)
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".tax-build-", dir=output.parent))
    filenames = (
        "NCBI_RefSeq_viral.faa", "pro2ictv_8_rank_tax.txt", "marker_VOG.hmm", "VOG_marker_table.txt",
        "IMGVR_high-quality_phage_vOTU_representatives.faa",
        "IMGVR_high-quality_phage_vOTU_representatives_pro2viral_gn_map.csv",
    )
    print(f"Build directory: {stage}", flush=True)
    try:
        for name in filenames:
            shutil.copy2(source / name, stage / name)
        subprocess.run(["diamond", "makedb", "--in", str(stage / filenames[0]), "--db", str(stage / "NCBI_RefSeq_viral"), "--threads", str(args.threads)], check=True)
        subprocess.run(["hmmpress", str(stage / "marker_VOG.hmm")], check=True)
        problems = validate_database(stage.parent, "tax", stage)
        if problems:
            raise ValueError("; ".join(problems))
        manifest = {"release": args.release, "built_at": datetime.now(timezone.utc).isoformat(), "sources": metadata,
                    "counts": counts, "source_sha256": {name: checksum(stage / name) for name in filenames},
                    "diamond_version": subprocess.check_output(["diamond", "version"], text=True).strip()}
        (stage / "Tax_db_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        if output.exists() or output.is_symlink():
            raise FileExistsError(f"Output appeared during build: {output}")
        stage.rename(output)
        print(f"TAX_DB_STATUS=SUCCESS: {output}")
    except Exception:
        print(f"Build failed; diagnostic files were retained in {stage}")
        raise


if __name__ == "__main__":
    main()
