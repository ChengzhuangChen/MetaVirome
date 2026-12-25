#!/usr/bin/env python3
"""Download matched reference data and build the integrated Tax_db in Virome-Tax."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from urllib.request import Request, urlopen

from database_utils import download_file as fetch, extract_archive, git_blob_hash


IMGVR_STEM = "IMGVR_high-quality_phage_vOTU_representatives"
RANKS = ("Realm", "Kingdom", "Phylum", "Class", "Order", "Family", "Genus")


def discover_refseq(listing: str) -> list[str]:
    """Include every numbered protein shard, including WP shards when present."""
    names = set(re.findall(r'href=["\'](viral\.(?:wp_protein\.)?\d+\.protein\.(?:faa|gpff)\.gz)["\']', listing))
    fasta = sorted(name for name in names if name.endswith(".faa.gz"))
    if not fasta:
        raise ValueError("No RefSeq viral protein shards found in the official directory listing")
    expected = {name.replace(".faa.gz", ".gpff.gz") for name in fasta}
    if expected != {name for name in names if name.endswith(".gpff.gz")}:
        raise ValueError("RefSeq protein FASTA and GPFF shard lists do not match")
    return sorted(names)


def remote_signature(url: str) -> dict:
    """Detect replacement of live RefSeq shards between discovery and download."""
    with urlopen(Request(url, method="HEAD"), timeout=60) as response:
        signature = {name: response.headers.get(name, "") for name in ("Content-Length", "Last-Modified", "ETag")}
    if not signature["Last-Modified"] and not signature["ETag"]:
        raise ValueError(f"Cannot freeze RefSeq source without modification metadata: {url}")
    return signature


def load_ictv(path: Path) -> dict[str, int]:
    ranks = {}
    with path.open(encoding="utf-8-sig") as handle:
        reader = csv.DictReader((line for line in handle if line.strip() and not line.startswith("#")), delimiter="\t")
        if not set(RANKS).issubset(reader.fieldnames or ()):
            raise ValueError("ICTV table is missing required rank columns")
        for row in reader:
            for index, rank in enumerate(RANKS):
                value = row[rank].strip()
                if value:
                    if value in ranks and ranks[value] != index:
                        raise ValueError(f"Ambiguous ICTV rank name: {value}")
                    ranks[value] = index
    if not ranks:
        raise ValueError("ICTV table contains no classified taxa")
    return ranks


def taxonomy(lineage: list[str], organism: str, ranks: dict[str, int]) -> str:
    values = ["NA"] * 8
    for name in lineage:
        if name in ranks:
            values[ranks[name]] = name
    # NCBI organism names are retained as the species-level label, not invented ICTV assignments.
    values[7] = organism or "NA"
    if any(any(character in value for character in ";\t\r\n") for value in values):
        raise ValueError("Unexpected delimiter in RefSeq taxonomy")
    return ";".join(values)


def prepare_refseq(cache: Path, names: list[str], source: Path, ranks: dict) -> dict:
    from Bio import SeqIO

    annotations = {}
    for name in names:
        if not name.endswith(".gpff.gz"):
            continue
        print(f"[PARSE] {name}", flush=True)
        with gzip.open(cache / name, "rt", encoding="utf-8") as handle:
            for record in SeqIO.parse(handle, "genbank"):
                value = taxonomy(record.annotations.get("taxonomy", []), record.annotations.get("organism", ""), ranks)
                if record.id in annotations and annotations[record.id] != value:
                    raise ValueError(f"Conflicting RefSeq protein taxonomy: {record.id}")
                annotations[record.id] = value
    seen, omitted = set(), 0
    with (source / "NCBI_RefSeq_viral.faa").open("w", encoding="utf-8") as fasta, (source / "pro2ictv_8_rank_tax.txt").open("w", encoding="utf-8") as mapping:
        for name in names:
            if not name.endswith(".faa.gz"):
                continue
            with gzip.open(cache / name, "rt", encoding="utf-8") as handle:
                for record in SeqIO.parse(handle, "fasta"):
                    if record.id not in annotations:
                        omitted += 1
                        continue
                    if record.id in seen:
                        raise ValueError(f"Duplicate RefSeq protein ID: {record.id}")
                    seen.add(record.id)
                    fasta.write(f">{record.id}\n{record.seq}\n")
                    mapping.write(f"{record.id}\t{annotations[record.id]}\n")
    if not seen:
        raise ValueError("No RefSeq proteins have matched GPFF taxonomy")
    print(f"[REFSEQ] retained={len(seen)}; omitted_without_exact_versioned_GPFF={omitted}", flush=True)
    return {"retained": len(seen), "omitted_without_gpff": omitted}


def prepare_markers(archive: Path, table: Path, output: Path) -> int:
    ids = set()
    for line in table.read_text(encoding="utf-8-sig").splitlines():
        if line.strip() and not line.startswith("#"):
            identifier = line.split("\t")[0]
            if identifier in ids:
                raise ValueError(f"Duplicate VOG marker: {identifier}")
            ids.add(identifier)
    found = set()
    with tarfile.open(archive, "r|gz") as handle, output.open("wb") as combined:
        for member in handle:
            identifier = Path(member.name).stem
            if identifier not in ids or not member.name.endswith(".hmm"):
                continue
            if not member.isfile() or identifier in found:
                raise ValueError(f"Invalid or duplicate VOG member: {member.name}")
            with handle.extractfile(member) as hmm:
                shutil.copyfileobj(hmm, combined)
            combined.write(b"\n")
            found.add(identifier)
    if not ids or found != ids:
        raise ValueError(f"VOG97 does not contain all requested markers: {sorted(ids - found)[:10]}")
    return len(found)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--threads", type=int, default=8)
    args = parser.parse_args()
    if args.threads < 1 or args.output.exists() or args.output.is_symlink():
        raise ValueError("threads must be positive and output must not exist")
    from Bio import SeqIO  # Fail before downloads when Biopython is unavailable.
    for tool in ("diamond", "hmmpress"):
        if not shutil.which(tool):
            raise FileNotFoundError(f"{tool} is required; run this script in Virome-Tax")
    script_dir = Path(__file__).resolve().parent
    config = json.loads((script_dir / "tax_sources.json").read_text(encoding="utf-8"))
    cache = args.cache_dir.resolve()
    cache.mkdir(parents=True, exist_ok=True)
    records = {}
    for name, blob in config["curated_files"].items():
        records[name] = fetch(config["curated_base_url"] + name, cache / name, blob=blob)
    records["vog97.hmm.tar.gz"] = fetch(config["vog_url"], cache / "vog97.hmm.tar.gz", md5=config["vog_md5"])
    catalog = cache / "refseq_catalog.json"
    if not catalog.exists():
        with urlopen(config["refseq_base_url"], timeout=60) as response:
            names = discover_refseq(response.read().decode("utf-8"))
        signatures = {name: remote_signature(config["refseq_base_url"] + name) for name in names}
        temporary = catalog.with_suffix(".tmp")
        temporary.write_text(json.dumps({"base_url": config["refseq_base_url"], "discovered_at": datetime.now(timezone.utc).isoformat(), "files": names, "remote_signatures": signatures}, indent=2) + "\n", encoding="utf-8")
        temporary.replace(catalog)
    snapshot = json.loads(catalog.read_text(encoding="utf-8"))
    if snapshot["base_url"] != config["refseq_base_url"] or snapshot["files"] != discover_refseq("".join(f'href="{name}"' for name in snapshot["files"])):
        raise ValueError("Cached RefSeq catalog is inconsistent")
    for name in snapshot["files"]:
        url = config["refseq_base_url"] + name
        # Fully cached files remain usable offline after upstream replacement.
        if not (cache / name).is_file() and remote_signature(url) != snapshot["remote_signatures"][name]:
            raise ValueError(f"RefSeq changed since discovery; use a new cache/database root: {name}")
        records[name] = fetch(config["refseq_base_url"] + name, cache / name)
        if snapshot["remote_signatures"][name]["Content-Length"] and records[name]["bytes"] != int(snapshot["remote_signatures"][name]["Content-Length"]):
            raise ValueError(f"RefSeq download size differs from frozen catalog: {name}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    source = Path(tempfile.mkdtemp(prefix=".tax-sources-", dir=args.output.parent))
    print(f"[BUILD] Source workspace retained for diagnostics: {source}", flush=True)
    counts = prepare_refseq(cache, snapshot["files"], source, load_ictv(cache / "ICTV_Master_Species_List.txt"))
    shutil.copy2(cache / "VOG_marker_table.txt", source / "VOG_marker_table.txt")
    counts["marker_vogs"] = prepare_markers(cache / "vog97.hmm.tar.gz", source / "VOG_marker_table.txt", source / "marker_VOG.hmm")
    combined = source / "imgvr.tar.gz"
    with combined.open("wb") as output:
        for name in sorted(config["curated_files"]):
            if name.startswith(IMGVR_STEM + ".tar.gz"):
                with (cache / name).open("rb") as part:
                    shutil.copyfileobj(part, output, 8 * 1024 * 1024)
    extracted = source / "imgvr"
    extract_archive(combined, extracted)
    for suffix in (".faa", "_pro2viral_gn_map.csv"):
        matches = list(extracted.rglob(IMGVR_STEM + suffix))
        if len(matches) != 1:
            raise ValueError(f"Expected exactly one IMG/VR file: {IMGVR_STEM + suffix}")
        shutil.copy2(matches[0], source / matches[0].name)
    metadata = {
        "refseq": {**snapshot, "policy": "Exact versioned protein IDs; exclude unmatched GPFF records", "counts": counts},
        "ictv": {"release": config["ictv_release"], "policy": "Exact upper-rank name matches; NCBI organism as species label; unknown ranks NA"},
        "vog": {"release": "97", "official_md5": config["vog_md5"]},
        "imgvr": {"curated_revision": config["curated_revision"], "policy": "Use the matched curated high-quality representatives and protein map unchanged"},
        "downloads": records, "source_config": config,
        "integrity_note": "Pinned curated Git blobs and official VOG MD5 checked. RefSeq gzip integrity and local SHA256 recorded; not an independently authenticated release checksum.",
        "redistribution_note": "Retain upstream provenance. Check NCBI, ICTV, VOGDB and IMG/VR data terms before redistribution."
    }
    provenance = source / "sources.json"
    provenance.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    subprocess.run([sys.executable, str(script_dir / "build_tax_database.py"), "--source", str(source),
                    "--output", str(args.output.resolve()), "--release", "MetaVirome-Tax-" + datetime.now(timezone.utc).strftime("%Y%m%d"),
                    "--source-metadata", str(provenance), "--threads", str(args.threads)], check=True)


if __name__ == "__main__":
    main()
