# MetaVirome 架构设计

**简体中文** · [繁體中文](architecture.zh-TW.md)

## 设计目标

MetaVirome 是一个面向 Linux 的模块化宏病毒组分析平台。完整流程负责组织步骤，
独立模块负责调用具体工具，二者共享环境、数据库、日志和输出目录约定。

本框架遵循以下设计：

- 顶层主流程与工具脚本分离；
- 每类工具使用独立 Conda 环境；
- 所有数据库从一个统一根目录解析；
- 每个分析阶段使用固定输出目录；
- 运行前集中校验输入和依赖。

MetaVirome 不使用拼接后的 `os.system` 命令。所有外部工具通过参数列表和
`conda run --prefix` 执行，并检查返回码、预期输出和步骤日志。

## 分层结构

```text
CLI
 ├── MetaVirome main-run
 └── MetaVirome run <module>
          │
          ▼
Workflow plan
 ├── 步骤拓扑和依赖
 ├── 编号输出目录
 └── MetaVirome_plan.json
          │
          ▼
Module adapter
 ├── 构造工具参数
 ├── 解析模块数据库
 └── 声明预期输出
          │
          ▼
CondaExecutor
 ├── conda run --prefix <env>
 ├── 统一日志
 ├── 命令 manifest
 └── 返回码和输出检查
          │
          ▼
External bioinformatics tool
```

## 默认主流程

```text
01 virus_identification -> 06 virus_binning -> 02 votus_cluster
                                                   │
                 ┌────────────┬────────────┬────────┼──────────┬──────────┐
                 ▼            ▼            ▼        ▼          ▼          ▼
              03 tax     04 lifestyle  05 mapping 08 AMG   09 host   10 anti-defense
                                             │
                                             ▼
                                        07 diversity
```

宿主预测属于默认主流程。未提供 MAG 时不运行 GTDB-Tk，iPHoP 直接使用基础模式并写入
`09_votus_host_prediction/`。提供 `--provide_MAGs` 时，执行分支固定为：

```text
02_votus_cluster/vOTUs.fasta
             +
      --provide_MAGs
             |
             v
GTDB-Tk de_novo_wf decorated trees
             |
             v
iphop add_to_db
             |
             v
09_votus_host_prediction  (mode=mag)
```

GTDB-Tk 命令在 `Virome-GTDB-Tk` 环境中执行；iPHoP 数据库构建和预测在
`Virome-iPHoP` 环境中执行。主流程在第一步前检查两个环境、`GTDB_R232_db`、
`iPHoP_db` 和 MAG 输入目录。任一步失败时后续宿主预测不会继续。

独立子命令采用同样的自动分支：`MetaVirome run votus-host-prediction` 未提供
`--mag_dir` 时运行 basic；提供 `--mag_dir` 时自动构建自定义 iPHoP 数据库；用户
提供现成 `--iphop-gtdb-dir` 时跳过 GTDB-Tk。`--method phabox2` 则调用保留的
PhaBOX2/CHERRY 逻辑，环境和数据库分别为 `Virome-CHERRY` 与 `cherry_db`。只有显式
传入 `--no-host-predictions` 才会从主流程中跳过宿主预测。

可选 PhaBOX2 MAG 宿主预测内部证据顺序为
`crispr_mag > prophage > trna_mag > kmer_mag`。
其中 k-mer 使用 CHERRY 的 5 个长度分层模型选择候选 MAG，再用病毒-MAG
蛋白比对及 GTDB species/genus/family 一致性复核；模型原始分数不作为最终
置信度。
默认主流程不运行组装；组装由
`MetaVirome run qc-assembly` 单独提供。该模块先使用 fastp 质控，再按用户选择调用
MEGAHIT（默认）或 metaSPAdes，并为每个样本发布独立 contig FASTA。所有样本完成组装后默认由 MetaQUAST 生成联合报告，可用 `--no-metaquast` 跳过。传入 `-i` 只评估已有 FASTA。

