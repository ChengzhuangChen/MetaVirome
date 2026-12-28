"""Safely execute external commands in dedicated Conda environments."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import traceback
from typing import Dict, List, Mapping, Optional, Tuple


class CommandExecutionError(RuntimeError):
    """Raised when an external command or its output validation fails."""


@dataclass(frozen=True)
class CommandSpec:
    """Auditable definition of an external command.

    Large outputs can opt into metadata fingerprints to avoid rereading an
    entire file during resume checks. Content hashing remains the safe default.
    """

    name: str
    environment: Path
    argv: Tuple[str, ...]
    work_dir: Path
    log_file: Path
    expected_outputs: Tuple[Path, ...] = field(default_factory=tuple)
    extra_environment: Mapping[str, str] = field(default_factory=dict)
    hash_expected_output_contents: bool = True

    def conda_argv(self, conda_executable: str = "conda") -> Tuple[str, ...]:
        return (
            conda_executable,
            "run",
            "--no-capture-output",
            "--prefix",
            str(self.environment),
            *self.argv,
        )

    def display_command(self, conda_executable: str = "conda") -> str:
        return shlex.join(self.conda_argv(conda_executable))


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _stable_output_fingerprint(
    item: Mapping[str, object], *, hash_contents: bool
) -> Dict[str, object]:
    keys = ["path", "exists", "kind", "size_bytes"]
    keys.append("sha256" if hash_contents else "modified_time_ns")
    return {key: item[key] for key in keys if key in item}


def completed_step_outputs_are_valid(spec: CommandSpec) -> bool:
    """Verify a completed step record and the current output fingerprints."""
    manifest_file = spec.log_file.with_suffix(spec.log_file.suffix + ".json")
    if not manifest_file.is_file():
        return False
    try:
        record = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(record, dict) or record.get("status") != "completed":
        return False
    if any(not path.exists() for path in spec.expected_outputs):
        return False
    if record.get("expected_outputs") != [str(path) for path in spec.expected_outputs]:
        return False
    if (
        record.get("hash_expected_output_contents", True)
        != spec.hash_expected_output_contents
    ):
        return False
    saved_details = record.get("output_validation")
    if not isinstance(saved_details, list) or len(saved_details) != len(spec.expected_outputs):
        return False
    if not all(isinstance(item, dict) for item in saved_details):
        return False
    try:
        current_details = CondaExecutor._output_details(
            spec.expected_outputs,
            hash_contents=spec.hash_expected_output_contents,
        )
    except OSError:
        return False
    saved = [
        _stable_output_fingerprint(
            item, hash_contents=spec.hash_expected_output_contents
        )
        for item in saved_details
    ]
    current = [
        _stable_output_fingerprint(
            item, hash_contents=spec.hash_expected_output_contents
        )
        for item in current_details
    ]
    required_field = (
        "sha256" if spec.hash_expected_output_contents else "modified_time_ns"
    )
    if any(item.get("kind") == "file" and required_field not in item for item in saved):
        return False
    return saved == current


class CondaExecutor:
    """Execute tools with ``conda run --prefix`` without interactive activation."""

    def __init__(self, conda_executable: str = "conda"):
        self.conda_executable = conda_executable

    def validate(self, spec: CommandSpec) -> None:
        if not spec.environment.is_dir():
            raise FileNotFoundError(
                f"Conda environment does not exist: {spec.environment}"
            )
        if not spec.work_dir.is_dir():
            raise FileNotFoundError(f"Working directory does not exist: {spec.work_dir}")

    def run(self, spec: CommandSpec, dry_run: bool = False) -> subprocess.CompletedProcess:
        """Execute a command and write stdout and stderr to one step log."""
        command = spec.conda_argv(self.conda_executable)
        if dry_run:
            return subprocess.CompletedProcess(command, 0)

        self.validate(spec)
        spec.log_file.parent.mkdir(parents=True, exist_ok=True)
        manifest_file = spec.log_file.with_suffix(spec.log_file.suffix + ".json")
        started_at = datetime.now(timezone.utc)
        manifest: Dict[str, object] = {
            "name": spec.name,
            "command": list(command),
            "display_command": spec.display_command(self.conda_executable),
            "environment": str(spec.environment),
            "work_dir": str(spec.work_dir),
            "log_file": str(spec.log_file),
            "expected_outputs": [str(path) for path in spec.expected_outputs],
            "hash_expected_output_contents": spec.hash_expected_output_contents,
            "started_at": started_at.isoformat(),
            "status": "running",
        }
        self._write_manifest(manifest_file, manifest)
        host_platform = (
            " ".join(os.uname())
            if hasattr(os, "uname")
            else sys.platform
        )
        self._append_log(
            spec.log_file,
            "\n".join(
                (
                    "=" * 88,
                    f"[{started_at.isoformat()}] STEP START",
                    f"Name: {spec.name}",
                    f"Host platform: {host_platform}",
                    f"Executor Python: {sys.version.splitlines()[0]}",
                    f"Conda executable: {self.conda_executable}",
                    f"Conda environment: {spec.environment}",
                    f"Working directory: {spec.work_dir}",
                    f"Command: {manifest['display_command']}",
                    "Expected outputs:",
                    *(
                        f"  - {path}"
                        for path in spec.expected_outputs
                    ),
                    "External command output follows:",
                    "-" * 88,
                )
            ),
        )

        process_environment: Optional[Dict[str, str]] = None
        if spec.extra_environment:
            process_environment = dict(os.environ)
            process_environment.update(spec.extra_environment)

        try:
            with spec.log_file.open("a", encoding="utf-8") as log_handle:
                log_handle.flush()
                result = subprocess.run(
                    command,
                    cwd=spec.work_dir,
                    env=process_environment,
                    stdout=log_handle,
                    stderr=subprocess.STDOUT,
                    text=True,
                    check=False,
                )
        except Exception as error:
            finished_at = datetime.now(timezone.utc)
            duration_seconds = (finished_at - started_at).total_seconds()
            manifest.update(
                {
                    "finished_at": finished_at.isoformat(),
                    "duration_seconds": duration_seconds,
                    "status": "failed",
                    "error": str(error),
                }
            )
            self._write_manifest(manifest_file, manifest)
            self._append_log(
                spec.log_file,
                "\n".join(
                    (
                        "-" * 88,
                        f"[{finished_at.isoformat()}] STEP FAILED BEFORE COMPLETION",
                        f"Duration seconds: {duration_seconds:.3f}",
                        f"Exception type: {type(error).__name__}",
                        f"Exception message: {error}",
                        "Python traceback:",
                        traceback.format_exc().rstrip(),
                        "=" * 88,
                    )
                ),
            )
            raise

        finished_at = datetime.now(timezone.utc)
        duration_seconds = (finished_at - started_at).total_seconds()
        if result.returncode != 0:
            manifest.update(
                {
                    "finished_at": finished_at.isoformat(),
                    "duration_seconds": duration_seconds,
                    "return_code": result.returncode,
                    "status": "failed",
                }
            )
            self._write_manifest(manifest_file, manifest)
            self._append_log(
                spec.log_file,
                "\n".join(
                    (
                        "-" * 88,
                        f"[{finished_at.isoformat()}] STEP FAILED",
                        f"Duration seconds: {duration_seconds:.3f}",
                        f"Return code: {result.returncode}",
                        "Diagnosis: the external command returned a non-zero exit code.",
                        "Review the external command output above for the first error.",
                        "=" * 88,
                    )
                ),
            )
            raise CommandExecutionError(
                f"{spec.name} failed with exit code {result.returncode}; "
                f"see log: {spec.log_file}"
            )

        missing_outputs = [
            path for path in spec.expected_outputs if not path.exists()
        ]
        if missing_outputs:
            missing_text = ", ".join(str(path) for path in missing_outputs)
            output_details = self._output_details(
                spec.expected_outputs,
                hash_contents=spec.hash_expected_output_contents,
            )
            manifest.update(
                {
                    "finished_at": finished_at.isoformat(),
                    "duration_seconds": duration_seconds,
                    "return_code": result.returncode,
                    "status": "failed",
                    "missing_outputs": [str(path) for path in missing_outputs],
                    "output_validation": output_details,
                }
            )
            self._write_manifest(manifest_file, manifest)
            self._append_log(
                spec.log_file,
                "\n".join(
                    (
                        "-" * 88,
                        f"[{finished_at.isoformat()}] STEP FAILED OUTPUT VALIDATION",
                        f"Duration seconds: {duration_seconds:.3f}",
                        f"Return code: {result.returncode}",
                        "Missing expected outputs:",
                        *(f"  - {path}" for path in missing_outputs),
                        "Output validation details:",
                        *self._format_output_details(output_details),
                        "Diagnosis: the command exited successfully but did not create all required outputs.",
                        "Review the external command output above and confirm software/database compatibility.",
                        "=" * 88,
                    )
                ),
            )
            raise CommandExecutionError(
                f"{spec.name} finished but expected output is missing: {missing_text}"
            )

        output_details = self._output_details(
            spec.expected_outputs,
            hash_contents=spec.hash_expected_output_contents,
        )
        invalid_outputs = [item for item in output_details
                           if not item.get("exists") or item.get("stat_error")
                           or item.get("sha256_error")]
        if invalid_outputs:
            manifest.update(
                finished_at=finished_at.isoformat(), duration_seconds=duration_seconds,
                return_code=result.returncode, status="failed",
                output_validation=output_details,
                error="Expected output could not be read or fingerprinted",
            )
            self._write_manifest(manifest_file, manifest)
            self._append_log(spec.log_file, "\n".join((
                "STEP FAILED OUTPUT VALIDATION: an output disappeared or could not be inspected.",
                *self._format_output_details(invalid_outputs),
            )))
            raise CommandExecutionError(f"{spec.name} output validation failed; see log: {spec.log_file}")
        manifest.update(
            {
                "finished_at": finished_at.isoformat(),
                "duration_seconds": duration_seconds,
                "return_code": result.returncode,
                "status": "completed",
                "output_validation": output_details,
            }
        )
        self._write_manifest(manifest_file, manifest)
        self._append_log(
            spec.log_file,
            "\n".join(
                (
                    "-" * 88,
                    f"[{finished_at.isoformat()}] STEP COMPLETED",
                    f"Duration seconds: {duration_seconds:.3f}",
                    f"Return code: {result.returncode}",
                    "Validated outputs:",
                    *self._format_output_details(output_details),
                    "=" * 88,
                )
            ),
        )
        return result

    @staticmethod
    def _append_log(path: Path, message: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(message.rstrip() + "\n")

    @staticmethod
    def _output_details(
        paths: Tuple[Path, ...], *, hash_contents: bool = True
    ) -> List[Dict[str, object]]:
        details: List[Dict[str, object]] = []
        for path in paths:
            item: Dict[str, object] = {
                "path": str(path),
                "exists": path.exists(),
            }
            if path.exists():
                item["kind"] = "directory" if path.is_dir() else "file"
                if path.is_file():
                    try:
                        stat = path.stat()
                    except OSError as error:
                        item["stat_error"] = str(error)
                    else:
                        item["size_bytes"] = stat.st_size
                        item["modified_time_ns"] = stat.st_mtime_ns
                        if hash_contents:
                            try:
                                item["sha256"] = _file_sha256(path)
                            except OSError as error:
                                item["sha256_error"] = str(error)
            details.append(item)
        return details

    @staticmethod
    def _format_output_details(details: List[Dict[str, object]]) -> Tuple[str, ...]:
        lines = []
        for item in details:
            line = f"  - {item['path']}: exists={item['exists']}"
            if "kind" in item:
                line += f", kind={item['kind']}"
            if "size_bytes" in item:
                line += f", size_bytes={item['size_bytes']}"
            if "sha256" in item:
                line += f", sha256={item['sha256']}"
            if "stat_error" in item:
                line += f", stat_error={item['stat_error']}"
            if "sha256_error" in item:
                line += f", sha256_error={item['sha256_error']}"
            lines.append(line)
        return tuple(lines)

    @staticmethod
    def _write_manifest(path: Path, content: Mapping[str, object]) -> None:
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(content, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(path)
