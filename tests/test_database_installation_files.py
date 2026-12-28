from pathlib import Path

from MetaVirome.config import DATABASE_SUBDIRECTORIES


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATABASE_SCRIPT_ROOT = PROJECT_ROOT / "databases"


def test_database_directory_names_match_runtime_configuration():
    expected = {
        "VIBRANT_db",
        "VirSorter2_db",
        "geNomad_db",
        "checkv_db",
        "Tax_db",
        "vConTACT3_db",
        "phabox2_db",
        "GTDB_R232_db",
        "iPHoP_db",
        "cherry_db",
        "antidefense-finder_db",
        "dram_db",
    }
    assert set(DATABASE_SUBDIRECTORIES.values()) == expected

    installer = (DATABASE_SCRIPT_ROOT / "install_databases.sh").read_text(
        encoding="utf-8"
    )
    verifier = (DATABASE_SCRIPT_ROOT / "verify_databases.py").read_text(
        encoding="utf-8"
    )
    for directory in expected:
        assert directory in installer
        assert directory in verifier


def test_database_installer_pins_critical_versions_and_sources():
    installer = (DATABASE_SCRIPT_ROOT / "install_databases.sh").read_text(
        encoding="utf-8"
    )
    assert "phabox_db_v2_2.zip" in installer
    assert "iPHoP_db_Jun25_rw.tar.gz" in installer
    assert "gtdbtk_r232_data.tar.gz" in installer
    assert "25a59e0352b1fd150c589f56559767d4" in installer
    assert "DRAM_CONFIG.json" in installer
    assert '${METAVIROME_TAX_DB_URL}.sha256' in installer
    assert "defense-finder update --models-dir" in installer


def test_antidefense_validator_checks_model_packages_and_adf_definitions():
    verifier = (DATABASE_SCRIPT_ROOT / "verify_databases.py").read_text(
        encoding="utf-8"
    )
    assert '"defense-finder-models/metadata.yml"' in verifier
    assert '"CasFinder/metadata.yml"' in verifier
    assert 'model_root.rglob("*.xml")' in verifier


def test_iphop_validator_checks_official_database_payload():
    verifier = (DATABASE_SCRIPT_ROOT / "verify_databases.py").read_text(
        encoding="utf-8"
    )
    assert "db_infos/Translate_genus_to_full_taxo.tsv" in verifier
    assert "rafah_data" in verifier
    assert "rewish_models" in verifier


def test_local_database_payload_is_gitignored():
    ignore = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "/database/" in ignore
    assert "/databases/" not in ignore
