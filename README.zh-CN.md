<h1 align="center">
  <a name="metavirome"></a>
  <img src="docs/assets/metavirome-wordmark.svg" alt="MetaVirome" width="480">
</h1>

<p align="center">
  <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/version-v0.1.2-147D77" alt="MetaVirome v0.1.2"></a>
  <a href="docs/INSTALL.zh-CN.md"><img src="https://img.shields.io/badge/Linux-x86__64-42668B" alt="Linux x86_64"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-696390" alt="MIT 许可"></a>
  <a href="https://github.com/ChengzhuangChen/MetaVirome/actions/workflows/ci.yml"><img src="https://github.com/ChengzhuangChen/MetaVirome/actions/workflows/ci.yml/badge.svg?branch=master" alt="打包与命令行检查"></a>
</p>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong> · <a href="README.zh-TW.md">繁體中文</a>
</p>

<p align="center">
  <strong>Chengzhuang Chen</strong> · School of Engineering, Westlake University<br>
  <a href="mailto:chengzhuangchen@gmail.com">chengzhuangchen@gmail.com</a> · Dec 2026
</p>

MetaVirome 是面向 Linux x86_64 的模块化宏病毒组分析工具。主流程以组装序列和双端 reads 为输入，构建病毒操作分类单元（vOTU）目录，汇总质量、丰度、分类、多样性和功能预测结果。11 个模块也可独立运行。

