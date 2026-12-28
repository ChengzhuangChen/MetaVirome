#!/usr/bin/env python3
"""Check one environment from inside its Python interpreter (Python >= 3.6)."""

import argparse
from datetime import datetime
import importlib
import json
from pathlib import Path
import shutil
import subprocess
import sys


REQUIREMENTS = {
    "MetaVirome": ((), ("click", "pandas", "numpy", "Bio", "joblib", "sklearn")),
    "Virome-qc_assembly": (("fastp", "megahit", "metaspades.py"), ()),
    "Virome-VIBRANT": (("VIBRANT_run.py", "hmmsearch", "prodigal"), ("numpy", "pandas", "sklearn")),
    "Virome-VirSorter2": (("virsorter",), ("numpy", "sklearn")),
    "Virome-geNomad": (("genomad", "mmseqs", "aragorn"), ("genomad",)),
    "Virome-CheckV": (("checkv", "diamond", "hmmsearch"), ("checkv",)),
    "Virome-mmseq2": (("mmseqs",), ()),
    "Virome-Tax": (("diamond", "hmmsearch", "hmmpress"), ()),
    "Virome-vContact2": (("vcontact2", "diamond", "blastp", "makeblastdb", "mcl", "mcxload", "mcxdump", "java"), ()),
    "Virome-DeePhage": ((), ("numpy", "h5py", "tensorflow", "keras")),
    "Virome-phabox2": (("phabox2", "diamond", "blastn", "mcl", "mafft"), ("torch", "transformers")),
    "Virome-mapping": (("bowtie2", "bowtie2-build", "samtools", "coverm"), ()),
    "Virome-vRhyme": (("vRhyme", "mmseqs", "samtools", "prodigal"), ("sklearn",)),
    "Virome-metapop": (("metapop", "samtools", "bcftools", "prodigal", "Rscript"), ()),
    "Virome-dramv": (("DRAM-v.py", "DRAM-setup.py", "mmseqs", "hmmsearch"), ("mag_annotator",)),
    "Virome-antidefense": (("defense-finder", "hmmsearch"), ("pyrodigal", "pyhmmer")),
    "Virome-host_prediction": (("iphop", "blastn", "diamond"), ("tensorflow", "tensorflow_decision_forests")),
    "Virome-cherry": (("phabox2", "diamond", "blastn", "mcl", "mafft", "java"), ("torch", "transformers")),
    "Virome-gtdb-tk": (("gtdbtk", "hmmsearch", "FastTree", "pplacer"), ("gtdbtk",)),
}


WRAPPER_SCRIPTS = {
    "Virome-qc_assembly": ("scripts/publish_assembly.py",),
    "Virome-VIBRANT": ("scripts/run_vibrant.py",),
    "Virome-VirSorter2": ("scripts/run_virsorter2.py",),
    "Virome-geNomad": ("scripts/run_genomad.py", "scripts/run_genomad_taxonomy.py"),
    "Virome-mmseq2": ("scripts/run_mmseqs_votu_cluster.py",),
    "Virome-Tax": ("scripts/run_taxonomy_evidence_search.py", "scripts/integrate_taxonomy_evidence.py"),
    "Virome-vContact2": ("scripts/run_vcontact_taxonomy.py",),
    "Virome-DeePhage": ("lifestyle_prediction/deephage.py", "scripts/normalize_lifestyle_predictions.py"),
    "Virome-phabox2": ("scripts/run_phatyp.py",),
    "Virome-mapping": ("scripts/build_bowtie2_index.py", "scripts/run_bowtie2_sample.py", "scripts/run_coverm_contig.py"),
    "Virome-vRhyme": ("scripts/run_vrhyme.py", "scripts/finalize_vrhyme_outputs.py"),
    "Virome-metapop": ("scripts/prepare_metapop_inputs.py", "scripts/run_metapop.py"),
    "Virome-dramv": ("scripts/run_dramv.py",),
    "Virome-antidefense": ("scripts/prepare_antidefense_input.py", "scripts/summarize_antidefense.py"),
    "Virome-host_prediction": ("scripts/run_iphop.py",),
    "Virome-cherry": ("scripts/run_host_prediction.py",),
    "Virome-gtdb-tk": ("scripts/run_gtdbtk_denovo.py",),
    "Virome-CheckV": ("scripts/run_checkv.py", "scripts/curate_checkv_regions.py"),
}


def inspect_environment(name, prefix, wrapper_root=None):
    lexical_prefix = prefix.absolute()
    prefix = prefix.resolve()
    problems, programs, modules = [], {}, {}
    if Path(sys.prefix).resolve() != prefix:
        problems.append("Wrong Python interpreter: expected {}, got {}".format(prefix, sys.prefix))
    if not (prefix / "conda-meta").is_dir():
        problems.append("Conda metadata is missing: {}".format(prefix))
    for name_of_program in REQUIREMENTS[name][0]:
        executable = shutil.which(name_of_program)
        programs[name_of_program] = executable
        # Keep lexical prefix checking: Conda-managed executables may be symlinks.
        if not executable or not any(root in Path(executable).absolute().parents for root in (prefix, lexical_prefix)):
            problems.append("Program is unavailable inside the selected environment: {}".format(name_of_program))
    for module_name in REQUIREMENTS[name][1]:
        try:
            module = importlib.import_module(module_name)
            modules[module_name] = str(getattr(module, "__version__", "imported"))
        except Exception as error:
            problems.append("Cannot import {}: {}".format(module_name, error))
    if name == "Virome-vContact2":
        jar = prefix / "bin" / "cluster_one-1.0.jar"
        if not jar.is_file() or not jar.stat().st_size:
            problems.append("ClusterONE JAR is missing: {}".format(jar))
    wrappers = {}
    if wrapper_root is not None:
        for relative in WRAPPER_SCRIPTS.get(name, ()):
            path = wrapper_root / relative
            if not path.is_file():
                problems.append("Missing MetaVirome wrapper: {}".format(path))
                continue
            try:
                checked = subprocess.run(
                    [sys.executable, str(path), "--help"], stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, universal_newlines=True, timeout=120,
                )
                wrappers[relative] = {"return_code": checked.returncode}
                if checked.returncode:
                    problems.append("Wrapper startup failed: {}\n{}".format(path, checked.stdout[-4000:]))
            except (OSError, subprocess.TimeoutExpired) as error:
                problems.append("Cannot check wrapper {}: {}".format(path, error))
    return {
        "environment": name, "prefix": str(prefix), "python": sys.version,
        "checked_at": datetime.utcnow().isoformat() + "Z",
        "status": "failed" if problems else "validated",
        "programs": programs, "modules": modules, "wrappers": wrappers, "problems": problems,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=sorted(REQUIREMENTS))
    parser.add_argument("prefix", type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--wrapper-root", type=Path, help="MetaVirome Python package directory for interpreter-specific startup checks")
    args = parser.parse_args()
    report = inspect_environment(args.name, args.prefix, args.wrapper_root)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.report.with_suffix(".tmp")
        temporary.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        temporary.replace(args.report)
    print(json.dumps(report, indent=2))
    return 1 if report["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