## 输出目录契约

```text
MetaVirome_output/
├── MetaVirome_plan.json
├── 01_virus_identification/
├── 02_votus_cluster/
├── 03_taxonomy_classification/
├── 04_lifestyle_prediction/
├── 05_votu_mapping/
├── 06_virus_binning/
│   ├── viral_contig_mapping/
│   ├── vrhyme_results/
│   ├── vRhyme_best_bins.membership.tsv
│   ├── vRhyme_best_bins.summary.tsv
│   ├── vRhyme_best_bins_fasta/
│   ├── viral_genome_catalog.fasta
│   ├── viral_genome_catalog_checkv.fasta
│   ├── viral_genome_catalog_genomes/
│   ├── viral_genome_catalog.membership.tsv
│   └── viral_genome_catalog.summary.tsv
├── 07_votu_diversity/
├── 08_votus_amg/
├── 09_votus_host_prediction/
│   ├── 01_custom_iphop_database/ # 仅 iPHoP MAG 增强模式
│   ├── 02_iphop_prediction/
│   └── logs/
├── 10_votus_anti_defense/
└── logs/
```

每个工具步骤至少应声明：输入、输出目录、环境、数据库、命令参数、依赖步骤、
日志文件和用于判断成功的预期输出。

## 统一数据库根目录

命令行只接收一个 `--db_dir /path/to/MetaVirome_db`。virus-identification 的
数据库路径由 `MetaVirome/config.py` 集中映射：

```text
MetaVirome_db/
├── VIBRANT_db/
├── VirSorter2_db/
├── geNomad_db/
├── checkv_db/
└── Tax_db/
```

VIBRANT 进一步使用 `VIBRANT_db/databases` 和 `VIBRANT_db/files`。VirSorter2
通过运行参数 `--db-dir` 显式读取 `VirSorter2_db`；geNomad 使用
`geNomad_db` 作为 end-to-end/annotate 的数据库位置。votus-tax-classification
默认同时使用 `Tax_db`、`vConTACT3_db` 和 `geNomad_db`。工具适配器不保存用户服务器的
绝对路径。

## virus-identification 内部步骤

`MetaVirome run virus-identification` 根据 `--methods` 选择工具，并依次在各自的
Conda 环境中执行：

```text
input contigs
        │
        ▼
统一长度过滤，最低 1000 bp (MetaVirome)
        │
        ├── VIBRANT       (Virome-VIBRANT)
        ├── VirSorter2    (Virome-VirSorter2)
        └── geNomad       (Virome-geNomad)
        │
        ▼
ID/序列映射与支持度统计 (MetaVirome)
        │
        ▼
final_virus_contigs.fasta
```

选择 `all` 时，原始 contig 至少得到 2 个工具支持才进入最终病毒集合；选择
`int` 时固定要求 3/3 支持，即取 VIBRANT、VirSorter2 和 geNomad 的严格交集；
选择 `un` 时要求至少 1/3 支持，即取三种结果的并集；选择单一工具时，支持
阈值也为 1。筛选阶段会识别三种工具
常见的标题后缀，并使用完整序列散列作为兜底映射。工具输出、支持矩阵、未匹配
标题和最终 FASTA 都保存在该模块自己的输出目录中。

`--virsorter-prep-for-dramv` 是默认关闭的可选开关。启用后，VirSorter2 额外
生成 DRAM-v FASTA 和 `viral-affi-contigs-for-dramv.tab`，MetaVirome 会把这两个
文件一并纳入步骤完成校验；未启用时不要求这些文件存在。

VirSorter2 直接从 `Virome-VirSorter2` Conda 环境调用 `virsorter run`，不使用
Singularity、Apptainer 或 SIF 镜像。