| 🚀 快速上手 | 🧬 分析流程 | 📚 文档与支持 |
| :--- | :--- | :--- |
| [快速安装](#安装) | [工作流程图](#分析流程) | [更新说明](#更新说明) |
| [完整安装指南](docs/INSTALL.zh-CN.md) | [命令与功能](#命令与功能) | [常见问题](#常见问题) |
| [首次运行](#首次运行) | [参数与检查](#参数与检查) | [引用与许可](#引用与许可) |
| [独立模块示例](#独立模块示例) | [结果速查](#结果速查) | [致谢](#致谢) · [联系作者](#联系作者) · [项目信息](#项目信息) |

> [!NOTE]
> **开发预览版。** 全新 Linux 部署和端到端分析仍待验证。安装前请先核对[存储空间需求](docs/INSTALL.zh-CN.md#空间和时间估算)。

<a name="更新说明"></a>

## 🏷️ 更新说明

| 版本 | 日期 | 更新内容 |
|---|---|---|
| **v0.1.2** | 2026-12-29 | `qc-assembly` 新增 **MetaQUAST**，默认在组装完成后自动评估，也可直接读取已有 contigs。新增繁体中文文档。 |
| **v0.1.1** | 2026-12-28 | 整合分类现采用 **vConTACT3 3.1.6** 和 **v230** 参考数据库，默认安装流程已包含两者。 |
| **v0.1.0** | 2026-12-25 | 初始开发阶段，提供主流程、独立分析模块和中英文安装指南。 |

[完整更新日志](CHANGELOG.md)

<a name="分析流程"></a>

## 🧬 分析流程

![MetaVirome workflow](docs/assets/metavirome-workflow.svg)

图中分支表示数据依赖，`main-run` 按顺序执行。质控与组装为独立可选步骤。

🖼️ [高清 PNG](docs/assets/metavirome-workflow.png) ·
[可编辑 SVG](docs/assets/metavirome-workflow.svg) ·
[图形文件说明](docs/VISUALS.md)

<a name="安装"></a>

## 📦 安装

[![中文安装指南](https://img.shields.io/badge/INSTALL.zh--CN.md-147D77)](docs/INSTALL.zh-CN.md)
[![英文安装指南](https://img.shields.io/badge/INSTALL.md-42668B)](docs/INSTALL.md)

先选择功能范围。默认主流程使用已组装的 contigs 和双端 reads，共 15 个环境。需要额外的 MAG 支持时，安装时加 `--with-mags`。需要独立质控组装或全部可选方法时，安装时加 `--profile all`，共 19 个环境。完整安装建议预留 100–150 GB 软件空间和至少 1 TB 数据库空间，实际用量待 Linux 实测。

[空间和时间估算](docs/INSTALL.zh-CN.md#空间和时间估算) · [故障恢复](docs/INSTALL.zh-CN.md#故障恢复)

### 1. 检查安装位置

在 Linux x86_64 服务器上加载 Conda，进入有足够空间和写入权限的目录。已有源码时，进入 MetaVirome 项目根目录并跳过前两行。以下步骤请在同一个 Bash 终端完成。

默认将 `MetaVirome-install/` 放在源码目录旁边。要换盘，请在预检前把 `PREFIX` 改成目标目录的绝对路径。预检不创建安装目录，也不下载文件。

```bash
git clone https://github.com/ChengzhuangChen/MetaVirome.git
cd MetaVirome
PREFIX="$(dirname "$PWD")/MetaVirome-install"
bash install.sh --prefix "$PREFIX" --stage preflight
```

看到 `DEPLOYMENT_STATUS=PREFLIGHT_OK` 后，再核对个人配额。默认安装包含约 **299 GB** 的 iPHoP 下载。

**只想先试用命令？** [仅安装核心环境](docs/INSTALL.zh-CN.md#try-core)，可预览下载清单。软件和数据库分盘存放时，改用[分步安装](docs/INSTALL.zh-CN.md#step-1获取源码并设置路径)。

### 2. 按需安装

默认主流程直接运行下方命令。需要包含 `qc-assembly` 的全部模块时，在末尾加 `--profile all`。只需在默认主流程中增加自定义 MAG 支持时，加 `--with-mags`。

```bash
bash install.sh --prefix "$PREFIX"
```

### 3. 激活并确认版本

安装成功并显示 `DEPLOYMENT_STATUS=VALIDATED` 后，再执行以下命令。

```bash
source "$PREFIX/activate_metavirome.sh" && MetaVirome --version
```

应显示 `0.1.2`。请保存安装结束时打印的完整 `source` 命令。下次登录只需加载 Conda，再执行这条命令，无需重新安装。

<a name="首次运行"></a>

## 🚀 首次运行

🧪 [试用示例数据](examples/README.md#简体中文)。5 个双端测序样本和 3 条模拟 contigs 共约 433 KiB，适合检查文件配对和预览运行计划。随机序列不能作为病毒检出的阳性对照。

主流程需要一个已组装的 `.fa` 或 `.fasta` 文件，以及一个包含双端 reads 的目录。若只有原始 reads，先阅读[独立质控和组装说明](MetaVirome/qc_assembly/README.md)。若已有 vOTU 代表序列，可直接选择独立模块。

程序只扫描 reads 目录第一层，支持 `.fastq`、`.fq` 和对应的 gzip 压缩文件。[examples/reads](examples/reads) 目录包含 `Demo01` 至 `Demo05` 共 5 个样本。每个样本应有唯一的一对非空文件，例如 `Demo01_R1.fastq.gz` 和 `Demo01_R2.fastq.gz`。程序也支持 `_R1_001` 与 `_R2_001`、`.1` 与 `.2`。

```bash
ASSEMBLY="/path/to/contigs.fasta"
READS="/path/to/clean_reads"
OUT="/path/to/results"
MetaVirome main-run -i "$ASSEMBLY" -r "$READS" -o "$OUT" --plan-only
MetaVirome main-run -i "$ASSEMBLY" -r "$READS" -o "$OUT" --check-only
```

先核对 `$OUT/MetaVirome_plan.json` 中的模块和目录，再查看资源检查结果。以上两条命令都不启动分析。确认无误后，按作业实际分配的 CPU 数量设置线程。

```bash
MetaVirome main-run -i "$ASSEMBLY" -r "$READS" -o "$OUT" -t 8
```

### 独立模块示例

若只想对已有 vOTU 目录重新计算丰度，可先预览独立任务。示例使用新的输出根目录，以保留原结果。

```bash
MetaVirome run votus-mapping --help
MetaVirome run votus-mapping -i "$OUT/02_votus_cluster/vOTUs.fasta" -r "$READS" -o "${OUT}_mapping" --dry-run
```

去掉 `--dry-run` 后才会执行。程序会在新目录下自动创建 `05_votu_mapping/`。

### 用 MetaQUAST 评估组装结果

`qc-assembly` 是独立命令。已安装 `--profile all` 的用户可以直接运行。若只安装了默认环境，请在激活 MetaVirome 并设置环境路径后，从项目根目录补装这个环境。

```bash
bash environments/install_environments.sh "$METAVIROME_CONDA_ENV_DIR" Virome-qc_assembly --skip-existing
```

已有 FASTA 时用 `-i` 跳过质控和组装。用 `-r` 从双端 reads 开始时，所有样本组装完成后会自动运行 MetaQUAST。若只需质控和组装，加上 `--no-metaquast`。以下命令二选一。

```bash
MetaVirome run qc-assembly -i examples/contigs.fasta -o assessment
MetaVirome run qc-assembly -r examples/reads -o assembly
```

在输出根目录下打开 `00_qc_assembly/metaquast/report.html`，或用 `report.tsv` 比较每个组装文件的总长度、N50 和 contig 数量。评估不搜索或下载参考基因组。`--metaquast-min-contig` 默认值为 500 bp，只影响统计，不修改原始 FASTA。

<a name="参数与检查"></a>

## 🎛️ 参数与检查

| 参数或命令 | 用途 |
|---|---|
| `-i`、`-r`、`-o` | 依次指定组装文件、配对 reads 和本次结果根目录 |
| `-c`、`-d` | 指定环境上级目录和数据库根目录，可由环境变量提供 |
| `-t`、`-l` | 默认 8 线程，鉴定输入长度下限默认 5,000 bp。下游模块各有阈值 |
| `--methods all` | 默认至少两种鉴定工具支持。`int` 要求三者一致，`un` 取并集。与安装选项 `--profile all` 含义不同 |
| `--checkv-provirus-policy` | 默认 `retain`，其他选项为 `trim`、`exclude` |
| `--host-method`、`-p` | 默认 iPHoP。可通过 `-p` 指定同批样本 MAG 目录的绝对路径。可选 PhaBOX2 需要完整安装 |
| `--no-host-predictions` | 跳过宿主预测，不能同时指定 MAG 或替代宿主预测方法 |
| `--plan-only`、`--check-only` | 主命令前者写计划，后者核查资源且不写运行记录。两者均不能替代真实样本测试 |
| `set_up_env --check-only`、`download --check-only` | 分别检查工具环境和数据库。已安装完整范围时两条命令都加 `--profile all` |

<a name="结果速查"></a>

## 📊 结果速查

先打开结果根目录的 `MetaVirome_execution.json`，检查 `status` 和 `completed_modules`。目录编号不代表执行顺序。

| 关注内容 | 主要结果文件或目录 |
|---|---|
| 病毒鉴定 | `01_virus_identification/consensus/final_virus_contigs.fasta` |
| vOTU 代表序列、聚类归属和质量 | `02_votus_cluster/` 下的 `vOTUs.fasta`、`vOTU_clusters.tsv` 和 `vOTUs_quality_summary.tsv` |
| 分类与生活方式 | `03_taxonomy_classification/vOTU_taxonomy.tsv` 和 `04_lifestyle_prediction/vOTU_lifestyle.tsv` |
| 样本丰度 | `05_votu_mapping/vOTU_abundance_rpkm_tpm.tsv` |
| 分箱与多样性 | `06_virus_binning/vRhyme_binning_summary.tsv` 和 `07_votu_diversity/` |
| 候选 AMG | `08_votus_amg/vOTUs_AMGs.tsv` |
| 默认宿主预测 | `09_votus_host_prediction/vOTU_host_predictions.tsv` |
| 抗防御系统汇总 | `10_votus_anti_defense/02_summary/vOTU_antidefense_summary.tsv` |

聚类前的 CheckV 过滤会排除 `Not-determined`，聚类后则重新评估代表序列质量。分箱前的比对使用病毒 contig，最终丰度和多样性分析使用 vOTU 代表序列。两批 BAM 的参考序列不同，不能直接混用。

<a name="常见问题"></a>

## 🔧 常见问题

- **找不到命令**。检查核心环境是否已激活，并用 `command -v MetaVirome` 核对实际路径。
- **安装中断**。保留日志和下载缓存，查看首个报错，修正原因后按原安装范围重试。
- **已有执行记录**。同一配置下使用 `--resume`。更换输入或参数时使用新目录。`--force` 会清理受管理的结果。
- **手动中断**。运行中按 Ctrl+C 后，执行记录会标记为 `failed`，错误类型为 `KeyboardInterrupt`。重新运行前，先查看 `MetaVirome_execution.json` 中的 `completed_modules` 和 `pending_modules`。
- **没有下游表格**。若状态为 `completed-no-viruses`，查看 `stop_stage`、`reason` 和 `skipped_modules`。若状态为 `failed`，先检查 `error` 和模块日志，不能据此认定没有病毒。

<a name="命令与功能"></a>

## 💻 命令与功能

📖 [各模块详细使用说明](MetaVirome/README.md)

```text
MetaVirome
├── set_up_env
├── download
├── main-run
└── run
    ├── qc-assembly
    ├── virus-identification
    ├── votus-cluster
    ├── votus-tax-classification
    ├── votus-lifestyle-prediction
    ├── votus-mapping
    ├── virus-binning
    ├── votus-diversity
    ├── votus-AMG
    ├── votus-anti-defense
    └── votus-host-prediction
```

当前已经建立命令层、主流程计划和十个默认模块串行执行、独立 Conda 环境执行器、统一数据库目录
规则、GTDB-Tk MAG 分类脚本，以及 VIBRANT、VirSorter2、geNomad 三工具病毒
鉴定、1-of-3 并集、2-of-3 共识和 3-of-3 交集模块。病毒鉴定支持安全的
`--resume`/`--force` 输出目录策略。vOTU 聚类模块已实现 CheckV 过滤、MMseqs2
聚类、标准 `vOTUs.fasta` 发布和代表序列 CheckV 质量评估。分类学模块支持
MetaVirome 多证据整合和 geNomad 独立模式；生活方式模块支持纯 Python DeePhage
和 PhaBOX2/PhaTYP，主流程默认使用 DeePhage。`votus-host-prediction` 默认使用
iPHoP，并自动解析 `Virome-iPHoP` 环境和 `iPHoP_db`；提供 MAG 后依次执行
GTDB-Tk `de_novo_wf`、`iphop add_to_db` 和 `iphop predict`。用户也可选择
`--method phabox2`，此时自动调用 `Virome-CHERRY` 环境和 `cherry_db`。
vOTU mapping 模块已实现 Bowtie2/SAMtools BAM 生成、flagstat 统计、并发样本调度及
CoverM RPKM/TPM 丰度表，并统一使用 `Virome-mapping` 环境。主流程先将 CheckV curated 病毒
contig 专门回贴并交给 `Virome-vRhyme`，再将 vMAG 与未分箱病毒合并后构建最终 vOTU。
vOTU 多样性模块会安全复用 mapping BAM，调用 MetaPop 完成微多样性、宏多样性和
可视化；vOTU AMG 模块通过 VirSorter2 `--prep-for-dramv` 和 DRAM-v annotate/distill
生成标准 AMG 结果。主流程默认执行 iPHoP 宿主预测，并在最后运行 AntiDefenseFinder
vOTU 抗防御系统鉴定。独立 `qc-assembly` 模块已实现 fastp 质控以及 MEGAHIT（默认）或
metaSPAdes 逐样本组装，默认使用 MetaQUAST 评估组装结果。所有已完成模块的
安全续跑会同时核对输入、参数、数据库目录清单、Conda 包记录、内置模型和步骤输出指纹；
有效的零病毒结果会明确记录为 `completed-no-viruses` 并跳过后续分析，不会再以
下游“输入为空”的方式报错。

`votus-anti-defense` 模块以核酸 `vOTUs.fasta` 调用 AntiDefenseFinder，保持不同
vOTU 为独立 replicon，并将系统、基因与 HMM 命中重新映射到原始 vOTU ID。该模块既可
独立运行，也作为 `main-run` 的默认最终步骤写入 `10_votus_anti_defense/`。

- [输出目录、零结果与旧结果恢复](docs/OUTPUTS_AND_EMPTY_RESULTS.md)
- [完整安装说明](docs/INSTALL.zh-CN.md)
- [架构设计](docs/architecture.md)
- [项目逻辑、参数与部署核查](docs/PROJECT_AUDIT.md)
- [质控与组装模块](MetaVirome/qc_assembly/README.md)
- [宿主预测模块](MetaVirome/host_prediction/README.md)
- [病毒鉴定模块](MetaVirome/virus_identification/README.md)
- [vOTU 聚类模块](MetaVirome/votus_cluster/README.md)
- [vOTU 分类学模块](MetaVirome/taxonomy_classification/README.md)
- [生活方式预测模块](MetaVirome/lifestyle_prediction/README.md)
- [vOTU 回贴与丰度模块](MetaVirome/votus_mapping/README.md)
- [病毒分箱模块](MetaVirome/virus_binning/README.md)
- [vOTU 多样性模块](MetaVirome/votus_diversity/README.md)
- [vOTU AMG 模块](MetaVirome/votus_amg/README.md)
- [vOTU 抗防御系统模块](MetaVirome/votus_anti_defense/README.md)

<a name="致谢"></a>

## 🤝 致谢

感谢 MetaVirome 所调用的软件开发者和数据库维护者。

[![软件原始论文](https://img.shields.io/badge/Software_papers-147D77)](#读段质控与组装)
[![数据库来源](https://img.shields.io/badge/Reference_databases-42668B)](docs/INSTALL.zh-CN.md#官方来源与引用)

以下列出主要软件、可选模块及其底层方法的论文。请按实际使用的工具和版本引用，并记录数据库版本与下载日期。使用 PhaBOX2 时，请同时引用所用模块的论文，生活方式预测对应 PhaTYP，宿主预测对应 CHERRY。

### 读段质控与组装

- **fastp** — Chen S et al. (2018). fastp: an ultra-fast all-in-one FASTQ preprocessor. *Bioinformatics* **34**, i884–i890. [DOI](https://doi.org/10.1093/bioinformatics/bty560)
- **MEGAHIT** — Li D et al. (2015). MEGAHIT: an ultra-fast single-node solution for large and complex metagenomics assembly via succinct de Bruijn graph. *Bioinformatics* **31**, 1674–1676. [DOI](https://doi.org/10.1093/bioinformatics/btv033)
- **SPAdes** — Bankevich A et al. (2012). SPAdes: a new genome assembly algorithm and its applications to single-cell sequencing. *Journal of Computational Biology* **19**, 455–477. [DOI](https://doi.org/10.1089/cmb.2012.0021)
- **metaSPAdes** — Nurk S et al. (2017). metaSPAdes: a new versatile metagenomic assembler. *Genome Research* **27**, 824–834. [DOI](https://doi.org/10.1101/gr.213959.116)
- **MetaQUAST** — Mikheenko A, Saveliev V, Gurevich A. (2016). MetaQUAST: evaluation of metagenome assemblies. *Bioinformatics* **32**, 1088–1090. [DOI](https://doi.org/10.1093/bioinformatics/btv697)

### 病毒识别、质量评估与聚类

- **VIBRANT** — Kieft K, Zhou Z, Anantharaman K (2020). VIBRANT: automated recovery, annotation and curation of microbial viruses, and evaluation of viral community function from genomic sequences. *Microbiome* **8**, 90. [DOI](https://doi.org/10.1186/s40168-020-00867-0)
- **VirSorter2** — Guo J et al. (2021). VirSorter2: a multi-classifier, expert-guided approach to detect diverse DNA and RNA viruses. *Microbiome* **9**, 37. [DOI](https://doi.org/10.1186/s40168-020-00990-y)
- **geNomad** — Camargo AP et al. (2024). Identification of mobile genetic elements with geNomad. *Nature Biotechnology* **42**, 1303–1312. [DOI](https://doi.org/10.1038/s41587-023-01953-y)
- **CheckV** — Nayfach S et al. (2021). CheckV assesses the quality and completeness of metagenome-assembled viral genomes. *Nature Biotechnology* **39**, 578–585. [DOI](https://doi.org/10.1038/s41587-020-00774-7)
- **vRhyme** — Kieft K et al. (2022). vRhyme enables binning of viral genomes from metagenomes. *Nucleic Acids Research* **50**, e83. [DOI](https://doi.org/10.1093/nar/gkac341)
- **MMseqs2** — Steinegger M, Söding J (2017). MMseqs2 enables sensitive protein sequence searching for the analysis of massive data sets. *Nature Biotechnology* **35**, 1026–1028. [DOI](https://doi.org/10.1038/nbt.3988)

### 读段比对与丰度

- **Bowtie 2** — Langmead B, Salzberg SL (2012). Fast gapped-read alignment with Bowtie 2. *Nature Methods* **9**, 357–359. [DOI](https://doi.org/10.1038/nmeth.1923)
- **SAMtools** — Li H et al. (2009). The Sequence Alignment/Map format and SAMtools. *Bioinformatics* **25**, 2078–2079. [DOI](https://doi.org/10.1093/bioinformatics/btp352)
- **SAMtools update** — Danecek P et al. (2021). Twelve years of SAMtools and BCFtools. *GigaScience* **10**, giab008. [DOI](https://doi.org/10.1093/gigascience/giab008)
- **CoverM** — Aroney STN et al. (2025). CoverM: read alignment statistics for metagenomics. *Bioinformatics* **41**, btaf147. [DOI](https://doi.org/10.1093/bioinformatics/btaf147)

### 序列检索与分类

- **DIAMOND** — Buchfink B, Xie C, Huson DH (2015). Fast and sensitive protein alignment using DIAMOND. *Nature Methods* **12**, 59–60. [DOI](https://doi.org/10.1038/nmeth.3176)
- **DIAMOND v2** — Buchfink B, Reuter K, Drost HG (2021). Sensitive protein alignments at tree-of-life scale using DIAMOND. *Nature Methods* **18**, 366–368. [DOI](https://doi.org/10.1038/s41592-021-01101-x)
- **BLAST+** — Camacho C et al. (2009). BLAST+: architecture and applications. *BMC Bioinformatics* **10**, 421. [DOI](https://doi.org/10.1186/1471-2105-10-421)
- **HMMER3** — Eddy SR (2011). Accelerated Profile HMM Searches. *PLOS Computational Biology* **7**, e1002195. [DOI](https://doi.org/10.1371/journal.pcbi.1002195)
- **vConTACT3** — Bolduc B et al. (2025). Machine learning enables scalable and systematic hierarchical virus taxonomy. *Nature Biotechnology*. [DOI](https://doi.org/10.1038/s41587-025-02946-9) · [Database v230](https://doi.org/10.5281/zenodo.15598380)

### 生活方式与宿主预测

- **DeePhage** — Wu S et al. (2021). DeePhage: distinguishing virulent and temperate phage-derived sequences in metavirome data with a deep learning approach. *GigaScience* **10**, giab056. [DOI](https://doi.org/10.1093/gigascience/giab056)
- **PhaBOX2** — Shang J et al. (2026). PhaBOX2: an enhanced web server for discovering and analyzing viral contigs in metagenomic data. *Nucleic Acids Research* **54**, W169–W176. [DOI](https://doi.org/10.1093/nar/gkag382)
- **PhaTYP** — Shang J, Tang X, Sun Y (2023). PhaTYP: predicting the lifestyle for bacteriophages using BERT. *Briefings in Bioinformatics* **24**, bbac487. [DOI](https://doi.org/10.1093/bib/bbac487)
- **CHERRY** — Shang J, Sun Y (2022). CHERRY: a Computational metHod for accuratE pRediction of virus–pRokarYotic interactions using a graph encoder–decoder model. *Briefings in Bioinformatics* **23**, bbac182. [DOI](https://doi.org/10.1093/bib/bbac182)
- **iPHoP** — Roux S et al. (2023). iPHoP: An integrated machine learning framework to maximize host prediction for metagenome-derived viruses of archaea and bacteria. *PLOS Biology* **21**, e3002083. [DOI](https://doi.org/10.1371/journal.pbio.3002083)
- **GTDB-Tk** — Chaumeil PA et al. (2020). GTDB-Tk: a toolkit to classify genomes with the Genome Taxonomy Database. *Bioinformatics* **36**, 1925–1927. [DOI](https://doi.org/10.1093/bioinformatics/btz848)
- **GTDB-Tk v2** — Chaumeil PA et al. (2022). GTDB-Tk v2: memory friendly classification with the genome taxonomy database. *Bioinformatics* **38**, 5315–5316. [DOI](https://doi.org/10.1093/bioinformatics/btac672)

### 群体多样性与功能注释

- **MetaPop** — Gregory AC et al. (2022). MetaPop: a pipeline for macro- and microdiversity analyses and visualization of microbial and viral metagenome-derived populations. *Microbiome* **10**, 49. [DOI](https://doi.org/10.1186/s40168-022-01231-0)
- **DRAM-v** — Shaffer M et al. (2020). DRAM for distilling microbial metabolism to automate the curation of microbiome function. *Nucleic Acids Research* **48**, 8883–8900. [DOI](https://doi.org/10.1093/nar/gkaa621)
- **DefenseFinder** — Tesson F et al. (2022). Systematic and quantitative view of the antiviral arsenal of prokaryotes. *Nature Communications* **13**, 2561. [DOI](https://doi.org/10.1038/s41467-022-30269-9)
- **AntiDefenseFinder** — Tesson F et al. (2025). Exploring the diversity of anti-defense systems across prokaryotes, phages and mobile genetic elements. *Nucleic Acids Research* **53**, gkae1171. [DOI](https://doi.org/10.1093/nar/gkae1171)

<a name="引用与许可"></a>

## 📑 引用与许可

> Chen, C. (2026). *MetaVirome* (version 0.1.2) [Computer software]. Westlake University. [GitHub](https://github.com/ChengzhuangChen/MetaVirome).

[![引用文件](https://img.shields.io/badge/CITATION.cff-696390)](CITATION.cff)

原创代码使用 [MIT](LICENSE)，第三方代码与权重见[第三方声明](THIRD_PARTY_NOTICES.md)。

<a name="联系作者"></a>

## 📬 联系作者

**Chengzhuang Chen** · 西湖大学工学院 · [chengzhuangchen@gmail.com](mailto:chengzhuangchen@gmail.com)

[![提交 GitHub 问题](https://img.shields.io/badge/Open_a_GitHub_issue-42668B)](https://github.com/ChengzhuangChen/MetaVirome/issues/new/choose)

反馈安装问题或异常结果时，请附上软件版本、操作系统、安装方案、脱敏后的命令和首条报错。请勿上传私有样本或登录凭据。

<a name="项目信息"></a>

## 📋 项目信息

[![更新日志](https://img.shields.io/badge/Changelog-147D77)](CHANGELOG.md)
[![贡献指南](https://img.shields.io/badge/Contributing-42668B)](CONTRIBUTING.md)
[![MIT 许可](https://img.shields.io/badge/MIT_license-696390)](LICENSE)

<p align="right"><a href="#metavirome">↑ 返回顶部</a></p>
