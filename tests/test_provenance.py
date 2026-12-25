from pathlib import Path

from MetaVirome.core.provenance import (
    conda_environment_fingerprint,
    directory_fingerprint,
    file_fingerprint,
    provenance_record,
)


def test_database_inventory_detects_resource_changes(tmp_path):
    database = tmp_path / "database"
    database.mkdir()
    marker = database / "version.txt"
    marker.write_text("v1\n", encoding="utf-8")
    before = directory_fingerprint(database)

    marker.write_text("version-two\n", encoding="utf-8")
    after = directory_fingerprint(database)

    assert before["inventory_sha256"] != after["inventory_sha256"]


def test_conda_package_record_detects_software_upgrade(tmp_path):
    environment = tmp_path / "env"
    metadata = environment / "conda-meta"
    metadata.mkdir(parents=True)
    package = metadata / "tool-1.0-0.json"
    package.write_text('{"name":"tool","version":"1.0"}\n', encoding="utf-8")
    before = conda_environment_fingerprint(environment)

    package.write_text('{"name":"tool","version":"2.0"}\n', encoding="utf-8")
    after = conda_environment_fingerprint(environment)

    assert before["conda_meta"]["inventory_sha256"] != after["conda_meta"]["inventory_sha256"]


def test_model_files_use_content_sha256(tmp_path):
    model = tmp_path / "model.h5"
    model.write_bytes(b"model-one")
    before = file_fingerprint(model)
    model.write_bytes(b"model-two")
    after = file_fingerprint(model)

    assert before["sha256"] != after["sha256"]
    record = provenance_record(model_files={"model": model})
    assert record["model_files"]["model"]["sha256"] == after["sha256"]
    assert record["metavirome_version"]
