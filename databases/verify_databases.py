#!/usr/bin/env python3
"""Validate the on-disk database layout expected by MetaVirome."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys


DATABASE_DIRECTORIES = {
    "vibrant": "VIBRANT_db",
    "virsorter2": "VirSorter2_db",
    "genomad": "geNomad_db",
    "checkv": "checkv_db",
    "tax": "Tax_db",
    "vcontact3": "vConTACT3_db",
    "phabox2": "phabox2_db",
    "gtdb": "GTDB_R232_db",
    "iphop": "iPHoP_db",
    "cherry": "cherry_db",
    "antidefense": "antidefense-finder_db",
    "dram": "dram_db",
}

REQUIRED_PATHS = {
    "vibrant": (
        "databases/KEGG_profiles_prokaryotes.HMM",
        "databases/Pfam-A_v32.HMM",
        "databases/VOGDB94_phage.HMM",
        "files",
    ),
    "virsorter2": ("group", "hmm", "rbs"),
    "genomad": (
        "genomad_db", "genomad_db.dbtype", "genomad_db.index",
        "genomad_db_h", "genomad_db_h.dbtype", "genomad_db_h.index",
        "genomad_db_taxonomy", "genomad_marker_metadata.tsv", "version.txt",
        "names.dmp", "nodes.dmp", "genomad_integrase_db", "genomad_integrase_db.dbtype",
    ),
    "checkv": (
        "genome_db/checkv_reps.dmnd", "genome_db/checkv_reps.tsv",
        "hmm_db/checkv_hmms.tsv", "hmm_db/genome_lengths.tsv",
    ),
    "vcontact3": ("230.json", "v230"),
    "tax": (
        "NCBI_RefSeq_viral.dmnd",
        "pro2ictv_8_rank_tax.txt",
        "marker_VOG.hmm",
        "marker_VOG.hmm.h3f", "marker_VOG.hmm.h3i", "marker_VOG.hmm.h3m", "marker_VOG.hmm.h3p",
        "VOG_marker_table.txt",
    ),
    "phabox2": (
        "RefVirus.faa", "RefVirus.dmnd", "database_aai.tsv", "RefVirus_anno.pkl",
        "protein2token.pkl", "pc2wordsid.pkl", "bert/config.json", "bert_config/vocab.txt",
    ),
    "gtdb": ("markers", "msa", "taxonomy", "metadata/metadata.txt", "radii", "pplacer", "masks"),
    "iphop": (
        "db_infos",
        "db_infos/Translate_genus_to_full_taxo.tsv",
        "db_infos/Host_Genomes.tsv",
        "db/rafah_data",
        "db/rewish_models",
    ),
    "cherry": (
        "genus2host.pkl",
        "genus2hostlineage.pkl",
        "hostacc2ncbi.pkl",
        "hostacc2gtdb.pkl",
        "RefVirus.faa",
        "RefVirus.dmnd",
        "RefVirus.csv",
        "database_aai.tsv",
        "taxid.csv",
        "nodes.csv",
        "names.csv",
        "CRISPRs_acc2host.pkl",
        "CRT1.2-CLI.jar",
    ),
    "antidefense": (
        "defense-finder-models",
        "defense-finder-models/definitions",
        "defense-finder-models/profiles",
        "defense-finder-models/metadata.yml",
        "CasFinder",
        "CasFinder/definitions",
        "CasFinder/profiles",
        "CasFinder/metadata.yml",
    ),
    "dram": ("DRAM_CONFIG.json",),
}


def existing_nonempty(path: Path) -> bool:
    if path.is_file():
        return path.stat().st_size > 0
    if path.is_dir():
        try:
            next(path.iterdir())
        except StopIteration:
            return False
        return True
    return False


def validate_installation_state(root: Path, key: str) -> list[str]:
    """Reject incomplete tracked installations; permit untracked imported data."""
    state_file = root / ".install" / f"{key}.json"
    if not state_file.exists():
        return []
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return [f"invalid installation record: {state_file}: {error}"]
    if not isinstance(state, dict) or state.get("status") != "completed":
        return [f"installation did not complete; inspect state and logs: {state_file}"]
    return []


def validate_database(root: Path, key: str, database_path: Path | None = None) -> list[str]:
    database = database_path if database_path is not None else root / DATABASE_DIRECTORIES[key]
    problems: list[str] = []
    if not database.is_dir():
        return [f"missing database directory: {database}"]

    for relative in REQUIRED_PATHS[key]:
        path = database / relative
        if not existing_nonempty(path):
            problems.append(f"missing or empty: {path}")

    if key == "vcontact3":
        try:
            metadata = json.loads((database / "230.json").read_text(encoding="utf-8"))
            if not isinstance(metadata, dict) or not metadata:
                problems.append("Empty or invalid vConTACT3 metadata")
        except (OSError, ValueError) as error:
            problems.append(f"Cannot read vConTACT3 metadata: {error}")
        if not (database / "v230").is_dir():
            problems.append("Missing vConTACT3 v230 directory")
    elif key == "vibrant":
        for model in ("KEGG_profiles_prokaryotes.HMM", "Pfam-A_v32.HMM", "VOGDB94_phage.HMM"):
            for suffix in (".h3f", ".h3i", ".h3m", ".h3p"):
                path = database / "databases" / (model + suffix)
                if not existing_nonempty(path):
                    problems.append(f"missing or empty HMMER index: {path}")
    elif key == "checkv":
        diamond_prefix = database / "genome_db" / "checkv_reps"
        if not any(diamond_prefix.parent.glob(f"{diamond_prefix.name}.dmnd")):
            problems.append(f"missing CheckV DIAMOND database: {diamond_prefix}.dmnd")
        if not any(path.is_file() and path.stat().st_size for path in (database / "hmm_db").rglob("*.hmm")):
            problems.append(f"missing CheckV HMM profiles: {database / 'hmm_db'}")
    elif key == "phabox2":
        if not any(existing_nonempty(database / "bert" / name) for name in ("pytorch_model.bin", "model.safetensors")):
            problems.append(f"missing PhaTYP model weights: {database / 'bert'}")
    elif key == "cherry":
        blast_prefix = database / "crispr_db" / "allCRISPRs"
        if not all(existing_nonempty(Path(str(blast_prefix) + suffix)) for suffix in (".nhr", ".nin", ".nsq")):
            problems.append(f"missing CHERRY CRISPR BLAST database: {blast_prefix}.n*")
        for index in range(1, 6):
            matrix = database / "cherry" / f"{index}.m"
            if not existing_nonempty(matrix):
                problems.append(f"missing or empty: {matrix}")
    elif key == "antidefense":
        model_root = database / "defense-finder-models"
        if not any(
            path.is_file() and "ADF" in path.parts
            for path in model_root.rglob("*.xml")
        ):
            problems.append(
                f"missing AntiDefenseFinder ADF XML definitions below: {model_root}"
            )
        for name in ("defense-finder-models", "CasFinder"):
            if not any(path.is_file() and path.stat().st_size for path in (database / name / "profiles").rglob("*.hmm")):
                problems.append(f"missing model HMM profiles: {database / name / 'profiles'}")
    elif key == "iphop":
        for domain in ("bac", "ar"):
            trees = (database / "db_infos").glob(f"gtdbtk.{domain}[0-9]*.decorated.tree")
            if not any(existing_nonempty(path) for path in trees):
                problems.append(f"missing iPHoP {domain} reference tree below {database / 'db_infos'}")
        for relative in ("db/rafah_data", "db/rewish_models"):
            if not any(path.is_file() and path.stat().st_size for path in (database / relative).rglob("*")):
                problems.append(f"missing iPHoP model payload below {database / relative}")
    elif key == "gtdb":
        metadata = database / "metadata" / "metadata.txt"
        if metadata.is_file():
            text = metadata.read_text(encoding="utf-8")
            if "r232" not in text.lower():
                problems.append(f"GTDB metadata does not identify release r232: {metadata}")
    elif key == "dram" and (database / "DRAM_CONFIG.json").is_file():
        problems.extend(validate_dram_config(database / "DRAM_CONFIG.json"))
    return problems


def validate_dram_config(path: Path) -> list[str]:
    """Check the resources used by the default DRAM-v annotate/distill profile."""
    problems = []
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(config, dict):
            raise ValueError("configuration must be a JSON object")
        for section in ("search_databases", "database_descriptions", "dram_sheets"):
            if not isinstance(config.get(section), dict):
                raise ValueError(f"missing configuration section: {section}")
    except (ValueError, OSError) as error:
        return [f"invalid DRAM configuration: {error}"]
    required = {
        "search_databases": ("kofam_hmm", "kofam_ko_list", "pfam", "dbcan", "viral", "peptidase", "vogdb"),
        "database_descriptions": ("pfam_hmm_dat", "dbcan_fam_activities", "vog_annotations"),
        "dram_sheets": ("genome_summary_form", "module_step_form", "etc_module_database", "function_heatmap_form", "amg_database"),
    }
    for section, keys in required.items():
        for key in keys:
            value = config[section].get(key)
            if not value or not isinstance(value, str) or not Path(value).is_absolute() or not existing_nonempty(Path(value)):
                problems.append(f"DRAM {section}.{key} is missing, empty or has an invalid absolute path: {value}")
    description = config.get("description_db")
    if not description or not isinstance(description, str) or not Path(description).is_absolute() or not existing_nonempty(Path(description)):
        problems.append(f"DRAM description_db is missing or invalid: {description}")
    return problems


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate MetaVirome database directories and required files."
    )
    parser.add_argument("database_root", type=Path)
    parser.add_argument("--database-path", type=Path, help="Validate a staged payload; requires exactly one database key.")
    parser.add_argument("--json-report", type=Path, help="Save a machine-readable validation report.")
    parser.add_argument("--check-install-state", action="store_true", help="Also reject failed/running or malformed installer records; untracked imported databases remain allowed.")
    parser.add_argument(
        "databases",
        nargs="*",
        help="Database keys to validate; all are checked when omitted.",
    )
    args = parser.parse_args()
    unknown = set(args.databases) - set(DATABASE_DIRECTORIES)
    if unknown:
        parser.error("Unknown database keys: " + ", ".join(sorted(unknown)))
    if args.database_path and len(args.databases) != 1:
        parser.error("--database-path requires exactly one database key")
    return args


def main() -> int:
    args = parse_arguments()
    root = args.database_root.expanduser().resolve()
    selected = args.databases or list(DATABASE_DIRECTORIES)
    failed = False
    results = []
    for key in selected:
        try:
            problems = validate_database(root, key, args.database_path)
            if args.check_install_state:
                problems.extend(validate_installation_state(root, key))
        except (OSError, ValueError) as error:
            problems = [f"could not inspect database: {error}"]
        database = args.database_path or root / DATABASE_DIRECTORIES[key]
        resources = []
        for name in REQUIRED_PATHS[key]:
            path = database / name
            try:
                resources.append({"name": name, "exists": path.exists(), "bytes": path.stat().st_size if path.is_file() else None})
            except OSError as error:
                resources.append({"name": name, "exists": None, "inspection_error": str(error)})
        versions = {}
        for name in ("version.txt", "database_version", "metadata/metadata.txt", "defense-finder-models/metadata.yml", "CasFinder/metadata.yml", "Tax_db_manifest.json"):
            path = database / name
            try:
                if path.is_file() and path.stat().st_size < 1024 * 1024:
                    versions[name] = path.read_text(encoding="utf-8", errors="replace").strip()
            except OSError as error:
                versions[name] = f"Could not read metadata: {error}"
        results.append({"database": key, "path": str(database), "status": "failed" if problems else "validated", "problems": problems, "resources": resources, "versions": versions})
        if problems:
            failed = True
            print(f"[FAIL] {key} ({DATABASE_DIRECTORIES[key]})")
            for problem in problems:
                print(f"       {problem}")
        else:
            print(f"[ OK ] {key} ({DATABASE_DIRECTORIES[key]})")
    if args.json_report:
        args.json_report.parent.mkdir(parents=True, exist_ok=True)
        args.json_report.write_text(json.dumps({"checked_at": datetime.now(timezone.utc).isoformat(), "validation": "required-files-and-config-paths", "results": results}, indent=2) + "\n", encoding="utf-8")
    print("DATABASE_VALIDATION_STATUS=" + ("FAILED" if failed else "VALIDATED"))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
