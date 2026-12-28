"""Write workflow records safely and guard managed output cleanup."""

from dataclasses import fields, is_dataclass
import json
from pathlib import Path
from typing import Mapping
from uuid import uuid4


def write_json_atomic(path: Path, content: Mapping[str, object]) -> None:
    """Publish a complete record without reusing another writer's temporary file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".metavirome-{uuid4().hex}.tmp")
    stream = temporary.open("x", encoding="utf-8")
    try:
        with stream:
            json.dump(content, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        temporary.replace(path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def validate_config_cleanup(config, targets):
    """Protect explicit Path inputs, including nested read pairs and resources."""
    protected = []

    def collect(value):
        if isinstance(value, Path):
            protected.append(value)
        elif is_dataclass(value):
            for item in fields(value):
                collect(getattr(value, item.name))
        elif isinstance(value, (tuple, list)):
            for item in value:
                collect(item)

    for item in fields(config):
        if item.name != "output_dir":
            collect(getattr(config, item.name))
    validate_cleanup_targets(config.output_dir, targets, protected)


def validate_cleanup_targets(root, targets, protected=()):
    """Reject broad roots, symlink targets, and overlap with input resources."""
    root = Path(root).resolve()
    if root in (Path(root.anchor).resolve(), Path.home().resolve()):
        raise ValueError(f"Refusing to clean an unsafe output root: {root}")
    inputs = [Path(path).resolve() for path in protected if path is not None]
    for target in targets:
        target = Path(target)
        resolved = target.resolve()
        if target.is_symlink() or resolved == root or not resolved.is_relative_to(root):
            raise ValueError(f"Unsafe managed output path: {target}")
        for source in inputs:
            if source.is_relative_to(resolved) or resolved.is_relative_to(source):
                raise ValueError(f"Managed output overlaps a protected input/resource: {target} <-> {source}")
