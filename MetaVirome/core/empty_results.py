"""Represent valid empty outcomes and preserve stale managed outputs safely."""

from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
from typing import Iterable


class NoViralSequences(RuntimeError):
    """A completed upstream stage legitimately produced no viral sequences."""

    def __init__(self, stage: str, fasta: Path):
        self.stage = stage
        self.fasta = fasta
        super().__init__(f"No viral sequences remain after {stage}: {fasta}")


def stop_if_empty(fasta: Path, stage: str) -> None:
    """Never interpret a missing output or a failed tool as a valid zero hit."""
    if not fasta.is_file():
        raise FileNotFoundError(f"Expected viral FASTA was not produced: {fasta}")
    if fasta.stat().st_size == 0:
        raise NoViralSequences(stage, fasta)


def archive_managed_outputs(
    root: Path, paths: Iterable[Path], *, protected: Iterable[Path] = ()
) -> dict:
    """Move only explicitly enumerated outputs into a recoverable local archive.

    Validate the complete move plan before moving anything. A symlink itself
    may be archived, but no symlinked parent may redirect a move outside root.
    Caller inputs, databases and environments must never be moved.
    """
    root = root.resolve()
    protected = tuple(reference for path in protected for reference in (
        path.parent.resolve() / path.name, path.resolve()))
    candidates = set()
    for path in paths:
        if not (path.exists() or path.is_symlink()):
            continue
        target = path.parent.resolve() / path.name
        if target == root or not target.is_relative_to(root):
            raise ValueError(f"Refusing to archive outside the output root: {path}")
        if target.is_relative_to(root / "previous_results"):
            raise ValueError(f"Refusing to re-archive the recovery directory: {path}")
        if any(item == target or item.is_relative_to(target)
               or item == target.resolve() or item.is_relative_to(target.resolve())
               or (item.is_dir() and target.resolve().is_relative_to(item))
               for item in protected):
            raise ValueError(f"Refusing to archive a protected input or resource: {path}")
        candidates.add(target)
    selected = []
    for target in sorted(candidates, key=lambda item: (len(item.parts), str(item))):
        if not any(target.is_relative_to(parent) for parent in selected):
            selected.append(target)
    if not selected:
        return {"archive_dir": None, "paths": []}
    archive_parent = root / "previous_results"
    if archive_parent.is_symlink():
        raise ValueError(f"Refusing a symlinked archive directory: {archive_parent}")
    archive_parent.mkdir(parents=True, exist_ok=True)
    archive = Path(tempfile.mkdtemp(prefix="no-viruses-", dir=str(archive_parent)))
    record = {
        "reason": "Superseded outputs are not results of the current empty run.",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "archive_dir": str(archive),
        "paths": [{"source": str(item), "archived": str(archive / item.relative_to(root)),
                   "status": "planned"} for item in selected],
    }
    manifest = archive / "archive_manifest.json"

    def save():
        temporary = manifest.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        temporary.replace(manifest)

    save()
    for item in record["paths"]:
        source, target = Path(item["source"]), Path(item["archived"])
        target.parent.mkdir(parents=True, exist_ok=True)
        source.rename(target)
        item["status"] = "archived"
        save()
    return record