模块输出目录默认不可直接复用。`--resume` 要求运行记录中的配置、输入文件、
数据库目录清单、Conda `conda-meta` 包记录及内置模型状态与当前运行一致，并依据
步骤 JSON 状态跳过已完成步骤；`--force` 只清理
virus-identification 管理的固定子目录后重新执行。所有所需 Conda 环境会在第一
个耗时步骤启动前一次性检查。

完整主流程固定采用 `main-run-defaults` 参数 profile。独立
`virus-identification` 子命令可以覆盖 VIBRANT、VirSorter2 和 geNomad 的常用
高级参数，但这些覆盖项不会自动进入 `main-run`，从而保证默认分析流程稳定且
可复现。

当前 `main-run` 的实际分析顺序为：病毒鉴定、CheckV 初筛、病毒 contig 专用
mapping、vRhyme 分箱、vMAG 与未分箱病毒目录构建、最终 vOTU 聚类、分类学注释、
生活方式注释、最终 vOTU mapping、MetaPop vOTU 多样性分析、DRAM-v AMG 注释、默认
iPHoP 宿主预测，以及 AntiDefenseFinder 抗防御系统鉴定。启动第一步前会一次性检查这些
步骤的全部数据库、Conda 环境、DeePhage 模型和 AntiDefenseFinder
ADF 模型。十个默认分析模块均已接入；`MetaVirome_plan.json` 保存计划，
`MetaVirome_execution.json` 保存实际执行状态。`--plan-only` 只生成计划，不执行分析。

## votus-cluster 内部步骤

独立 `MetaVirome run votus-cluster` 仍接收病毒 FASTA 并完整执行 CheckV、过滤和
MMseqs2。主流程内部把它拆成两个可恢复阶段：先对 virus-identification 结果执行
CheckV curate，待 vRhyme 完成后再对病毒基因组目录执行最终 vOTU 聚类：

```text
identified viral FASTA
  -> CheckV initial assessment (Virome-CheckV)
  -> CheckV evidence filter (Virome-CheckV)
  -> curated viral contigs
  -> dedicated mapping and vRhyme binning
  -> binned + unbinned viral genome catalog
  -> MMseqs2 easy-cluster (Virome-MMseqs2)
  -> canonical vOTUs.fasta and cluster table
  -> CheckV vOTU assessment (Virome-CheckV)
```

CheckV 数据库由统一根目录自动解析为 `MetaVirome_db/checkv_db`。聚类前排除 `Not-determined`，并默认删除
`viral_genes == 0` 且具有宿主基因或被标记为 provirus 的序列，默认不设置完整度阈值。默认 MMseqs2 参数为 95% 一致性、85% target
覆盖度、cluster mode 2、E-value `1e-5` 并启用 cluster reassignment。

独立子命令允许基于 CheckV `quality_summary.tsv` 设置 completeness、contamination、
quality tier 和 viral-gene 过滤，也允许覆盖 MMseqs2 sensitivity、k-mer、identity
denominator、alignment length、cascaded clustering、memory split、database load 和
masking 参数。未显式设置的高级 MMseqs2 参数不会传给工具。`main-run` 的计划元数据
始终保存原脚本默认 profile，不继承独立子命令的高级覆盖值。

模块在首个耗时步骤前检查全部环境和数据库。运行清单保存输入 SHA-256、完整参数、
步骤状态和结果路径；`--resume` 只接受相同输入与配置，任何上游重跑都会触发下游
模块所属旧结果的定向清理。标准下游文件固定为输出根目录中的 `vOTUs.fasta`。

## votus-mapping 内部步骤

`MetaVirome run votus-mapping` 接收 `vOTUs.fasta` 和一个或多个双端 reads 样本，
全部工具统一在 `Virome-mapping` 环境中执行：

`--input_reads/-r` 推荐指向一个 reads 目录。程序仅扫描目录顶层，严格配对
`*_R1.fastq[.gz]` 与 `*_R2.fastq[.gz]`，并在首个工具启动前报告孤立、重复、空文件
或无法识别的 FASTQ。

