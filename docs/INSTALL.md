# MetaVirome installation guide

**English** · [简体中文](INSTALL.zh-CN.md) · [繁體中文](INSTALL.zh-TW.md) · [Project home](../README.md) · [Release notes](../CHANGELOG.md)

This guide covers **MetaVirome v0.1.2 on Linux x86_64**. Choose one installation route. Both install the same resources for the same profile. Neither starts a sample analysis.

| Your situation | Start here |
|---|---|
| One writable location for software and data | [Single-prefix installation](#single-prefix-installation) |
| Try the CLI without downloading databases | [Preflight](#single-prefix-installation), then [core only](#try-core) |
| Different disks or shared databases | [Step 1 of the staged installation](#step-1-get-the-source-and-set-paths) |
| Existing installation or a new terminal | [Start a session](#start-a-session) |
| Interrupted installation | [Recovery](#recovery) |

[Requirements](#requirements) · [Profiles](#profiles) · [Storage](#storage-and-time) · [Options](#options) · [Environments](#environments) · [Databases](#database-layout-and-setup) · [Checks](#checks-and-reports) · [Slurm](#slurm) · [Local inputs](#local-inputs-and-partial-installs) · [Maintainers](#maintaining-tax_db) · [Sources](#sources-and-citation)

## Requirements

- Use Bash 4 or later, Git and a working Conda installation such as [Miniforge](https://github.com/conda-forge/miniforge). Load the site's Conda module first on a managed cluster. Mamba is optional.
- Check network access to package channels and database hosts from the **installation node**. Choose writable paths visible from your compute nodes. Some upstream scripts have trouble with spaces or shell metacharacters.
- For a full installation, budget **100–150 GB** for environments, package caches and temporary files, plus **at least 1 TB** for databases. The default profile also includes iPHoP, the largest download. Check both free space and your quota. See [storage and time](#storage-and-time) before using a home directory.
- Use a long-running allocation with outbound access. The resource estimates come from the project manual. A fresh deployment of every dependency and an end-to-end analysis still need validation.

```bash
uname -sm
bash --version
conda --version
conda info
for tool in git flock tee sha256sum awk grep sort find tar gzip wget; do
    command -v "$tool" || echo "Missing: $tool"
done
```

Expect `Linux x86_64`. Resolve missing tools before proceeding. Check the package cache paths in `conda info` separately if they are on a different disk.

## Profiles

| Use case | Options | Environments including core | Database targets |
|---|---|---:|---:|
| Default workflow with assemblies and paired reads | `--profile main-run` (default) | 15 | 9 |
| Default workflow plus custom MAGs | `--with-mags` | 16 | 10 |
| All standalone methods, including QC and assembly | `--profile all` | 19 | 12 |

Use the same options for installation, preview and subsequent checks. The profile selects resources. It does not select analysis methods or add assembly to the default workflow. The full profile already includes MAG support. PhaBOX2 and CHERRY can share data, so a target count is not a download count.

## Single-prefix installation

### 1. Check the installation directory

On Linux x86_64, load Conda and start in a writable directory on a large disk. If you already have the source, enter the MetaVirome repository and skip the first two lines. Keep this Bash session open.

The installer will use `MetaVirome-install/` next to the source directory. To use another disk, change `PREFIX` to an absolute path before the check. Preflight creates no installation directories and downloads nothing.

```bash
git clone https://github.com/ChengzhuangChen/MetaVirome.git
cd MetaVirome
PREFIX="$(dirname "$PWD")/MetaVirome-install"
bash install.sh --prefix "$PREFIX" --stage preflight
```

Wait for `DEPLOYMENT_STATUS=PREFLIGHT_OK`. Check your quota separately. The default profile includes an iPHoP download of about **299 GB**.

Preflight checks Bash, Linux architecture, local commands, Conda activation support and access to the nearest existing parent directory. It shows the target paths and disk usage. It does not check network access, quotas, package availability or free space in a separate Conda cache. Review warnings and [storage estimates](#storage-and-time) before continuing.

<a name="try-core"></a>

### Optional trial before installing tools and databases

Skip this block to install the selected profile directly. To try the CLI, run this block after preflight from the source directory.

```bash
bash install.sh --prefix "$PREFIX" --stage core &&
source "$PREFIX/activate_metavirome.sh" &&
MetaVirome --version &&
MetaVirome download --plan
```

Expect `DEPLOYMENT_STATUS=STAGE_COMPLETED`, version `0.1.2` and a list of database targets. This stage downloads core Python dependencies only. Missing tool environments in the plan are expected. Stop here to explore `MetaVirome --help`, or continue with the same `PREFIX` to install the tools and data.

### 2. Install the selected profile

Run the command below for the default workflow. For all modules, including `qc-assembly`, append `--profile all`. For the default workflow with custom MAGs, append `--with-mags`.

```bash
bash install.sh --prefix "$PREFIX"
```

### 3. Activate and check the version

Continue only after `DEPLOYMENT_STATUS=VALIDATED`.

```bash
source "$PREFIX/activate_metavirome.sh" && MetaVirome --version
```

Expect `0.1.2`. Save the full `source` command printed by the installer. In each new session, load Conda and run that command. You do not need to reinstall.

**Installation is complete. Skip the staged installation below.** If a stage fails, open the deployment log printed at startup under `$PREFIX/logs/`. Fix the reported problem and repeat the same command with the original profile. See [Recovery](#recovery).

To split a long deployment across jobs, pass `--stage environments` first and `--stage databases` next with the same prefix and profile. A single stage prints `DEPLOYMENT_STATUS=STAGE_COMPLETED`. Use `--stage check` for a combined audit. Deployment logs are under `$PREFIX/logs/`. The script leaves your shell startup files unchanged.

## Staged installation

Use this route to preview the targets after installing only the core CLI or place the environments and databases on different disks.

```mermaid
flowchart TD
    A["Choose two paths"] --> B["Environment root"]
    A --> C["Database root"]
    B --> D["Install core CLI"]
    D --> E["Preview targets"]
    C --> E
    E --> F["Install tools"]
    F --> G["Prepare databases"]
    G --> H{"Checks passed?"}
    H -->|Yes| I["Ready"]
    H -->|No| J["Inspect logs and fix the cause"]
    J --> G
```

### Step 1. Get the source and set paths

Run Steps 1–4 in the same Bash session. Replace the two absolute paths. If the repository is already on disk, start in the folder containing `pyproject.toml`.

```bash
git clone https://github.com/ChengzhuangChen/MetaVirome.git
cd MetaVirome
ENV_ROOT="/path/to/MetaVirome_conda_environments"
DB_ROOT="/path/to/MetaVirome_db"
export METAVIROME_CONDA_ENV_DIR="$ENV_ROOT"
export METAVIROME_DB_DIR="$DB_ROOT"
```

`ENV_ROOT` is the **parent** of the core and tool environments. `DB_ROOT` holds the database subdirectories. Use distinct paths and keep the child names unchanged. If you use the exported variables, the CLI can omit `-c` and `-d`. Explicit flags take precedence.

### Step 2. Install the core CLI

The following command installs the core package from this checkout in its own Conda environment. It checks existing environments before reuse. If a step fails, the remaining commands in this block stop.

```bash
bash environments/install_environments.sh "$ENV_ROOT" MetaVirome --skip-existing &&
source "$(conda info --base)/etc/profile.d/conda.sh" &&
conda activate "$ENV_ROOT/MetaVirome" &&
MetaVirome --version &&
MetaVirome --help &&
MetaVirome download --plan
```

Expect version `0.1.2` and the commands `set_up_env`, `download`, `main-run` and `run`. The four DeePhage models are included. The preview lists database targets and required setup environments without creating directories or fetching data. Missing tool environments are expected at this point. Check the paths, profile and space before continuing. To preview a complete installation use `MetaVirome download --plan --profile all`.

If the core is already installed and you only need to resume, [start a session](#start-a-session) and continue at the first unfinished step.

### Step 3. Install tool environments

```bash
MetaVirome set_up_env --conda_env_dir "$ENV_ROOT"
```

The default installs 14 tool environments alongside the core. The installer checks the core command, model checksums, executables, Python imports and relevant wrapper help commands. It validates and reuses existing environments. Inspect failures before continuing.

### Step 4. Prepare databases

```bash
MetaVirome download --db_dir "$DB_ROOT" --conda_env_dir "$ENV_ROOT"
```

The default requests nine database targets and uses eight threads where supported. Add `-t 16` if allocated 16 CPUs. The installer checks the setup programs, validates existing resources, downloads missing data and builds indexes. Progress counts only targets still to install. Expect a successful exit and `DATABASE_INSTALL_STATUS=VALIDATED`. No immediate repeat audit is needed.

## Start a session

For a single-prefix installation, load Conda and run `source /path/to/MetaVirome-install/activate_metavirome.sh` in each new shell or job. For the staged installation, restore the same paths and activate the core.

```bash
export METAVIROME_CONDA_ENV_DIR="/path/to/MetaVirome_conda_environments"
export METAVIROME_DB_DIR="/path/to/MetaVirome_db"
source "$(conda info --base)/etc/profile.d/conda.sh" &&
conda activate "$METAVIROME_CONDA_ENV_DIR/MetaVirome" &&
MetaVirome --version
```

The [first-run guide](../README.md#preview-and-run) covers inputs and outputs. With sample paths supplied, `main-run --check-only` checks resources without writing a run plan. `main-run --plan-only` writes a plan without running the analysis.

## Options

| Command | Option | Meaning |
|---|---|---|
| Both setup commands | `-c`, `--conda_env_dir`, `--conda-env-dir` | Environment parent or `METAVIROME_CONDA_ENV_DIR` |
| `download` | `-d`, `--db_dir`, `--db-dir` | Database root or `METAVIROME_DB_DIR` |
| Both | `--profile main-run`, `--profile all`, `--with-mags` | See [profiles](#profiles) |
| `download` | `-t`, `--threads` | Positive integer, default 8 |
| `download` | `--plan`, `--dry-run` | Show targets, no downloads or writes |
| Both | `--check-only` | Verify existing resources. Environment checks write reports. Database checks are read-only. |
| Both | `-h`, `--help` | Print help and exit |

`setup-env` is an alias for `set_up_env`. Choose either `--plan` or `--check-only` for a database operation. The following pair illustrates the **full** profile in a configured shell.

```bash
MetaVirome set_up_env --profile all
MetaVirome download --profile all
```

## Environments

Each YAML file defines software dependencies. Large reference databases are installed separately. Every profile includes the default rows.

| Environment and YAML | Purpose or tools | Profile |
|---|---|---|
| [MetaVirome](../environments/MetaVirome.yml) | Python 3.10 and the MetaVirome CLI | Default |
| [Virome-qc_assembly](../environments/Virome-qc_assembly.yml) | fastp, MEGAHIT, metaSPAdes and MetaQUAST (QUAST 5.3.0) | All only |
| [Virome-VIBRANT](../environments/Virome-VIBRANT.yml) | VIBRANT | Default |
| [Virome-VirSorter2](../environments/Virome-VirSorter2.yml) | VirSorter2 and DRAM-v input preparation | Default |
| [Virome-geNomad](../environments/Virome-geNomad.yml) | geNomad | Default |
| [Virome-CheckV](../environments/Virome-CheckV.yml) | CheckV | Default |
| [Virome-MMseqs2](../environments/Virome-MMseqs2.yml) | MMseqs2 | Default |
| [Virome-Tax](../environments/Virome-Tax.yml) | DIAMOND and HMMER | Default |
| [Virome-vConTACT3](../environments/Virome-vConTACT3.yml) | vConTACT3 3.1.6 | Default |
| [Virome-DeePhage](../environments/Virome-DeePhage.yml) | Bundled DeePhage models | Default |
| [Virome-PhaBOX2](../environments/Virome-PhaBOX2.yml) | PhaBOX2 and PhaTYP | All only |
| [Virome-mapping](../environments/Virome-mapping.yml) | Bowtie2, SAMtools and CoverM | Default |
| [Virome-vRhyme](../environments/Virome-vRhyme.yml) | vRhyme | Default |
| [Virome-MetaPop](../environments/Virome-MetaPop.yml) | MetaPop | Default |
| [Virome-DRAM-v](../environments/Virome-DRAM-v.yml) | DRAM-v 1.5 | Default |
| [Virome-AntiDefenseFinder](../environments/Virome-AntiDefenseFinder.yml) | DefenseFinder and AntiDefenseFinder | Default |
| [Virome-iPHoP](../environments/Virome-iPHoP.yml) | iPHoP 1.4.1 | Default |
| [Virome-CHERRY](../environments/Virome-CHERRY.yml) | PhaBOX2 and CHERRY | All only |
| [Virome-GTDB-Tk](../environments/Virome-GTDB-Tk.yml) | GTDB-Tk 2.7.2 | MAGs or all |

`MetaVirome set_up_env` selects the YAML files for your installation profile automatically. Keep the core environment separate from the tool environments.

For a new installation, the environment installer translates embedded Tsinghua mirror URLs to channel names and removes duplicate channels. The resolved definitions are under `.install/*.resolved.yml`. Direct `conda env create` uses the original YAML. The stored YAML digest detects later changes to the file. The installer does not compare every installed package version against the YAML when checking an existing environment.

### Older Conda builds

For VIBRANT, DeePhage and MetaPop, the installer tries the original builds first. If Conda or Mamba reports missing packages or a dependency conflict before creating the environment directory, the installer retries once. It allows alternative builds of the same versions for packages with hash-based build strings. It keeps pip requirements and named variants such as MKL and OpenBLAS. Look for `[RETRY]` in the log and inspect `$ENV_ROOT/.install/<name>.compat.yml` for the exact request.

To require the original builds for new installations, set `METAVIROME_STRICT_BUILDS=1` before the install command. Existing environments are never replaced. If a required version is missing from your channels, the retry cannot restore it.

### Named Conda environments

If you want to use the normal Conda environment directory, replace Steps 1–2 after entering the repository with the example below. Check for naming conflicts in shared directories first. Then continue at Step 3.

```bash
conda env create -f environments/MetaVirome.yml -n MetaVirome
conda activate MetaVirome
python -m pip install --no-deps --no-build-isolation .
ENV_ROOT="$(dirname "$CONDA_PREFIX")"
DB_ROOT="/path/to/MetaVirome_db"
export METAVIROME_CONDA_ENV_DIR="$ENV_ROOT"
export METAVIROME_DB_DIR="$DB_ROOT"
MetaVirome download --plan
```

### One environment at a time

With the core installed and `ENV_ROOT` set, use the repository scripts to isolate a problem. For example, choose the first line to create or reuse an environment, or the second to check it.

```bash
bash environments/install_environments.sh "$ENV_ROOT" Virome-mapping --skip-existing
bash environments/install_environments.sh "$ENV_ROOT" Virome-mapping --check-only
```

Without names or a profile switch, the underlying Bash installer selects all 19 environments and can reinstall the core package. The public CLI defaults to the main workflow.

## Storage and time

These are planning estimates for roughly 100–300 Mbps and 8–16 CPUs. The free-space column includes temporary data, archives and the final copy. Allow extra room for retained staging directories. Download speed, quotas, indexing and shared filesystem load can change the totals substantially.

| Database directory | Download | Installed | Suggested free space | Time |
|---|---:|---:|---:|---|
| `VIBRANT_db` | 10–12 GB | 11–12 GB | ≥25 GB | 15–60 min |
| `VirSorter2_db` | 10 GB | 10–12 GB | ≥20 GB | 10–45 min |
| `geNomad_db` | 2–3 GB | 2.5–3 GB | ≥6 GB | 5–20 min |
| `checkv_db` | 6–7 GB | 6–7 GB | ≥14 GB | 10–40 min |
| `Tax_db` | 0.5–3 GB | 1–4 GB | ≥10 GB | 30–120 min |
| `vConTACT3_db` | 2.1 GB | Unmeasured | Allow for extraction | Varies |
| `phabox2_db` | 0.66 GB | 2–4 GB | ≥6 GB | 5–30 min |
| `cherry_db` | Shared with PhaBOX2 | Relative link when shared | See above | Usually <1 min to link |
| `GTDB_R232_db` | 56.63 GB | 100 GB | ≥170 GB | 2–12 h |
| `iPHoP_db` | 298.8 GB | 300–500 GB | ≥650 GB | 8–72 h |
| `antidefense-finder_db` | 10–50 MB | 10–50 MB | ≥200 MB | 1–5 min |
| `dram_db` | 20–30 GB | 30 GB | ≥150 GB | 2–8 h |

Allow roughly 8–32 GB RAM for routine extraction, 4–8 GB for the taxonomy reference step and 64–128 GB or more for the default DRAM build. UniRef90 is optional and excluded by default. Enabling it can require around 512 GB RAM and a disk budget of 1.5 TB or more. Increasing `--threads` does not speed up a network-limited transfer.

## Database layout and setup

The installer holds a lock on the database root. It checks existing state and setup programs, then processes pending resources in order. Most resources are verified in staging before publication. VirSorter2 and DRAM build at their final paths because their configurations can contain absolute paths.

| Key | Setup method | Scope |
|---|---|---|
| `vibrant` | VIBRANT download script and HMM index checks | Default |
| `virsorter2` | VirSorter2 setup | Default |
| `genomad` | geNomad database installer | Default |
| `checkv` | CheckV database installer | Default |
| `tax` | Matched RefSeq, ICTV and VOG references with DIAMOND and HMMER indexes | Default |
| `vcontact3` | vConTACT3 v230 reference data | Default |
| `phabox2` | PhaBOX2 v2.2 ZIP | All |
| `gtdb` | GTDB R232 archive and metadata checks | MAGs or all |
| `iphop` | iPHoP June 2025 rw archive and MD5 check | Default |
| `cherry` | Validated PhaBOX2 resources or a separate import | All |
| `antidefense` | DefenseFinder model update and definition checks | Default |
| `dram` | DRAM 1.5 setup and configuration export | Default |

The storage table lists the exact directory names under `DB_ROOT`. Pass the parent directory to the CLI. Retain iPHoP's internal GTDB R226 tables even if you install GTDB-Tk R232 for custom MAGs. MetaVirome sets `GTDBTK_DATA_PATH` at runtime. The database release for some tools depends on the upstream downloader. Record the versions actually installed.

### vConTACT3

Default setup includes [Virome-vConTACT3.yml](../environments/Virome-vConTACT3.yml) and the [v230 database](https://doi.org/10.5281/zenodo.15598380). For a partial installation, run only the missing steps below from the repository with the core active and both paths exported.

```bash
conda env create -f environments/Virome-vConTACT3.yml -p "$METAVIROME_CONDA_ENV_DIR/Virome-vConTACT3"
conda run -p "$METAVIROME_CONDA_ENV_DIR/Virome-vConTACT3" vcontact3 version
bash databases/install_databases.sh "$METAVIROME_DB_DIR" "$METAVIROME_CONDA_ENV_DIR" vcontact3 --skip-existing
```

For an existing reference installation, `vConTACT3_db/` must contain the metadata file `230.json` and a populated `v230/` directory. The geNomad-only taxonomy mode can run without this environment or reference.

## Checks and reports

After installation, use these checks when troubleshooting or moving to another node. They assume the default profile and both exported paths. For other profiles, include the same profile options used during installation.

```bash
MetaVirome set_up_env --check-only
MetaVirome download --check-only
```

| Check | What to look for |
|---|---|
| Core | `MetaVirome --version` prints `0.1.2` |
| Environment | Successful exit, `.install/NAME.validation.json` and logs under the environment parent |
| Database installation | `DATABASE_INSTALL_STATUS=VALIDATED` and a combined `logs/install-*.validation.json` under the database root |
| Database audit | `DATABASE_VALIDATION_STATUS=VALIDATED` and a successful exit |
| Per database | `.install/KEY.json` for state and `.install/KEY.validation.json` for file checks |

A database with an incomplete or corrupt state record fails verification even if files are present. An externally provisioned database without a record may pass structural checks. That does not establish its provenance. A resource check does not run a sample.

## Slurm

Complete software setup first. Save the following as a job script and adapt paths, wall time, memory and partition to your cluster. Use a node with outbound access and the same shared filesystem. Match your installation profile.

```bash
#!/usr/bin/env bash
#SBATCH --job-name=MetaVirome_DB
#SBATCH --cpus-per-task=16
#SBATCH --mem=128G
#SBATCH --time=96:00:00
#SBATCH --output=MetaVirome_DB.%j.log

set -euo pipefail
source /path/to/miniforge3/etc/profile.d/conda.sh
export METAVIROME_CONDA_ENV_DIR="/path/to/MetaVirome_conda_environments"
export METAVIROME_DB_DIR="/path/to/MetaVirome_db"
conda activate "$METAVIROME_CONDA_ENV_DIR/MetaVirome"
MetaVirome download -t "$SLURM_CPUS_PER_TASK"
```

The memory request is an example for the default setup. Check your site's job limits before submission. Avoid running two installers against the same root.

## Recovery

First read the last error in the terminal and the corresponding log in `logs/` under the failed root. Restore the same paths, activate the core and retry only the failed stage with the original profile. For a single-prefix deployment use the same prefix and a stage switch. Completed resources are rechecked before reuse.

| Symptom | Action |
|---|---|
| `conda activate` fails in Bash | Load the site's Conda module or source the Conda shell hook from Step 2 in that shell. |
| `MetaVirome: command not found` | Check `echo "$CONDA_PREFIX"`, `command -v python` and `python -m pip show MetaVirome`. Install the package in the core environment if missing. |
| Missing core or tool environment | Check that `-c` points one level above `MetaVirome/` and that the profile includes the tool. |
| Conda cannot resolve a build | Check the package version and channel access in the log. See [Older Conda builds](#older-conda-builds) for retry behavior. If a partial directory exists, keep it for diagnosis and test in a clean location. |
| YAML fingerprint changed | Use a clean environment root or rebuild the affected environment after backing up the old one. |
| Setup interrupted during download | Check quotas, network and logs. Retry with the same paths. The shared downloader can resume supported `.part` files. Upstream tools have their own retry rules. |
| Checksum or URL mismatch | Preserve the archive and sidecar for diagnosis. Verify the source, then reacquire the affected file. Never edit checksums to force acceptance. |
| Database directory exists but is incomplete | Inspect `.install/KEY.json` and logs. Preserve the incomplete target and state for diagnosis. Rebuild in a clean location or restore a verified backup. Reuse does not repair missing indexes. |
| VirSorter2 or DRAM fails after a move | Rebuild at the intended final path or repair upstream configuration and re-export the DRAM config. |
| Lock is busy | Check for a running installer or scheduled job using the same root. Wait for it to finish. |
| Out of memory or disk | Check the package cache, staging space, quota and node memory separately. Review the storage table before retrying. |

On an offline cluster, provision the final shared paths from a connected node. Archive reuse does not provide an offline Conda channel or a complete package cache. Keep logs and caches until validation succeeds. When reporting a failure, include the profile, command and relevant log excerpt with private paths and credentials redacted.

## Local inputs and partial installs

The low-level scripts are for administrators or targeted recovery. From the checkout, with the core active and `DB_ROOT` and `ENV_ROOT` set as in Step 1, you can preview selected database keys.

```bash
bash databases/install_databases.sh "$DB_ROOT" "$ENV_ROOT" genomad checkv --plan
```

To install the selection, replace `--plan` with `--skip-existing`. The Bash scripts select all resources if no keys or profile switches are supplied. The public CLI uses the default profile and enables validated reuse automatically.

| Variable | Expected local input |
|---|---|
| `METAVIROME_PHABOX_DB_ARCHIVE` | PhaBOX2 v2.2 ZIP |
| `METAVIROME_PHABOX_SHA256` | Optional trusted SHA-256 for that ZIP |
| `METAVIROME_GTDB_DB_ARCHIVE` | GTDB R232 archive, checked against the fixed MD5 |
| `METAVIROME_IPHOP_DB_ARCHIVE` | June 2025 rw archive with its matching `.md5` file |
| `METAVIROME_DRAM_INPUT_DIR` | Directory of matched DRAM source files |
| `DRAM_INCLUDE_UNIREF` | Set to `1` only if you have planned for UniRef90 |

DRAM accepts the following filenames. Missing resources may still require network access. Keep source versions consistent. The installer retains input data and exports `dram_db/DRAM_CONFIG.json` with absolute paths.

```text
profiles.tar.gz                 ko_list.gz
Pfam-A.full.gz                  Pfam-A.hmm.dat.gz
dbCAN-HMMdb.txt                  dbcan_fam_activities.txt
vog.hmm.tar.gz                   vog.annotations.tsv.gz
viral.protein.faa.gz             pepunit.lib
genome_summary_form.tsv          module_step_form.tsv
etc_module_database.tsv          function_heatmap_form.tsv
amg_database.tsv
```

## Maintaining Tax_db

Most installations use Step 4. The installer prepares `Tax_db` automatically from the [source manifest](../databases/tax_sources.json). `geNomad_db` and `vConTACT3_db` are separate resources.

### Automatic preparation

[prepare_tax_database.py](../databases/prepare_tax_database.py) pairs numbered viral RefSeq protein FASTA and GPFF files, including WP shards. It records a catalog on the first download and caches files under `.downloads/tax/`. If upstream sizes or dates change before the snapshot is complete, start a new snapshot in a separate root. Do not mix releases.

The curated tables use ICTV MSL38 v3 and VOG97. Upper ranks require exact matches. Missing ranks stay `NA`. The species field uses the NCBI organism label, which can differ from current ICTV nomenclature. Proteins without matching versioned GPFF records are excluded from both files. Curated files are checked against pinned Git blobs, VOG against its MD5, and RefSeq downloads against gzip integrity and locally recorded checksums. A local digest alone does not authenticate the source.

### Building from curated files

For a custom reference release, [build_tax_database.py](../databases/build_tax_database.py) expects four matched inputs plus a separate source metadata file.

| File | Required content |
|---|---|
| `NCBI_RefSeq_viral.faa` | Unique protein identifiers retaining accession versions |
| `pro2ictv_8_rank_tax.txt` | Headerless, tab-separated protein ID and eight-rank lineage. Exactly one row per FASTA ID. |
| `marker_VOG.hmm` | Selected marker models with unique `NAME` fields |
| `VOG_marker_table.txt` | Tab-separated marker ID, function and LCA lineage. IDs must match the model names. |

Keep the rank order `realm;kingdom;phylum;class;order;family;genus;species`. Record synonym handling and leave uncertain ranks empty or `NA`. Examples for the protein map and marker table follow.

```text
YP_000001.1	Duplodnaviria;Heunggongvirae;Uroviricota;Caudoviricetes;NA;NA;NA;NA
```

```text
#VOG	Function	Taxonomy (LCA)
VOG00001	Major capsid protein	Duplodnaviria;Heunggongvirae;Uroviricota;Caudoviricetes;NA;NA
```

Create `sources.json` with actual identifiers, dates, source URLs and applicable terms. Replace the placeholders below.

```json
{
  "refseq": {"release": "release", "date": "YYYY-MM-DD", "url": "source", "license": "terms"},
  "ictv": {"release": "MSL version", "url": "source"},
  "vog": {"release": "version", "selection": "marker criteria", "url": "source"}
}
```

```bash
conda activate /path/to/MetaVirome_conda_environments/Virome-Tax

python databases/build_tax_database.py \
    --source /path/to/tax_sources \
    --output /path/to/builds/Tax_db \
    --release MetaVirome-Tax-YYYYMMDD \
    --source-metadata /path/to/tax_sources/sources.json \
    --threads 16
```

A successful build prints `TAX_DB_STATUS=SUCCESS`. Check `Tax_db_manifest.json` for versions, counts and checksums. The builder creates DIAMOND and HMMER indexes and refuses to overwrite an existing output. Preserve failed staging data until you have diagnosed the error.

### Archiving and publication

[package_tax_database.sh](../databases/package_tax_database.sh) takes the validated directory and a new `.tar.gz` path outside it. Keep the generated SHA-256 sidecar, provenance and license information with the archive. Check redistribution terms before publishing. Standard installations do not need an archive.

## Sources and citation

- [VIBRANT](https://github.com/AnantharamanLab/VIBRANT)
- [VirSorter2](https://github.com/jiarong/VirSorter2)
- [geNomad](https://portal.nersc.gov/genomad/installation.html)
- [CheckV](https://pypi.org/project/checkv/)
- [PhaBOX2](https://github.com/KennthShang/PhaBOX/wiki)
- [GTDB-Tk](https://ecogenomics.github.io/GTDBTk/installing/index.html)
- [iPHoP](https://github.com/simroux/iphop) and [data directory](https://portal.nersc.gov/cfs/m342/iphop/db/)
- [VOGDB release 97](https://vogdb.org/vogdb/97)
- [NCBI RefSeq viral](https://ftp.ncbi.nlm.nih.gov/refseq/release/viral/)
- [ICTV](https://ictv.global/msl)
- [vConTACT3 database guide](https://vcontact3.readthedocs.io/en/latest/databases.html)
- [DRAM 1.x](https://github.com/BortonWrightonLabs/DRAM/wiki/2.-How-to-Install-and-Set-Up-DRAM)
- [DefenseFinder / AntiDefenseFinder](https://github.com/mdmparis/defense-finder)

Cite the tools and database releases you actually used. See the [software papers](../README.md#acknowledgement) and [third-party notices](../THIRD_PARTY_NOTICES.md).
