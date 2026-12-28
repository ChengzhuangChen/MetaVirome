#!/usr/bin/env python3
"""Build audited, domain-specific GTDB-Tk de novo trees for iPHoP."""

import argparse
from copy import copy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys


def parse_arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--genome-dir", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--db-dir", required=True, type=Path)
    parser.add_argument("--cpus", type=int, default=8)
    parser.add_argument("--bacteria-outgroup", default="p__Patescibacteriota")
    parser.add_argument("--archaea-outgroup", default="p__Altiarchaeota")
    return parser.parse_args()


def classify_domains(identify_dir: Path):
    """Use the installed GTDB-Tk marker reader and its domain-assignment rule."""
    from gtdbtk.config.common import CONFIG
    from gtdbtk.files.marker.copy_number import CopyNumberFileBAC120, CopyNumberFileAR53

    counts = {}
    for domain, reader_class in (("bacteria", CopyNumberFileBAC120),
                                 ("archaea", CopyNumberFileAR53)):
        reader = reader_class(str(identify_dir), "gtdbtk")
        reader.read()
        counts[domain] = {
            name: len(reader.get_single_copy_hits(name)) for name in reader.genomes
        }
    assigned = {"bacteria": set(), "archaea": set()}
    for name in set(counts["bacteria"]) | set(counts["archaea"]):
        bac = counts["bacteria"].get(name, 0) / CONFIG.BAC_MARKER_COUNT
        arc = counts["archaea"].get(name, 0) / CONFIG.AR_MARKER_COUNT
        if bac or arc:
            assigned["bacteria" if bac >= arc else "archaea"].add(name)
    return assigned


def run_domain(args, marker_flag: str, outgroup: str, environment) -> dict:
    command = [
        "gtdbtk", "de_novo_wf",
        "--genome_dir", str(args.genome_dir.resolve()), marker_flag,
        "--outgroup_taxon", outgroup,
        "--out_dir", str(args.out_dir.resolve()),
        "--cpus", str(args.cpus), "--force", "--extension", "fasta",
        "--keep_intermediates",
    ]
    print("Executing: " + " ".join(command), flush=True)
    result = subprocess.run(command, env=environment, check=False)
    return {"command": command, "return_code": result.returncode}


def publish_domain(output: Path, target: Path, domain: str, expected_ids: set) -> set:
    """Publish exactly one tree and its matching taxonomy, preserving iPHoP layout."""
    prefix = "bac" if domain == "bacteria" else "ar"
    trees = {path.resolve() for path in output.rglob("gtdbtk." + prefix + "*.decorated.tree")
             if path.is_file() and path.stat().st_size}
    if len(trees) != 1:
        raise RuntimeError("Expected one non-empty decorated tree for " + domain)
    tree = trees.pop()
    taxonomies = {path.resolve() for path in output.rglob(tree.name + "-taxonomy")
                  if path.is_file() and path.stat().st_size}
    if len(taxonomies) != 1:
        raise RuntimeError("Missing or ambiguous decorated-tree taxonomy for " + domain)
    taxonomy = taxonomies.pop()
    classified = set()
    with taxonomy.open(encoding="utf-8") as handle:
        for line in handle:
            fields = line.strip().split("\t")
            if len(fields) >= 2:
                classified.add(fields[0])
    included = expected_ids & classified
    if not included:
        raise RuntimeError("No input MAG was included in the " + domain + " tree taxonomy")
    tree_text = tree.read_text(encoding="utf-8")
    for identifier in included:
        if re.search(r"[(,]\s*'?" + re.escape(identifier) + r"'?(?=[:),\s])", tree_text) is None:
            raise RuntimeError("MAG is listed in taxonomy but absent from its tree: " + identifier)
    (target / "infer").mkdir(exist_ok=True)
    shutil.copyfile(tree, target / tree.name)
    shutil.copyfile(taxonomy, target / "infer" / taxonomy.name)
    return included