```text
vOTUs.fasta -> bowtie2-build
paired reads -> Bowtie2 -> SAMtools coordinate sort -> BAM/BAI/flagstat
all verified BAMs -> CoverM contig -> vOTU_abundance_rpkm_tpm.tsv
```

每个样本是一个独立步骤，因此相同配置下可按样本安全续跑；索引有效时，只重跑
失效的样本 BAM，之后重新生成 CoverM 汇总表。多个样本可在总线程预算内并发处理，
Bowtie2 输出通过管道直接交给 samtools sort，不落盘中间 SAM。Bowtie2 索引同时兼容 `.bt2` 和
`.bt2l`，索引清单验证 6 个组成文件。大体积 FASTQ 和 BAM 使用文件大小与修改时间
指纹，避免续跑检查再次完整读取；vOTU FASTA、丰度表和常规小文件使用 SHA-256。
该模块不解析 `MetaVirome_db`，主流程第 5 步输出目录固定为 `05_votu_mapping/`。
主流程保持参考脚本的分析参数：Bowtie2 `--very-sensitive`、samtools sort 每线程
内存 `4G`、CoverM `--methods rpkm tpm`；样本调度和无中间 SAM 管道只优化执行方式，
不改变分析阈值。独立子命令可覆盖 Bowtie2 配对、得分、裁剪、索引和 CoverM
read/pair 过滤参数。

## votus-diversity 内部步骤

`MetaVirome run votus-diversity` 调用 `Virome-MetaPop` 环境，不解析数据库。主流程直接复用
`05_votu_mapping` 的 BAM、运行记录和 `samples.tsv`：

```text
02_votus_cluster/vOTUs.fasta
  + 05_votu_mapping/bam/*.sorted.bam
  + paired FASTQ library counts
        -> verify mapping provenance and BAM reference IDs/lengths
        -> stage MetaPop BAM and reference directories
        -> MetaPop preprocessing
        -> microdiversity + macrodiversity + visualization
        -> 07_votu_diversity/metapop_results/MetaPop/
```

MetaPop 当前源码将 `--reference` 作为 FASTA 目录处理，因此 MetaVirome 自动创建单文件
reference 目录，并把输入规范化为大写、每条完整序列占一行的暂存 FASTA。规范化前后
的序列 ID 和长度必须完全一致，原始文件不会被修改。full/macro 模式默认分别统计 R1/R2
FASTQ records，并以两端之和作为 library count；也允许用户提供无表头两列
`--norm-file`。micro/preprocess 模式不要求归一化。运行前检查全部外部程序、官方要求
的 Python/R packages、SAMtools/bcftools 版本、BAM quickcheck 和 BAM/FASTA reference
完全一致性。受控工具
包装器会为内部 mpileup 补建 FASTA index，并记录 SAMtools、BCFtools、Prodigal 和
Rscript 的任何非零退出。只有当前分析模式对应的关键结果表和请求的可视化通过检查后，
运行才会标记为完成。

独立子命令支持显式 BAM、mapping 目录、样本清单/正则筛选，以及 MetaPop 的 read
过滤、SNP、微多样性、宏多样性和可视化参数。主流程固定使用完整分析和 MetaPop
当前源码默认阈值。输出与其他模块一样采用配置及资源指纹约束的 `--resume/--force`
策略。

## virus-binning 内部步骤

`MetaVirome run virus-binning` 使用 `Virome-vRhyme` 环境，不需要 MetaVirome 数据库。主流程
使用 CheckV curated、尚未执行物种聚类的病毒 contig，并在分箱目录内生成专用 BAM：

