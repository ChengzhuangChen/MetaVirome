"""Prevalidate every cleanup target before modifying any managed result."""

from pathlib import Path
from dataclasses import fields, is_dataclass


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
