"""Create isolated tool environments after the core MetaVirome installation."""

from pathlib import Path
import shutil
import subprocess
import sys

import click

from .download import installation_resource


@click.command(
    "set_up_env",
    context_settings={"help_option_names": ["-h", "--help"], "max_content_width": 120},
    help="""Set up the remaining Conda environments from the bundled Linux YAML files.

    First create and activate the core MetaVirome environment and install the
    MetaVirome package. This command creates the other tool environments under
    --conda_env_dir using --prefix. It does not recreate or reinstall the active
    core environment. Existing tool environments are validated before reuse.

    The environment parent is user-selected and can be outside the Conda
    installation or source checkout. It is independent of the database root.
    Internal tool environment names remain fixed.

    \b
    Example:
      MetaVirome set_up_env --conda_env_dir /path/to/MetaVirome_conda_environments

    The default main-run profile includes 14 tool environments plus the core.
    Add --with-mags for GTDB-Tk or --profile all for all 19 environments.
    """,
)
@click.option("--conda_env_dir", "--conda-env-dir", "-c", required=True, type=click.Path(file_okay=False, path_type=Path), help="User-selected parent for all tool environments; independent of the database root (required).")
@click.option("--profile", type=click.Choice(["all", "main-run"]), default="main-run", show_default=True, help="Environment installation scope.")
@click.option("--with-mags", is_flag=True, help="Include GTDB-Tk with main-run; already included in all.")
@click.option("--check-only", is_flag=True, help="Check tools and Python imports without creating or updating environments; write check reports.")
def set_up_env_cmd(conda_env_dir: Path, profile: str, with_mags: bool, check_only: bool):
    if sys.platform != "linux":
        raise click.ClickException("Environment installation is supported on Linux only.")
    root = conda_env_dir.expanduser().resolve()
    if root == Path(root.anchor):
        raise click.BadParameter("Use a dedicated environment parent directory, not /.", param_hint="--conda_env_dir")
    if not (root / "MetaVirome" / "conda-meta").is_dir():
        raise click.ClickException(f"Core environment is missing at {root / 'MetaVirome'}. Create and activate it before setting up the tool environments; see docs/INSTALL.md.")
    bash = shutil.which("bash")
    if not bash:
        raise click.ClickException("Bash is required for environment setup.")
    script = installation_resource("environments", "install_environments.sh")
    command = [bash, str(script), str(root), "--skip-existing", "--skip-core"]
    if profile == "main-run":
        command.append("--main-run")
    if with_mags:
        command.append("--with-mags")
    if check_only:
        command.append("--check-only")
    click.echo(f"Environment profile: {profile}" + (" + MAGs" if with_mags and profile == "main-run" else ""))
    try:
        subprocess.run(command, check=True)
    except subprocess.CalledProcessError as error:
        raise click.ClickException(f"Environment setup failed (exit {error.returncode}). See the reported environment log; existing environments were retained.") from error
    except OSError as error:
        raise click.ClickException(f"Could not start the environment installer: {error}") from error
