#!/usr/bin/env python3
"""Preview selected database targets without creating directories or downloading."""

import argparse
import os
from pathlib import Path
import shlex

from verify_databases import DATABASE_DIRECTORIES


INSTALL_ENVIRONMENTS = {
    "vibrant": "Virome-VIBRANT", "virsorter2": "Virome-VirSorter2",
    "genomad": "Virome-geNomad", "checkv": "Virome-CheckV", "tax": "Virome-Tax",
    "vcontact3": "Virome-vConTACT3",
    "antidefense": "Virome-AntiDefenseFinder", "dram": "Virome-DRAM-v",
}

SETUP_PROGRAMS = {
    "vibrant": ("download-db.sh", "python"),
    "virsorter2": ("virsorter", "python"),
    "genomad": ("genomad", "python"),
    "checkv": ("checkv", "python"),
    "tax": ("python", "diamond", "hmmpress"),
    "vcontact3": ("vcontact3",),
    "antidefense": ("defense-finder", "python"),
    "dram": ("DRAM-setup.py", "python", "mmseqs", "hmmpress"),
}


def setup_environment(key):
    if key == "tax" and any(os.environ.get(name) for name in ("METAVIROME_TAX_DB_SOURCE", "METAVIROME_TAX_DB_ARCHIVE", "METAVIROME_TAX_DB_URL")):
        return None
    return INSTALL_ENVIRONMENTS.get(key)


def inspect_setup_environments(root, keys):
    """Check all setup entry points without executing external analysis tools."""
    problems = []
    for key in keys:
        name = setup_environment(key)
        if not name:
            continue
        prefix = root / name
        if not (prefix / "conda-meta").is_dir():
            problems.append(f"{key}: missing Conda environment: {prefix}")
            continue
        for program in SETUP_PROGRAMS[key]:
            executable = prefix / "bin" / program
            if not executable.is_file() or not os.access(executable, os.X_OK):
                problems.append(f"{key}: missing or non-executable setup program: {executable}")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database_root", type=Path)
    parser.add_argument("environment_root", type=Path)
    parser.add_argument("databases", nargs="+", choices=sorted(DATABASE_DIRECTORIES))
    parser.add_argument("--check-environments", action="store_true", help="Check setup environments before downloading; no tools are executed.")
    parser.add_argument("--profile", choices=("all", "main-run"), default="all", help="Installation scope used in an environment-repair hint.")
    parser.add_argument("--with-mags", action="store_true", help="Preserve the MAG selection in an environment-repair hint.")
    args = parser.parse_args()
    root, environments = args.database_root.resolve(), args.environment_root.resolve()
    if args.check_environments:
        problems = inspect_setup_environments(environments, args.databases)
        for problem in problems:
            print(f"[PREFLIGHT_FAIL] {problem}")
        if problems:
            print("Create or repair the missing environments before retrying. Use the same installation profile:")
            options = f" --profile {args.profile}"
            if args.with_mags:
                options += " --with-mags"
            print(f"  MetaVirome set_up_env --conda_env_dir {shlex.quote(str(environments))}{options}")
            return 1
        print("[PREFLIGHT_OK] All selected database setup entry points are available.")
        return 0
    print("DATABASE_INSTALL_PLAN (preview only; no files will be changed)")
    print(f"Database root: {root}\nEnvironment root: {environments}\nDownload cache: {root / '.downloads'}")
    for key in args.databases:
        target = root / DATABASE_DIRECTORIES[key]
        environment = setup_environment(key)
        availability = "exists; must validate before reuse" if target.exists() or target.is_symlink() else "new installation"
        print(f"\n[{key}] {target} ({availability})")
        if environment:
            prefix = environments / environment
            status = "present" if (prefix / "conda-meta").is_dir() else "missing; create before installation"
            print(f"  Setup environment: {prefix} ({status})")
        else:
            print("  Setup environment: no module environment needed (download/import only)")
        if key in ("virsorter2", "dram"):
            print("  Recovery: builds at the final path; retain/move an incomplete target before rebuilding")
        if key in ("phabox2", "cherry"):
            print("  Storage: reuse a validated counterpart through a relative symbolic link when available")
    print("\nNo space has been reserved. Check docs/INSTALL.md for estimates and memory requirements.")


if __name__ == "__main__":
    raise SystemExit(main())
