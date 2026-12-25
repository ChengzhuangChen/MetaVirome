"""Shared subcommand output policy and optional future-command factory."""

from typing import Sequence
from pathlib import Path

import click

from ..config import MODULE_OUTPUT_DIRECTORIES, MODULE_RUN_MANIFESTS


CONTEXT_SETTINGS = {
    "help_option_names": ["-h", "--help"],
    "max_content_width": 120,
}


def module_output_path(value: Path, module: str) -> Path:
    """Resolve a root, canonical module directory, or recorded legacy directory."""
    supplied = Path(value)
    root = supplied.resolve()
    name = MODULE_OUTPUT_DIRECTORIES[module]
    if supplied.name == name or root.name == name:
        return root
    if any((root / manifest).is_file() for manifest in MODULE_RUN_MANIFESTS[module]):
        if (root / name).exists():
            raise ValueError(
                "Both legacy results and a numbered module directory exist. "
                f"Select the numbered directory explicitly: {root / name}"
            )
        return root
    target = root / name
    if target.is_symlink():
        raise ValueError(f"The automatically selected module directory is a symlink: {target}")
    return target


def configure_module_output(command: click.Command) -> click.Command:
    """Attach the shared output policy at the standalone command registry."""
    if getattr(command, "_numbered_output_configured", False):
        return command
    module = command.name
    for parameter in command.params:
        if parameter.name != "output_dir":
            continue
        previous_callback = parameter.callback

        def resolve_output(ctx, param, value, previous=previous_callback):
            if previous is not None:
                value = previous(ctx, param, value)
            if value is None:
                return None
            try:
                resolved = module_output_path(value, module)
            except ValueError as error:
                raise click.BadParameter(str(error), ctx=ctx, param=param) from error
            if resolved.name != MODULE_OUTPUT_DIRECTORIES[module]:
                click.echo(
                    f"Legacy module output layout detected; keeping {resolved}. "
                    "Existing --resume/--force safeguards still apply.", err=True,
                )
            return resolved

        parameter.callback = resolve_output
        parameter.help = (
            f"Output root; results are written to {MODULE_OUTPUT_DIRECTORIES[module]}/. "
            "A path already ending in that directory is used directly. "
            "Existing legacy run directories retain their recorded layout."
        )
        break
    command.help = (command.help or "") + (
        "\n\nOUTPUT LAYOUT:\n\n"
        f"-o /path/to/results writes to /path/to/results/{MODULE_OUTPUT_DIRECTORIES[module]}. "
        "An explicitly named canonical module directory is not nested again. "
        "In output file listings, OUTPUT_DIR means this resolved module directory. "
        "Existing legacy directories with run records keep their original layout."
    )
    command._numbered_output_configured = True
    return command


def build_module_command(
    name: str,
    summary: str,
    environments: Sequence[str],
) -> click.Command:
    """Create a documented placeholder command without analysis parameters."""
    environment_text = "\n".join(f"      - {item}" for item in environments)
    help_text = (
        f"{summary}\n\n"
        "Analysis parameters will be added when this module is implemented.\n\n"
        "Required Conda environment directories:\n"
        f"{environment_text}"
    )

    @click.command(
        name=name,
        short_help=summary,
        help=help_text,
        context_settings=CONTEXT_SETTINGS,
    )
    def module_command():
        click.echo(f"{name}: command framework is ready; parameters are pending.")

    return module_command
