# MetaVirome

[English](README.md) · 简体中文 · [安装说明](docs/INSTALL.md) · [使用说明](MetaVirome/README.md)

![MetaVirome logo](docs/assets/metavirome-wordmark.svg)

**MetaVirome v0.1.0** · Dec 2026

**Chengzhuang Chen** · [chengzhuangchen@gmail.com](mailto:chengzhuangchen@gmail.com)<br>
School of Engineering, Westlake University


MetaVirome 是一个面向 64 位 Linux 的模块化宏病毒组分析平台，目前处于框架开发阶段。

## 分析流程

![MetaVirome workflow](docs/assets/metavirome-workflow.svg)

图中分支表示数据依赖，`main-run` 按顺序执行。质控与组装为独立可选步骤。

[可编辑 SVG](docs/assets/metavirome-workflow.svg) ·
[高清 PNG](docs/assets/metavirome-workflow.png) ·
[图形文件说明](docs/VISUALS.md)

## 安装

先选择功能范围。默认主流程使用已组装的 contigs 和双端 reads，共 15 个环境。需要额外的 MAG 支持时，两步都加 `--with-mags`。需要独立质控组装或全部可选方法时，两步都加 `--profile all`，共 19 个环境。完整安装建议预留 100–150 GB 软件空间和至少 1 TB 数据库空间，实际用量待 Linux 实测。


全部安装步骤统一在 [MetaVirome 完整安装说明](docs/INSTALL.md) 中提供，包含
自定义环境与数据库路径、全部环境、数据库容量与耗时、安装检查和故障恢复。
首次安装按教程 Step 1–4 顺序执行即可，不需要切换到其他安装文档。

```mermaid
flowchart LR
    A["获取源码与准备 Conda"] --> B["自定义 ENV_ROOT 和 DB_ROOT<br/>可以位于不同磁盘"]
    B --> C["安装核心环境"]
    C --> D["MetaVirome set_up_env"]
    D --> E["MetaVirome download<br/>自动准备与校验数据库"]
```

## 首次运行

将示例路径替换为实际路径。reads 目录中的文件按 `样本名_R1.fastq.gz` 和 `样本名_R2.fastq.gz` 配对。分盘安装后在当前终端执行以下命令。一体化安装用户加载生成的激活脚本即可设置两个变量。

```bash
export METAVIROME_CONDA_ENV_DIR="$ENV_ROOT"
export METAVIROME_DB_DIR="$DB_ROOT"
MetaVirome main-run -i /path/to/contigs.fasta -r /path/to/reads -o /path/to/results --check-only
```

检查通过后去掉 `--check-only` 才会开始运行。`--plan-only` 或 `--dry-run` 只写计划，不检查资源。执行记录见结果目录的 `MetaVirome_execution.json`。预检失败时修复资源后原样重试。已有分析记录请使用相同配置和 `--resume`，或选择新目录。

## 命令与功能

```text
MetaVirome
├── set_up_env
├── download
├── main-run
└── run
    ├── qc_assembly
    ├── virus-identification
    ├── votus-cluster
    ├── tax-classification
    ├── lifestyle-prediction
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
iPHoP，并自动解析 `Virome-host_prediction` 环境和 `iPHoP_db`；提供 MAG 后依次执行
GTDB-Tk `de_novo_wf`、`iphop add_to_db` 和 `iphop predict`。用户也可选择
`--method phabox2`，此时自动调用 `Virome-cherry` 环境和 `cherry_db`。
vOTU mapping 模块已实现 Bowtie2/samtools BAM 生成、flagstat 统计、并发样本调度及
CoverM RPKM/TPM 丰度表，并统一使用 `Virome-mapping` 环境。主流程先将 CheckV curated 病毒
contig 专门回贴并交给 `Virome-vRhyme`，再将 vMAG 与未分箱病毒合并后构建最终 vOTU。
vOTU 多样性模块会安全复用 mapping BAM，调用 MetaPop 完成微多样性、宏多样性和
可视化；vOTU AMG 模块通过 VirSorter2 `--prep-for-dramv` 和 DRAM-v annotate/distill
生成标准 AMG 结果。主流程默认执行 iPHoP 宿主预测，并在最后运行 AntiDefenseFinder
vOTU 抗防御系统鉴定。独立 `qc_assembly` 模块已实现 fastp 质控以及 MEGAHIT（默认）或
metaSPAdes 逐样本组装。所有已完成模块的
安全续跑会同时核对输入、参数、数据库目录清单、Conda 包记录、内置模型和步骤输出指纹；
有效的零病毒结果会明确记录为 `completed-no-viruses` 并跳过后续分析，不会再以
下游“输入为空”的方式报错。

`votus-anti-defense` 模块以核酸 `vOTUs.fasta` 调用 AntiDefenseFinder，保持不同
vOTU 为独立 replicon，并将系统、基因与 HMM 命中重新映射到原始 vOTU ID。该模块既可
独立运行，也作为 `main-run` 的默认最终步骤写入 `10_votus_anti_defense/`。

- [完整使用说明](MetaVirome/README.md)
- [输出目录、零结果与旧结果恢复](docs/OUTPUTS_AND_EMPTY_RESULTS.md)
- [完整安装说明](docs/INSTALL.md)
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

## 引用与许可

引用信息见 [CITATION.cff](CITATION.cff)。原创代码使用 [MIT](LICENSE)，第三方代码与权重见[第三方声明](THIRD_PARTY_NOTICES.md)。
