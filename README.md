<h1 align="center">
  <a name="metavirome"></a>
  <img src="docs/assets/metavirome-wordmark.svg" alt="MetaVirome" width="480">
</h1>

<p align="center">
  <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/version-v0.1.2-147D77" alt="MetaVirome v0.1.2"></a>
  <a href="docs/INSTALL.md"><img src="https://img.shields.io/badge/Linux-x86__64-42668B" alt="Linux x86_64"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-696390" alt="MIT license"></a>
  <a href="https://github.com/ChengzhuangChen/MetaVirome/actions/workflows/ci.yml"><img src="https://github.com/ChengzhuangChen/MetaVirome/actions/workflows/ci.yml/badge.svg?branch=master" alt="Package and CLI checks"></a>
</p>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.zh-TW.md">繁體中文</a>
</p>

<p align="center">
  <strong>Chengzhuang Chen</strong> · School of Engineering, Westlake University<br>
  <a href="mailto:chengzhuangchen@gmail.com">chengzhuangchen@gmail.com</a> · Dec 2026
</p>

MetaVirome is a modular command-line workflow for viral metagenomics on Linux x86_64. It accepts assembled contigs and paired-end reads. It builds a catalog of viral operational taxonomic units (vOTUs) and reports quality, abundance, taxonomy, diversity and predicted functions. Each of the 11 modules can also run separately.

