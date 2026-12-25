#!/usr/bin/env python3
"""Validate the external runtime used by the AntiDefenseFinder workflow."""

from __future__ import annotations

import argparse
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import shutil
import subprocess
from typing import Iterable, Optional


REQUIRED_OPTIONS = (
    "--antidefensefinder-only",
    "--models-dir",
    "--db-type",
    "--workers",
    "--coverage",
    "--preserve-raw",
    "--skip-model-version-check",
    "--no-cut-ga",
    "--log-level",
    "--index-dir",
    "--out-dir",
)


def package_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "not-installed"


def validate_runtime(output: Path) -> dict:
    executables = {}
    for name in ("defense-finder", "hmmsearch", "python"):
        path = shutil.which(name)
        if path is None:
            raise FileNotFoundError(f"Required executable is not available in PATH: {name}")
        executables[name] = path

    result = subprocess.run(
        [executables["defense-finder"], "run", "--help"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            "defense-finder run --help failed with return code "
            f"{result.returncode}:\n{result.stdout}"
        )
    missing = [option for option in REQUIRED_OPTIONS if option not in result.stdout]
    if missing:
        raise RuntimeError(
            "The installed DefenseFinder does not support required options: "
            + ", ".join(missing)
        )

    packages = {
        "mdmparis-defense-finder": package_version("mdmparis-defense-finder"),
        "macsyfinder": package_version("macsyfinder"),
        "pyrodigal": package_version("pyrodigal"),
        "pyhmmer": package_version("pyhmmer"),
    }
    not_installed = [name for name, value in packages.items() if value == "not-installed"]
    if not_installed:
        raise RuntimeError(
            "Required Python packages are missing: " + ", ".join(not_installed)
        )
    report = {
        "status": "compatible",
        "executables": executables,
        "packages": packages,
        "validated_options": list(REQUIRED_OPTIONS),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    temporary.replace(output)
    return report


def parse_arguments(argv: Optional[Iterable[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate DefenseFinder/AntiDefenseFinder runtime compatibility."
    )
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args(argv)


def main(argv: Optional[Iterable[str]] = None) -> int:
    args = parse_arguments(argv)
    report = validate_runtime(args.output)
    for name, value in report["packages"].items():
        print(f"{name}={value}")
    print("AntiDefenseFinder runtime compatibility: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
