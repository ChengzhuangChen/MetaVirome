from pathlib import Path
import re

from MetaVirome.config import (
    CORE_ENVIRONMENT,
    GTDB_ENVIRONMENT,
    MODULE_ENVIRONMENTS,
)


ENVIRONMENT_ROOT = Path(__file__).resolve().parents[1] / "environments"


def expected_environment_names():
    names = {CORE_ENVIRONMENT, GTDB_ENVIRONMENT}
    for environments in MODULE_ENVIRONMENTS.values():
        names.update(environments)
    return names


def yaml_environment_name(text: str) -> str:
    match = re.search(r"(?m)^name:\s*([^\s#]+)\s*$", text)
    assert match is not None
    return match.group(1)


def test_all_runtime_environments_have_matching_yaml_files():
    files = sorted(ENVIRONMENT_ROOT.glob("*.yml"))
    assert {path.stem for path in files} == expected_environment_names()
    assert len(files) == 19

    for path in files:
        text = path.read_text(encoding="utf-8")
        assert yaml_environment_name(text) == path.stem
        assert re.search(r"(?m)^channels:\s*$", text)
        assert re.search(r"(?m)^dependencies:\s*$", text)
        assert "/storage/" not in text
        assert not re.search(r"(?m)^prefix:\s*", text)
        assert not re.search(r"(?m)^variables:\s*$", text)
        assert "\t" not in text


def test_gtdbtk_uses_the_requested_complete_272_export():
    text = (ENVIRONMENT_ROOT / "Virome-GTDB-Tk.yml").read_text(encoding="utf-8")
    assert "miniforge__gtdbtk-2.7.2.yml" in text
    assert re.search(r"(?m)^\s*- gtdbtk=2\.7\.2(?:=|\s*$)", text)
    assert "gtdbtk=2.6.1" not in text
    assert "GTDBTK_DATA_PATH" not in text


def test_qc_assembly_combines_working_assembly_and_fastp_packages():
    text = (ENVIRONMENT_ROOT / "Virome-qc_assembly.yml").read_text(encoding="utf-8")
    for package in ("fastp=1.0.1", "megahit=1.2.9", "spades=4.2.0", "quast=5.3.0"):
        assert package in text


def test_specialized_environment_entry_points_are_present():
    required = {
        "Virome-VIBRANT.yml": "vibrant=",
        "Virome-VirSorter2.yml": "virsorter=",
        "Virome-geNomad.yml": "genomad=",
        "Virome-CheckV.yml": "checkv=",
        "Virome-MMseqs2.yml": "mmseqs2=",
        "Virome-vConTACT3.yml": "vcontact3=",
        "Virome-mapping.yml": "coverm=",
        "Virome-vRhyme.yml": "vrhyme=",
        "Virome-MetaPop.yml": "metapop==",
        "Virome-DRAM-v.yml": "DRAM-bio==1.5.0",
        "Virome-AntiDefenseFinder.yml": "mdmparis-defense-finder==3.0.0",
        "Virome-iPHoP.yml": "iphop=",
        "Virome-CHERRY.yml": "phabox2==",
    }
    for filename, token in required.items():
        text = (ENVIRONMENT_ROOT / filename).read_text(encoding="utf-8")
        assert token in text