```text
02_votus_cluster/checkv_filter/filtered_viruses.fasta
        -> 06_virus_binning/viral_contig_mapping/bam/*.sorted.bam
        -> vRhyme coverage and sequence-feature binning
        -> best iteration and protein-redundancy filtering
        -> retain one multi-record FASTA per vMAG/unbinned genome
        -> short-link analysis catalog (10 Ns)
        -> long-link CheckV catalog (1500 Ns)
        -> final representative selection
        -> final CheckV on matching long-link representatives
        -> 02_votus_cluster/vOTUs.fasta
```

BAM header 的 reference ID 和 reference length 必须与 vRhyme 输入 FASTA 完全一致。独立子命令
保留 vRhyme 官方冗余蛋白阈值 50，主流程采用较保守的 5；独立子命令还可改用原生
coverage table，并开放
coverage、模型、网络聚类和 bin 过滤参数。原始动态编号结果保存在
`vrhyme_results/`，同时发布固定名称的 membership、summary 和 bin FASTA 目录。
默认 `contigs` 模式另发布逐基因组目录、短连接分析目录和长连接 CheckV 目录；`votus`
模式作为快速兼容模式。主流程的分箱专用 Bowtie2 回贴固定启用
`--no-unal --no-discordant`，但不会改变最终 `05_votu_mapping` 的丰度回贴参数。

独立 `virus-binning` 未显式提供 BAM 或 coverage table 时按以下规则解析：提供
`--input-reads` 则在 `Virome-mapping` 环境中针对当前输入 FASTA 生成专用 BAM；`votus`
模式未提供 reads 时，自动查找项目同级 `05_votu_mapping/bam`。非标准目录通过
`--votu-mapping-dir` 指定。所有 BAM 在 vRhyme 启动前仍需通过 reference ID 和长度校验。
每次成功运行都会写入原始结果完成清单；续跑时同时核对步骤指纹、动态结果表、
bin FASTA 清单和固定结果摘要，目录存在但内容缺失不会被误判为完成。

## votus-tax-classification 内部步骤

默认 `integrated` 模式由 MetaVirome 自行组织四类证据：

```text
02_votus_cluster/vOTUs.fasta
        │
        ▼
geNomad annotate：统一蛋白预测 + geNomad taxonomy
        │
        ├── RefSeq viral protein similarity (Virome-Tax)
        ├── marker VOG HMM evidence       (Virome-Tax)
        ├── vConTACT3 v230 predictions    (Virome-vConTACT3)
        └── geNomad lineage               (Virome-geNomad)
        │
        ▼
MetaVirome evidence normalization and deterministic selection
        │
        ▼
03_taxonomy_classification/vOTU_taxonomy.tsv
```

`genomad` 单方法模式只保留 geNomad annotate 和 MetaVirome 标准结果发布两个步骤。

## votus-lifestyle-prediction 内部步骤

输入固定为 `02_votus_cluster/vOTUs.fasta`，主流程默认采用 DeePhage：

```text
02_votus_cluster/vOTUs.fasta
        │
        ├── deephage：纯 Python DeePhage + 四个原始 Keras 模型
        │              (Virome-DeePhage)
        │
        └── phatyp：phabox2 --task phatyp
                       (Virome-PhaBOX2 + phabox2_db)
        │
        ▼
MetaVirome ID/标签/数量完整性检查
        │
        ▼
04_lifestyle_prediction/vOTU_lifestyle.tsv
```

两种方法均先保留原始结果，然后发布相同字段的规范表。PhaTYP 对低于 `--len`
阈值的记录标记为 `below_minimum_length`；达到阈值却没有预测结果时视为错误。
主流程 profile 固定保存 DeePhage `cutoff=0.4`、batch size `128` 和模型校验策略。

## votus-AMG 内部步骤

`MetaVirome run votus-AMG` 的默认输入是最终 `02_votus_cluster/vOTUs.fasta`。由于
DRAM-v 的 FASTA 和 `viral-affi-contigs-for-dramv.tab` 必须来自同一套 VirSorter2
处理结果，主流程不会自动复用聚类前的 affi 表：