def write_record(path: Path, record: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def main() -> int:
    args = parse_arguments()
    if args.cpus < 1:
        raise ValueError("--cpus must be positive")
    if not args.genome_dir.is_dir() or not args.db_dir.is_dir():
        raise FileNotFoundError("Prepared MAG directory or GTDB-Tk database is missing")
    genomes = {path.stem: path.resolve() for path in args.genome_dir.glob("*.fasta")
               if path.is_file() and path.stat().st_size}
    if not genomes:
        raise ValueError("No prepared .fasta MAG files were found")
    if args.out_dir.exists() and any(args.out_dir.iterdir()):
        raise FileExistsError("GTDB-Tk de novo output is not empty: " + str(args.out_dir))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    environment = dict(os.environ)
    environment["GTDBTK_DATA_PATH"] = str(args.db_dir.resolve())
    # The installed GTDB-Tk configuration reads its data path during import.
    os.environ["GTDBTK_DATA_PATH"] = environment["GTDBTK_DATA_PATH"]
    manifest = args.out_dir / "metavirome_gtdbtk_denovo.json"
    record = {"status": "running", "runs": [], "domains": {}, "mag_inclusion": {}}
    write_record(manifest, record)
    try:
        identify_dir = args.out_dir / "marker_preflight"
        command = [
            "gtdbtk", "identify", "--genome_dir", str(args.genome_dir.resolve()),
            "--out_dir", str(identify_dir), "--extension", "fasta",
            "--cpus", str(args.cpus),
        ]
        print("Executing: " + " ".join(command), flush=True)
        result = subprocess.run(command, env=environment, check=False)
        record["runs"].append({"command": command, "return_code": result.returncode})
        if result.returncode != 0:
            raise RuntimeError("GTDB-Tk marker identification failed with exit " + str(result.returncode))
        domains = classify_domains(identify_dir)
        for name in sorted(genomes):
            record["mag_inclusion"][name] = {"status": "excluded", "reason": "no_usable_domain_markers"}
        for domain, flag, outgroup in (
            ("bacteria", "--bacteria", args.bacteria_outgroup),
            ("archaea", "--archaea", args.archaea_outgroup),
        ):
            selected = domains[domain] & set(genomes)
            if not selected:
                record["domains"][domain] = {"status": "skipped", "reason": "no_eligible_mags"}
                print("SKIP: No eligible " + domain + " MAGs; no de novo run was started.")
                continue
            inputs = args.out_dir / "domain_inputs" / domain
            inputs.mkdir(parents=True)
            for name in sorted(selected):
                (inputs / (name + ".fasta")).symlink_to(genomes[name])
            domain_args = copy(args)
            domain_args.genome_dir = inputs
            domain_args.out_dir = args.out_dir / "domain_runs" / domain
            run = run_domain(domain_args, flag, outgroup, environment)
            record["runs"].append(run)
            if run["return_code"] != 0:
                raise RuntimeError("GTDB-Tk " + domain + " de novo run failed with exit " + str(run["return_code"]))
            included = publish_domain(domain_args.out_dir, args.out_dir, domain, selected)
            record["domains"][domain] = {"status": "completed", "included_mags": sorted(included)}
            for name in sorted(selected):
                record["mag_inclusion"][name] = {
                    "domain": domain, "status": "included" if name in included else "excluded",
                    "reason": "tree_taxonomy" if name in included else "not_retained_after_alignment",
                }
                if name not in included:
                    print("WARNING: MAG excluded after alignment: " + name, file=sys.stderr)
        if not any(item["status"] == "included" for item in record["mag_inclusion"].values()):
            raise RuntimeError("No MAG was included in any GTDB-Tk de novo tree")
        record["status"] = "completed"
        record["decorated_trees"] = [str(path.resolve()) for path in sorted(args.out_dir.glob("gtdbtk.*.decorated.tree"))]
    except Exception as error:
        record.update({"status": "failed", "error": str(error)})
        raise
    finally:
        record["finished_at"] = datetime.now(timezone.utc).isoformat()
        write_record(manifest, record)
    print(manifest)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print("GTDB-Tk de novo wrapper error: " + str(error), file=sys.stderr)
        raise SystemExit(1)
