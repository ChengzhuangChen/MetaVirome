"""Install all MetaVirome databases through one Linux command."""

from importlib import metadata
import os
from pathlib import Path
import shutil
import subprocess
import sys

import click


def installation_resource(section: str, filename: str) -> Path:
    """Locate resources in a source checkout or in an installed wheel."""
    checkout = Path(__file__).resolve().parents[2]
    candidate = checkout / section / filename
    if (checkout / "pyproject.toml").is_file() and candidate.is_file():
        return candidate
    try:
        distribution = metadata.distribution("MetaVirome")
        for resource in distribution.files or ():
            if resource.as_posix().endswith(f"share/MetaVirome/{section}/{filename}"):
                candidate = Path(distribution.locate_file(resource)).resolve()
                if candidate.is_file():
                    return candidate
    except metadata.PackageNotFoundError:
        pass
    raise click.ClickException(f"Installation resource {section}/{filename} is missing. Reinstall MetaVirome from the complete project.")


def database_installer() -> Path:
    return installation_resource("databases", "install_databases.sh")


@click.command(
    "download",
    context_settings={"help_option_names": ["-h", "--help"], "max_content_width": 120},
    help="""Download, prepare and validate the selected MetaVirome databases.

    Software environments must already be installed. By default only main-run databases
    are prepared. Existing complete databases are validated and reused; they
    are never silently overwritten or upgraded. Failed downloads retain caches.

    Both installation roots are user-selected. Environments and databases may
    reside on different disks, outside the source checkout and Conda installation.
    --conda_env_dir is the parent of all tool environments, not one environment.

    \b
    Example:
      MetaVirome download --db_dir /path/to/MetaVirome_db --conda_env_dir /path/to/MetaVirome_conda_environments

    Use --profile all for all databases, or add
    --with-mags to include the custom-MAG reference data. --plan previews the
    targets; --check-only validates installed files without downloading.
    See docs/INSTALL.md for capacity estimates and recovery instructions.
    """,
)
@click.option("--db_dir", "--db-dir", "-d", required=True, type=click.Path(file_okay=False, path_type=Path), help="User-selected database root; independent of the environment location (required).")
@click.option("--conda_env_dir", "--conda-env-dir", "-c", required=True, type=click.Path(file_okay=False, path_type=Path), help="User-selected parent of all installed tool environments (required).")
@click.option("--threads", "-t", default=8, show_default=True, type=click.IntRange(min=1), help="Threads for database preparation.")
@click.option("--profile", type=click.Choice(["all", "main-run"]), default="main-run", show_default=True, help="Install all databases or only those used by default main-run.")
@click.option("--with-mags", is_flag=True, help="Include GTDB reference data with the main-run profile; already included in all.")
@click.option("--plan", "--dry-run", is_flag=True, help="Preview installation targets without downloading or creating directories.")
@click.option("--check-only", is_flag=True, help="Check installed database files without downloading or modifying them.")
def download_cmd(db_dir: Path, conda_env_dir: Path, threads: int, profile: str, with_mags: bool, plan: bool, check_only: bool):
    if plan and check_only:
        raise click.UsageError("Choose --plan or --check-only, not both.")
    if sys.platform != "linux":
        raise click.ClickException("Database installation is supported on Linux only.")
    root, environments = db_dir.expanduser().resolve(), conda_env_dir.expanduser().resolve()
    if root == Path(root.anchor) or root == environments:
        raise click.BadParameter("Use a dedicated database directory, not / or the Conda environment root.", param_hint="--db_dir")
    if not plan and not check_only and not environments.is_dir():
        raise click.BadParameter("Environment root does not exist; create the Conda environments first.", param_hint="--conda_env_dir")
    if not plan and not check_only and (environments / "conda-meta").is_dir():
        raise click.BadParameter("Pass the parent of all tool environments, not a single activated Conda environment.", param_hint="--conda_env_dir")
    bash = shutil.which("bash")
    if not bash:
        raise click.ClickException("Bash is required for database setup.")
    installer = database_installer()
    command = [bash, str(installer), str(root), str(environments), "--skip-existing"]
    if profile == "main-run":
        command.append("--main-run")
    if with_mags:
        command.append("--with-mags")
    if plan:
        command.append("--plan")
    if check_only:
        command.append("--check-only")
    click.echo(f"Database profile: {profile}" + (" + MAGs" if with_mags and profile == "main-run" else ""))
    environment = {**os.environ, "THREADS": str(threads), "METAVIROME_PYTHON": sys.executable}
    try:
        subprocess.run(command, env=environment, check=True)
    except subprocess.CalledProcessError as error:
        raise click.ClickException(f"Database setup failed (exit {error.returncode}). See the reported database log; completed databases and download caches were retained.") from error
    except OSError as error:
        raise click.ClickException(f"Could not start the database installer: {error}") from error