```text
02_votus_cluster/vOTUs.fasta
        -> VirSorter2 --prep-for-dramv
        -> final-viral-combined-for-dramv.fa + viral-affi-contigs-for-dramv.tab
        -> DRAM-v.py annotate
        -> DRAM-v.py distill
        -> 08_votus_amg/vOTUs_AMGs.tsv
```

DRAM-v 步骤使用 `Virome-DRAM-v` 环境和 `MetaVirome_db/dram_db`；自动准备输入时额外调用
`Virome-VirSorter2` 环境和 `MetaVirome_db/VirSorter2_db`。独立子命令允许显式提供
已经匹配的 VirSorter2 DRAM-v 输入，从而跳过准备步骤。运行状态只有在 annotations
包含 `auxiliary_score` 且非空 `amg_summary.tsv` 通过检查后才会标记为完成。

## votus-anti-defense 内部步骤

该模块接收最终核酸 `vOTUs.fasta`，不复用其他步骤预测的蛋白，避免蛋白 ID、坐标或
replicon 边界不一致：

```text
vOTUs.fasta
    -> 运行时与模型预检
    -> 安全临时 replicon ID + vOTU_id_map.tsv
    -> DefenseFinder --antidefensefinder-only --db-type gembase
    -> Pyrodigal 蛋白、systems、genes、HMM hits
    -> 原始 vOTU ID 与核酸坐标回填
    -> vOTU_antidefense_summary.tsv
```

环境固定解析为 `Virome-AntiDefenseFinder`，模型固定解析为
`MetaVirome_db/antidefense-finder_db`。默认 `coverage=0.4` 并保留模型 GA cutoff；
HMM-only 命中与满足 MacSyFinder 完整系统规则的结果分开发布。该模块采用与其他独立模块
相同的运行清单、资源指纹、`--resume`、`--force` 和逐步骤英文日志策略。它既可独立运行，
也作为 `main-run` 默认最终步骤读取 `02_votus_cluster/vOTUs.fasta`，并写入
`10_votus_anti_defense/`。

## Conda 环境调用

程序不在父进程中执行 `conda activate`，而是使用：

```bash
conda run --no-capture-output \
    --prefix /path/to/MetaVirome_conda_environments/Virome-GTDB-Tk \
    <command> <arguments>
```

这样每个步骤的环境是显式、可记录且不会污染其他步骤。具体实现位于
`MetaVirome/core/executor.py`。

## GTDB-Tk 内部步骤

iPHoP MAG 模式使用 `MetaVirome/scripts/run_gtdbtk_denovo.py`，分别运行细菌和
古菌 `de_novo_wf`，将 decorated tree 交给 `iphop add_to_db`。数据库固定解析为
`MetaVirome_db/GTDB_R232_db`，环境固定解析为 `Virome-GTDB-Tk`。用户通过
`--iphop-gtdb-dir` 提供已有 de novo 输出时跳过该步骤。

下述 `run_gtdbtk.py` 的 `classify_wf` 逻辑服务于可选 PhaBOX2 MAG 模式：

`MetaVirome/scripts/run_gtdbtk.py` 完成以下工作：

1. 扫描 `.fa`、`.fasta`、`.fna` MAG 文件；
2. 生成 GTDB-Tk batch file，避免输入目录只能指定一种扩展名的问题；
3. 设置 `GTDBTK_DATA_PATH=<MetaVirome_db>/GTDB_R232_db`；
4. 运行 `gtdbtk classify_wf`；
5. 合并 `bac120` 和 `ar53` summary；
6. 输出日志和 JSON 运行记录。

默认不使用 `--full_tree`。GTDB-Tk 官方文档说明完整细菌树需要超过 320 GB
内存；仅在服务器资源满足要求且用户明确选择时启用。

官方参数说明：
[GTDB-Tk classify_wf](https://ecogenomics.github.io/GTDBTk/commands/classify_wf.html)
