# MetaVirome

English · [简体中文](README.zh-CN.md) · [Installation guide (中文)](docs/INSTALL.md) · [Module reference (中文)](MetaVirome/README.md)

![MetaVirome](docs/assets/metavirome-wordmark.svg)

**MetaVirome v0.1.0** · Dec 2026

**Chengzhuang Chen** · [chengzhuangchen@gmail.com](mailto:chengzhuangchen@gmail.com)<br>
School of Engineering, Westlake University


MetaVirome is a modular command-line workflow for viral metagenomics on Linux x86_64. It accepts assembled contigs and paired-end reads. Individual modules can also run separately.

**Alpha preview.** A fresh Linux deployment and an end-to-end analysis are still awaiting validation. Review storage requirements before installing.

![MetaVirome workflow](docs/assets/metavirome-workflow.svg)

[Workflow PNG](docs/assets/metavirome-workflow.png) · [Editable SVG](docs/assets/metavirome-workflow.svg) · [Output layout](docs/OUTPUTS_AND_EMPTY_RESULTS.md)

## Choose an installation profile

| Goal | Options for both setup commands | Environments including core |
|---|---|---:|
| Default workflow on existing assemblies | `--profile main-run` (default) | 15 |
| Default workflow with custom MAG support | `--with-mags` | 16 |
| All modules, including standalone read QC and assembly | `--profile all` | 19 |

The installation profile controls available resources. It does not change which steps run. Existing users who need the former full CLI installation must select `--profile all` for both setup and verification.

## Quick start

Use Bash 4+, Git, an initialized Conda installation and a network-enabled Linux compute node. For the full installation, budget 100–150 GB for software and caches plus at least 1 TB for databases. These are planning estimates. Check [prerequisites and recovery](docs/INSTALL.md) first.

```mermaid
flowchart LR
    A["Core CLI"] --> B["Tool environments"]
    B --> C["Database preview"]
    C --> D["Database setup"]
    D --> E["Resource check"]
```

### 1. Install the core CLI

Choose two writable absolute paths on shared storage. They may be on separate disks. Run these commands in the same shell.

```bash
git clone https://github.com/ChengzhuangChen/MetaVirome.git
cd MetaVirome
export METAVIROME_CONDA_ENV_DIR="/path/to/MetaVirome_conda_environments"
export METAVIROME_DB_DIR="/path/to/MetaVirome_db"
conda env create -f environments/MetaVirome.yml -p "$METAVIROME_CONDA_ENV_DIR/MetaVirome"
conda activate "$METAVIROME_CONDA_ENV_DIR/MetaVirome"
python -m pip install --no-deps --no-build-isolation .
MetaVirome --version
MetaVirome --help
```

For later sessions, export the same two paths and activate the core environment again. Explicit `-c` and `-d` paths override these variables.

### 2. Review the default profile and install resources

```bash
MetaVirome download --plan
```

Review the targets before starting the large installation. Apply the same profile options to the preview and both commands below.

```bash
MetaVirome set_up_env
MetaVirome download
```

For a single shared prefix, [install.sh](install.sh) is an alternative to these installation steps. Use only one installation route.

### 3. Check resources before your first run

Provide a FASTA assembly ending in `.fa` or `.fasta` and a directory of paired files such as `sample_R1.fastq.gz` and `sample_R2.fastq.gz`. Use a new output directory.

```bash
MetaVirome main-run -i /path/to/contigs.fasta -r /path/to/reads -o /path/to/results --check-only
```

After a successful check, repeat the command without `--check-only` to start. The default workflow skips assembly. Steps run sequentially, even where the diagram shows shared inputs.

| Command option | What happens |
|---|---|
| `download --plan` or `--dry-run` | Lists targets without installing them |
| `main-run --plan-only` or `--dry-run` | Writes `MetaVirome_plan.json` without checking tool or database readiness |
| `main-run --check-only` | Checks required resource paths and database state without writing workflow records |
| `run MODULE --dry-run` | Previews an individual module |
| `set_up_env --check-only` | Checks installed environments and writes validation reports |
| `download --check-only` | Checks existing database files and installation records |

If preflight fails before execution, correct the reported paths and retry. After execution starts, inspect `MetaVirome_execution.json`. Use `--resume` with the same configuration or select a new output directory. A successful run with no retained viruses records `completed-no-viruses`.

## Command reference

```bash
MetaVirome main-run --help
MetaVirome run --help
```

| Command under `MetaVirome run` | Reference |
|---|---|
| `qc_assembly` | [Optional read QC and assembly](MetaVirome/qc_assembly/README.md) |
| `virus-identification` | [Virus identification](MetaVirome/virus_identification/README.md) |
| `votus-cluster` | [Filtering and clustering](MetaVirome/votus_cluster/README.md) |
| `virus-binning` | [Genome binning](MetaVirome/virus_binning/README.md) |
| `tax-classification` | [Taxonomy](MetaVirome/taxonomy_classification/README.md) |
| `lifestyle-prediction` | [Lifestyle](MetaVirome/lifestyle_prediction/README.md) |
| `votus-mapping` | [Read mapping and abundance](MetaVirome/votus_mapping/README.md) |
| `votus-diversity` | [Population diversity](MetaVirome/votus_diversity/README.md) |
| `votus-AMG` | [Candidate metabolic genes](MetaVirome/votus_amg/README.md) |
| `votus-host-prediction` | [Host prediction](MetaVirome/host_prediction/README.md) |
| `votus-anti-defense` | [Anti-defense annotation](MetaVirome/votus_anti_defense/README.md) |

Aliases include `setup-env` for `set_up_env`, `qc-assembly` for `qc_assembly`, and `votus-amg` for `votus-AMG`. Use `--help` after any command for its options.

## Project information

[Changelog](CHANGELOG.md) · [Report an issue or contribute](CONTRIBUTING.md) · [Citation](CITATION.cff)

Original MetaVirome code is released under the [MIT license](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md) for separate terms covering upstream code and assets.
