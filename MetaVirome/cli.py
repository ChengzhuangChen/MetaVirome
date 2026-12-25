"""Top-level MetaVirome command-line entry point."""

import click

from . import __version__
from .commands.mainrun import mainrun_cmd
from .commands.run import run_group
from .commands.download import download_cmd
from .commands.set_up_env import set_up_env_cmd


class MetaViromeGroup(click.Group):
    def get_command(self, ctx, cmd_name):
        return super().get_command(ctx, "set_up_env" if cmd_name == "setup-env" else cmd_name)


@click.group(
    cls=MetaViromeGroup,
    name="MetaVirome",
    context_settings={"help_option_names": ["-h", "--help"], "max_content_width": 120},
    help="""
    MetaVirome - a modular viral metagenomics platform.

    Available workflows:

    \b
      set_up_env (alias setup-env): create the isolated tool environments.
      download: prepare databases for the selected profile.
      main-run: run the default complete analysis workflow.
      run: run individual modules with advanced parameters.

    \b
    Help and examples:
      MetaVirome set_up_env --help
      MetaVirome download --db_dir /path/to/MetaVirome_db --conda_env_dir /path/to/MetaVirome_conda_environments
      MetaVirome download --help
      MetaVirome main-run --help
      MetaVirome run --help
      MetaVirome run votus-host-prediction --help
      MetaVirome run votus-AMG --help
      MetaVirome run votus-anti-defense --help

    See the project README and docs/INSTALL.md for full installation and usage documentation.
    """,
)
@click.version_option(
    version=__version__,
    prog_name="MetaVirome",
)
def cli():
    """Top-level command group."""


# Apply identical path precedence to all public commands, including aliases.
for command in (mainrun_cmd, download_cmd, set_up_env_cmd, *run_group.commands.values()):
    for option in command.params:
        if option.name in ("db_dir", "conda_env_dir"):
            option.envvar = "METAVIROME_" + option.name.upper()
            option.show_envvar = True
            alias = "--" + option.name.replace("_", "-")
            if alias not in option.opts:
                option.opts.append(alias)


# Top-level command registry.
cli.add_command(mainrun_cmd)
cli.add_command(run_group)
cli.add_command(download_cmd)
cli.add_command(set_up_env_cmd)


def main():
    """Run the installed console entry point."""
    cli(prog_name="MetaVirome")


if __name__ == "__main__":
    main()
