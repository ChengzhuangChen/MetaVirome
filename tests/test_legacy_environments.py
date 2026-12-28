"""Exercise the Linux installer with a stub solver and the shipped YAML files."""

from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys

import pytest


ENV = Path(__file__).resolve().parents[1] / "environments"
pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux Bash installer")


@pytest.fixture
def install(tmp_path, monkeypatch):
    solver = tmp_path / "mamba"
    solver.write_text("""#!/usr/bin/env bash
set -eu
echo "$1" >> "$TRACE"
if [[ $1 == run ]]; then exit 0; fi
[[ $1 == env && $2 == create && $3 == --prefix && $5 == --file && -f $6 ]]
if [[ $6 == *.compat.yml && $MODE != repeat ]]; then exit 0; fi
if [[ $MODE == partial ]]; then mkdir "$4"; fi
if [[ -n $ERROR ]]; then echo "$ERROR" >&2; exit 17; fi
""")
    solver.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    trace = tmp_path / "calls"
    monkeypatch.setenv("TRACE", str(trace))

    def run(name, error="", mode=""):
        monkeypatch.setenv("ERROR", error)
        monkeypatch.setenv("MODE", mode)
        monkeypatch.setenv("METAVIROME_STRICT_BUILDS", "1" if mode == "strict" else "0")
        result = subprocess.run(
            ["bash", str(ENV / "install_environments.sh"), str(tmp_path), name],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=15,
        )
        return result, trace.read_text().splitlines()

    return run


@pytest.mark.parametrize("name,error", [
    ("Virome-DeePhage", "PackagesNotFoundError"),
    ("Virome-MetaPop", "LibMambaUnsatisfiableError"),
    ("Virome-VIBRANT", "critical libmamba Could not solve for environment specs"),
])
def test_same_versions_on_retry(install, tmp_path, name, error):
    original = ENV / (name + ".yml")
    digest = sha256(original.read_bytes()).hexdigest()
    result, calls = install(name, error)
    assert result.returncode == 0, result.stdout
    assert calls == ["env", "env", "run"]
    state = tmp_path / ".install"
    assert (state / (name + ".yaml.sha256")).read_text().strip() == digest
    resolved = state / (name + ".resolved.yml")
    before = (resolved if resolved.exists() else original).read_text().splitlines()
    after = (state / (name + ".compat.yml")).read_text().splitlines()
    assert before != after and len(before) == len(after)
    assert not any("mirrors.tuna" in line for line in after)
    for old, new in zip(before, after):
        if old != new:
            assert old.startswith("  - ") and "==" not in old
            package, version, build = old.split("=")
            assert new == f"{package}=={version}"
            assert not any(tag in build for tag in ("blas", "mkl", "gnu", "cp37m"))


@pytest.mark.parametrize("error,mode", [
    ("CondaHTTPError", ""), ("No space left on device", ""), ("Pip failed", ""),
    ("PackagesNotFoundError", "partial"), ("UnsatisfiableError", "strict"),
    ("PackagesNotFoundError", "other"),
])
def test_no_retry(install, tmp_path, error, mode):
    name = "Virome-vConTACT3" if mode == "other" else "Virome-DeePhage"
    result, calls = install(name, error, mode)
    assert result.returncode == 17 and error in result.stdout
    assert calls == ["env"]
    assert not list((tmp_path / ".install").glob("*.compat.yml"))
    if mode == "partial":
        assert (tmp_path / name).is_dir()


def test_retry_limit(install, tmp_path):
    result, calls = install("Virome-VIBRANT", "UnsatisfiableError", "repeat")
    assert result.returncode == 17
    assert calls == ["env", "env"]
    assert not list((tmp_path / ".install").glob("*.sha256"))


def test_original_builds_succeed(install):
    result, calls = install("Virome-MetaPop")
    assert result.returncode == 0, result.stdout
    assert calls == ["env", "run"]