| 🚀 Get started | 🧬 Explore the workflow | 📚 Reference & support |
| :--- | :--- | :--- |
| [Before you install](#instruction) | [Workflow diagram](#workflow) | [Release notes](#release-notes) |
| [Quick installation](#installation) | [Commands and modules](#command-reference) | [Troubleshooting](#troubleshooting) |
| [Installation guide](docs/INSTALL.md) | [Parameters](#parameters) | [Citation](#citation) · [Acknowledgement](#acknowledgement) |
| [First run](#preview-and-run) | [Output files](#output-guide) | [Contact](#contact) · [Project information](#project-information) |

> [!NOTE]
> **Alpha preview.** A fresh Linux deployment and an end-to-end analysis are still awaiting validation. Check [storage requirements](docs/INSTALL.md#storage-and-time) before installing.

<a name="release-notes"></a>

## 🏷️ Release notes

| Version | Date | Changes |
|---|---|---|
| **v0.1.2** | 29 Dec 2026 | `qc-assembly` now runs **MetaQUAST** by default after assembly and can also assess existing contigs. Traditional Chinese documentation is available. |
| **v0.1.1** | 28 Dec 2026 | Integrated taxonomy now uses **vConTACT3 3.1.6** and the **v230** reference database. Both are included in the default installation. |
| **v0.1.0** | 25 Dec 2026 | Initial development preview with the main workflow, standalone modules and installation guides in English and Chinese. |

[Full changelog](CHANGELOG.md)

<a name="workflow"></a>

## 🧬 Workflow

![MetaVirome workflow](docs/assets/metavirome-workflow.svg)

🖼️ [High-resolution PNG](docs/assets/metavirome-workflow.png) · [Editable SVG](docs/assets/metavirome-workflow.svg) · [Output layout](docs/OUTPUTS_AND_EMPTY_RESULTS.md)

<a name="instruction"></a>

## 🧭 Instruction

[![Input files](https://img.shields.io/badge/Input_files-147D77)](#before-you-install)
[![Installation profiles](https://img.shields.io/badge/Installation_profiles-42668B)](#choose-an-installation-profile)
[![First run](https://img.shields.io/badge/First_run-696390)](#preview-and-run)

### Before you install

Start with the files you have. The default workflow takes one assembled FASTA and one or more pairs of reads. If you have raw reads only, use the [standalone QC and assembly module](MetaVirome/qc_assembly/README.md) first. If you already have a vOTU catalog, go to the [module reference](#command-reference) to run individual analyses.

| Input | What to supply |
|---|---|
| Assembly | One uncompressed `.fa` or `.fasta` file. Use unique sequence identifiers. |
| Reads | A directory containing paired, non-empty `.fastq` or `.fq` files, optionally gzip-compressed. Only files at the top level are scanned. |
| Output | A writable directory for this run. Use a separate directory for a different assembly or parameter set. |
| Optional MAGs | An absolute path to a directory of metagenome-assembled genomes from the same dataset. Select the MAG profile before installation. |

The [examples/reads](examples/reads) directory contains five samples, `Demo01` through `Demo05`. Each has one file per mate, for example `Demo01_R1.fastq.gz` and `Demo01_R2.fastq.gz`. The parser also recognizes `_R1_001` / `_R2_001` and `.1` / `.2`. Move unrelated FASTQ files out of the directory to avoid ambiguous pairs.

Use Linux x86_64 with Bash 4+, Git, Conda and access to the required repositories. Check that `flock`, `tee`, `sha256sum`, `awk`, `find`, `tar`, `gzip` and `wget` are available. On a cluster, use an allocated node with network access and storage shared with compute jobs. For a full installation, budget 100–150 GB for software, caches and temporary files plus at least 1 TB for databases. These estimates exclude analysis outputs.

### Choose an installation profile

| Goal | Setup options | Environments including core | Database targets |
|---|---|---:|---:|
| Default workflow on existing assemblies | `--profile main-run` (default) | 15 | 9 |
| Default workflow with custom MAG support | `--with-mags` | 16 | 10 |
| All modules, including standalone read QC and assembly | `--profile all` | 19 | 12 |

The installation profile controls available resources. It does not change which steps run. For a complete installation, select `--profile all` for setup and verification.

<a name="installation"></a>

## 📦 Installation

[Full installation guide](docs/INSTALL.md) · [简体中文](docs/INSTALL.zh-CN.md) · [繁體中文](docs/INSTALL.zh-TW.md) · [Storage estimates](docs/INSTALL.md#storage-and-time) · [Recovery](docs/INSTALL.md#recovery)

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

**Want to try the CLI before a large download?** [Install only the core](docs/INSTALL.md#try-core) and preview the download list. For separate disks, use the [staged installation](docs/INSTALL.md#staged-installation).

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

```mermaid
flowchart TD
    A["Choose storage"] --> B["One prefix"]
    A --> C["Separate paths"]
    B --> D["Run install.sh"]
    C --> E["Install core and preview"]
    E --> F["Set up tools and databases"]
    D --> G["Verify and activate"]
    F --> G
```

<a name="preview-and-run"></a>

## 🚀 Preview and run

🧪 [Try the sample data](examples/README.md) with five paired-end samples and three synthetic contigs (about 433 KiB total). Use the example to check file pairing and preview a run. The random sequences are not a positive control for virus detection.

Edit the three paths below. They refer to your own data. The example assumes that the core environment is active and both installation paths are exported.

```bash
ASSEMBLY="/path/to/contigs.fasta"
READS="/path/to/clean_reads"
OUT="/path/to/results"

MetaVirome main-run -i "$ASSEMBLY" -r "$READS" -o "$OUT" --plan-only
MetaVirome main-run -i "$ASSEMBLY" -r "$READS" -o "$OUT" --check-only
```

Read `$OUT/MetaVirome_plan.json` to confirm the selected steps and output paths. The second command checks resources. Neither command runs the analysis or verifies the biological contents of the input files. If both commands succeed, start the workflow with the same paths.

```bash
MetaVirome main-run -i "$ASSEMBLY" -r "$READS" -o "$OUT" -t 8
```

This example uses eight threads. Set `-t` to match the CPUs allocated to the job. The workflow runs modules sequentially. The directory numbers identify modules and do not specify execution order.

### Run a single module

Use `MetaVirome run` when you need one analysis. For example, after the default workflow produces a catalog, preview a separate mapping job without changing the original results.

```bash
MetaVirome run votus-mapping --help
MetaVirome run votus-mapping -i "$OUT/02_votus_cluster/vOTUs.fasta" -r "$READS" -o "${OUT}_mapping" --dry-run
```

Remove `--dry-run` to execute the module. MetaVirome adds `05_votu_mapping/` to the output root. If you supply a directory already named `05_votu_mapping`, the module uses it directly.

### Assess assemblies with MetaQUAST

The standalone `qc-assembly` command uses the environment included in `--profile all`. If you installed the default profile, activate MetaVirome and run the following from the repository root with the environment path set.

```bash
bash environments/install_environments.sh "$METAVIROME_CONDA_ENV_DIR" Virome-qc_assembly --skip-existing
```

Choose one command. With `-r`, MetaQUAST runs automatically after all samples finish assembly. Add `--no-metaquast` to skip assessment. With `-i`, MetaQUAST assesses an existing FASTA file or directory directly.

```bash
MetaVirome run qc-assembly -i examples/contigs.fasta -o assessment
MetaVirome run qc-assembly -r examples/reads -o assembly
```

Open `00_qc_assembly/metaquast/report.html` under the chosen output root or use `report.tsv` to compare total length, N50 and contig counts across assemblies. Reference search and downloads are disabled. The `--metaquast-min-contig` threshold defaults to 500 bp and affects statistics only. Input FASTA files remain unchanged.

<a name="parameters"></a>

## 🎛️ Parameters

| Main command option | Default | Meaning |
|---|---|---|
| `-i`, `--input_contigs` | Required | Assembly FASTA |
| `-r`, `--input_reads` | Required | Paired-read directory or a quoted expression such as `'A_R1.fq,A_R2.fq;B_R1.fq,B_R2.fq'` |
| `-o`, `--output_dir` | Required | Run directory |
| `-c`, `--conda_env_dir` | `METAVIROME_CONDA_ENV_DIR` | Parent of all tool environments |
| `-d`, `--db_dir` | `METAVIROME_DB_DIR` | Shared database root |
| `-t`, `--threads` | `8` | Thread budget per sequential module |
| `-m`, `--methods` | `all` | Support from at least two of three callers. `int` requires all three, `un` accepts any one. `vb`, `vs2` and `gn` select VIBRANT, VirSorter2 and geNomad, respectively. |
| `-l`, `--len` | `5000` | Minimum input length in bp for identification. Downstream modules retain their own thresholds. |
| `--checkv-provirus-policy` | `retain` | Keep whole contigs after evidence filtering. Alternatives are `trim` and `exclude`. |
| `--host-method` | `iphop` | Host prediction backend. The optional `phabox2` backend requires the full installation. |
| `-p`, `--provide_MAGs` | Omitted | Absolute path to optional MAGs |
| `--no-host-predictions` | Off | Skip host prediction. Omit MAG and host-method options when using this flag. |

**Two uses of `all`.** The installation flag `--profile all` installs all supported methods. The analysis flag `--methods all` selects the two-of-three consensus rule. Installing a larger profile never changes the default analysis.

### Preview and validation modes

| Command option | What happens |
|---|---|
| `download --plan` or `--dry-run` | Lists targets without installing them |
| `main-run --plan-only` or `--dry-run` | Writes `MetaVirome_plan.json` without checking tool or database readiness |
| `main-run --check-only` | Checks required resource paths and database state without writing workflow records |
| `run MODULE --dry-run` | Previews an individual module |
| `set_up_env --check-only` | Checks installed environments and writes validation reports |
| `download --check-only` | Checks existing database files and installation records |

If preflight fails before execution, correct the reported paths and retry. After execution starts, inspect `MetaVirome_execution.json`. Use `--resume` with the same configuration or select a new output directory. A successful run with no retained viruses records `completed-no-viruses`.

<a name="command-reference"></a>

## 💻 Command reference

📖 [Module reference (中文)](MetaVirome/README.md)

```bash
MetaVirome main-run --help
MetaVirome run --help
```

| Command under `MetaVirome run` | Reference |
|---|---|
| `qc-assembly` | [Read QC, assembly and MetaQUAST assessment](MetaVirome/qc_assembly/README.md) |
| `virus-identification` | [Virus identification](MetaVirome/virus_identification/README.md) |
| `votus-cluster` | [Filtering and clustering](MetaVirome/votus_cluster/README.md) |
| `virus-binning` | [Genome binning](MetaVirome/virus_binning/README.md) |
| `votus-tax-classification` | [Taxonomy](MetaVirome/taxonomy_classification/README.md) |
| `votus-lifestyle-prediction` | [Lifestyle](MetaVirome/lifestyle_prediction/README.md) |
| `votus-mapping` | [Read mapping and abundance](MetaVirome/votus_mapping/README.md) |
| `votus-diversity` | [Population diversity](MetaVirome/votus_diversity/README.md) |
| `votus-AMG` | [Candidate metabolic genes](MetaVirome/votus_amg/README.md) |
| `votus-host-prediction` | [Host prediction](MetaVirome/host_prediction/README.md) |
| `votus-anti-defense` | [Anti-defense annotation](MetaVirome/votus_anti_defense/README.md) |

Aliases include `setup-env` for `set_up_env`, and `votus-amg` for `votus-AMG`. Use `--help` after any command for its options.

<a name="output-guide"></a>

## 📊 Output guide

Start with `MetaVirome_execution.json` in the output root. Check `status` and `completed_modules` before opening downstream tables. The files below are relative to `$OUT` and reflect a default run that retained viruses.

| Question | File or directory |
|---|---|
| Which contigs passed the caller consensus? | `01_virus_identification/consensus/final_virus_contigs.fasta` |
| What did the initial quality filter remove? | `02_votus_cluster/checkv_filter/filter_summary.tsv` |
| Which sequences represent the vOTUs? | `02_votus_cluster/vOTUs.fasta` |
| Which sequences belong to each cluster? | `02_votus_cluster/vOTU_clusters.tsv` |
| What is the quality of each representative? | `02_votus_cluster/vOTUs_quality_summary.tsv` |
| What taxonomic and lifestyle predictions are available? | `03_taxonomy_classification/vOTU_taxonomy.tsv` and `04_lifestyle_prediction/vOTU_lifestyle.tsv` |
| How abundant is each vOTU across samples? | `05_votu_mapping/vOTU_abundance_rpkm_tpm.tsv` |
| How were contigs binned? | `06_virus_binning/vRhyme_binning_summary.tsv` |
| Where are the diversity results and logs? | `07_votu_diversity/` |
| Which auxiliary metabolic genes were predicted? | `08_votus_amg/vOTUs_AMGs.tsv` |
| Which hosts were predicted? | `09_votus_host_prediction/vOTU_host_predictions.tsv` for the default backend |
| Where is the per-vOTU anti-defense summary? | `10_votus_anti_defense/02_summary/vOTU_antidefense_summary.tsv` |

**Two quality assessments.** Before clustering, MetaVirome excludes `Not-determined` records and applies the configured evidence filters. The final CheckV table describes the selected representatives. Its rows need not match the initial table.

**Two mapping steps.** Contig mapping provides coverage for binning. The BAM files under `05_votu_mapping/bam/` use the final vOTU catalog and support diversity analysis. These files have different reference sequences. See [output layout and empty results](docs/OUTPUTS_AND_EMPTY_RESULTS.md).

<a name="troubleshooting"></a>

## 🔧 Troubleshooting

| What you see | What to check |
|---|---|
| `MetaVirome: command not found` | Activate the core environment and run `command -v MetaVirome`. Confirm that the executable belongs to the intended installation. |
| Missing environment or database | Check the exported paths in this shell. Compare the profile used for setup with the requested module. Repeat the matching `--check-only` command. |
| Read pairing error | Confirm that both mates are present, non-empty and uniquely named in the top-level reads directory. |
| Interrupted installation | Check the first error in the installation log. Retain existing downloads and rerun the same setup command after correcting the cause. |
| Previous analysis records exist | Use `--resume` only with matching inputs, resources and parameters. For a changed analysis, choose a new output directory. `--force` can remove managed results. |
| `completed-no-viruses` | The workflow completed with no retained sequences. Inspect `stop_stage`, `reason` and `skipped_modules`. Missing downstream tables are expected in this case. |
| `failed` | Inspect `error` and the module logs before retrying. A failed module does not establish a biological absence. |
| `KeyboardInterrupt` | The run was interrupted, usually by Ctrl+C. Check `completed_modules` and `pending_modules` in `MetaVirome_execution.json` before restarting. |

<a name="citation"></a>

## 📑 Citation

> Chen, C. (2026). *MetaVirome* (version 0.1.2) [Computer software]. Westlake University. [GitHub repository](https://github.com/ChengzhuangChen/MetaVirome).

[![CITATION.cff](https://img.shields.io/badge/CITATION.cff-696390)](CITATION.cff)

For a reproducible methods section, record the Git commit, profile, software versions, database releases and any changes to defaults.

<a name="acknowledgement"></a>

## 🤝 Acknowledgement

We thank the developers and maintainers of the software and reference resources below.

[![Software papers](https://img.shields.io/badge/Software_papers-147D77)](#read-processing-and-assembly)
[![Reference databases](https://img.shields.io/badge/Reference_databases-42668B)](#reference-databases)

Please cite the tools and versions used in your analysis and report the database releases. The references below cover core tools, optional modules and underlying methods. For PhaBOX2, also cite PhaTYP for lifestyle prediction or CHERRY for host prediction, as applicable.

### Read processing and assembly

- **fastp** — Chen S et al. (2018). fastp: an ultra-fast all-in-one FASTQ preprocessor. *Bioinformatics* **34**, i884–i890. [DOI](https://doi.org/10.1093/bioinformatics/bty560)
- **MEGAHIT** — Li D et al. (2015). MEGAHIT: an ultra-fast single-node solution for large and complex metagenomics assembly via succinct de Bruijn graph. *Bioinformatics* **31**, 1674–1676. [DOI](https://doi.org/10.1093/bioinformatics/btv033)
- **SPAdes** — Bankevich A et al. (2012). SPAdes: a new genome assembly algorithm and its applications to single-cell sequencing. *Journal of Computational Biology* **19**, 455–477. [DOI](https://doi.org/10.1089/cmb.2012.0021)
- **metaSPAdes** — Nurk S et al. (2017). metaSPAdes: a new versatile metagenomic assembler. *Genome Research* **27**, 824–834. [DOI](https://doi.org/10.1101/gr.213959.116)
- **MetaQUAST** — Mikheenko A, Saveliev V, Gurevich A. (2016). MetaQUAST: evaluation of metagenome assemblies. *Bioinformatics* **32**, 1088–1090. [DOI](https://doi.org/10.1093/bioinformatics/btv697)

### Virus identification, quality assessment and clustering

- **VIBRANT** — Kieft K, Zhou Z, Anantharaman K (2020). VIBRANT: automated recovery, annotation and curation of microbial viruses, and evaluation of viral community function from genomic sequences. *Microbiome* **8**, 90. [DOI](https://doi.org/10.1186/s40168-020-00867-0)
- **VirSorter2** — Guo J et al. (2021). VirSorter2: a multi-classifier, expert-guided approach to detect diverse DNA and RNA viruses. *Microbiome* **9**, 37. [DOI](https://doi.org/10.1186/s40168-020-00990-y)
- **geNomad** — Camargo AP et al. (2024). Identification of mobile genetic elements with geNomad. *Nature Biotechnology* **42**, 1303–1312. [DOI](https://doi.org/10.1038/s41587-023-01953-y)
- **CheckV** — Nayfach S et al. (2021). CheckV assesses the quality and completeness of metagenome-assembled viral genomes. *Nature Biotechnology* **39**, 578–585. [DOI](https://doi.org/10.1038/s41587-020-00774-7)
- **vRhyme** — Kieft K et al. (2022). vRhyme enables binning of viral genomes from metagenomes. *Nucleic Acids Research* **50**, e83. [DOI](https://doi.org/10.1093/nar/gkac341)
- **MMseqs2** — Steinegger M, Söding J (2017). MMseqs2 enables sensitive protein sequence searching for the analysis of massive data sets. *Nature Biotechnology* **35**, 1026–1028. [DOI](https://doi.org/10.1038/nbt.3988)

### Read mapping and abundance

- **Bowtie 2** — Langmead B, Salzberg SL (2012). Fast gapped-read alignment with Bowtie 2. *Nature Methods* **9**, 357–359. [DOI](https://doi.org/10.1038/nmeth.1923)
- **SAMtools** — Li H et al. (2009). The Sequence Alignment/Map format and SAMtools. *Bioinformatics* **25**, 2078–2079. [DOI](https://doi.org/10.1093/bioinformatics/btp352)
- **SAMtools update** — Danecek P et al. (2021). Twelve years of SAMtools and BCFtools. *GigaScience* **10**, giab008. [DOI](https://doi.org/10.1093/gigascience/giab008)
- **CoverM** — Aroney STN et al. (2025). CoverM: read alignment statistics for metagenomics. *Bioinformatics* **41**, btaf147. [DOI](https://doi.org/10.1093/bioinformatics/btaf147)

### Sequence searches and taxonomy

- **DIAMOND** — Buchfink B, Xie C, Huson DH (2015). Fast and sensitive protein alignment using DIAMOND. *Nature Methods* **12**, 59–60. [DOI](https://doi.org/10.1038/nmeth.3176)
- **DIAMOND v2** — Buchfink B, Reuter K, Drost HG (2021). Sensitive protein alignments at tree-of-life scale using DIAMOND. *Nature Methods* **18**, 366–368. [DOI](https://doi.org/10.1038/s41592-021-01101-x)
- **BLAST+** — Camacho C et al. (2009). BLAST+: architecture and applications. *BMC Bioinformatics* **10**, 421. [DOI](https://doi.org/10.1186/1471-2105-10-421)
- **HMMER3** — Eddy SR (2011). Accelerated Profile HMM Searches. *PLOS Computational Biology* **7**, e1002195. [DOI](https://doi.org/10.1371/journal.pcbi.1002195)
- **vConTACT3** — Bolduc B et al. (2025). Machine learning enables scalable and systematic hierarchical virus taxonomy. *Nature Biotechnology*. [DOI](https://doi.org/10.1038/s41587-025-02946-9) · [Database v230](https://doi.org/10.5281/zenodo.15598380)

### Lifestyle and host prediction

- **DeePhage** — Wu S et al. (2021). DeePhage: distinguishing virulent and temperate phage-derived sequences in metavirome data with a deep learning approach. *GigaScience* **10**, giab056. [DOI](https://doi.org/10.1093/gigascience/giab056)
- **PhaBOX2** — Shang J et al. (2026). PhaBOX2: an enhanced web server for discovering and analyzing viral contigs in metagenomic data. *Nucleic Acids Research* **54**, W169–W176. [DOI](https://doi.org/10.1093/nar/gkag382)
- **PhaTYP** — Shang J, Tang X, Sun Y (2023). PhaTYP: predicting the lifestyle for bacteriophages using BERT. *Briefings in Bioinformatics* **24**, bbac487. [DOI](https://doi.org/10.1093/bib/bbac487)
- **CHERRY** — Shang J, Sun Y (2022). CHERRY: a Computational metHod for accuratE pRediction of virus–pRokarYotic interactions using a graph encoder–decoder model. *Briefings in Bioinformatics* **23**, bbac182. [DOI](https://doi.org/10.1093/bib/bbac182)
- **iPHoP** — Roux S et al. (2023). iPHoP: An integrated machine learning framework to maximize host prediction for metagenome-derived viruses of archaea and bacteria. *PLOS Biology* **21**, e3002083. [DOI](https://doi.org/10.1371/journal.pbio.3002083)
- **GTDB-Tk** — Chaumeil PA et al. (2020). GTDB-Tk: a toolkit to classify genomes with the Genome Taxonomy Database. *Bioinformatics* **36**, 1925–1927. [DOI](https://doi.org/10.1093/bioinformatics/btz848)
- **GTDB-Tk v2** — Chaumeil PA et al. (2022). GTDB-Tk v2: memory friendly classification with the genome taxonomy database. *Bioinformatics* **38**, 5315–5316. [DOI](https://doi.org/10.1093/bioinformatics/btac672)

### Population diversity and functional annotation

- **MetaPop** — Gregory AC et al. (2022). MetaPop: a pipeline for macro- and microdiversity analyses and visualization of microbial and viral metagenome-derived populations. *Microbiome* **10**, 49. [DOI](https://doi.org/10.1186/s40168-022-01231-0)
- **DRAM-v** — Shaffer M et al. (2020). DRAM for distilling microbial metabolism to automate the curation of microbiome function. *Nucleic Acids Research* **48**, 8883–8900. [DOI](https://doi.org/10.1093/nar/gkaa621)
- **DefenseFinder** — Tesson F et al. (2022). Systematic and quantitative view of the antiviral arsenal of prokaryotes. *Nature Communications* **13**, 2561. [DOI](https://doi.org/10.1038/s41467-022-30269-9)
- **AntiDefenseFinder** — Tesson F et al. (2025). Exploring the diversity of anti-defense systems across prokaryotes, phages and mobile genetic elements. *Nucleic Acids Research* **53**, gkae1171. [DOI](https://doi.org/10.1093/nar/gkae1171)

### Reference databases

We thank the teams behind [NCBI RefSeq](https://www.ncbi.nlm.nih.gov/refseq/), [VOGDB](https://vogdb.org/), [ICTV](https://ictv.global/msl) and [GTDB](https://gtdb.ecogenomic.org/) for maintaining the reference data and taxonomies used by these workflows. See the [resource guide](docs/INSTALL.md#sources-and-citation) and [third-party notices](THIRD_PARTY_NOTICES.md).

<a name="contact"></a>

## 📬 Contact

**Chengzhuang Chen** · School of Engineering, Westlake University · [chengzhuangchen@gmail.com](mailto:chengzhuangchen@gmail.com)

[![Open a GitHub issue](https://img.shields.io/badge/Open_a_GitHub_issue-42668B)](https://github.com/ChengzhuangChen/MetaVirome/issues/new/choose)

For installation problems or unexpected outputs, include the version, operating system, profile, redacted command and first error message. Do not attach private samples or credentials.

<a name="project-information"></a>

## 📋 Project information

[![Changelog](https://img.shields.io/badge/Changelog-147D77)](CHANGELOG.md)
[![Contributing](https://img.shields.io/badge/Contributing-42668B)](CONTRIBUTING.md)
[![MIT license](https://img.shields.io/badge/MIT_license-696390)](LICENSE)

Original MetaVirome code is released under the [MIT license](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md) for separate terms covering upstream code and assets.

<p align="right"><a href="#metavirome">↑ Back to top</a></p>
