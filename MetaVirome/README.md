# MetaVirome — 宏病毒组分析工具

**简体中文** · [繁體中文](README.zh-TW.md)

## 支持平台

MetaVirome 面向 64 位 Linux 服务器和工作站开发。安装说明、外部生物信息学工具及命令示例均以 Linux 环境为准。

## 安装

全部步骤统一见 [MetaVirome 完整安装说明](../docs/INSTALL.zh-CN.md)。教程包含 Linux 安装前准备、
自定义环境和数据库路径、四步安装、完整清单、容量与耗时、安装检查、Slurm 和故障恢复。
首次安装按 Step 1–4 顺序执行即可；其他方式和排错内容也在同一份文档中。

安装后可通过以下任一方式调用：

```bash
# 方式 1: 使用 console_scripts 入口 (pip install 后自动可用)
MetaVirome --help

# 方式 2: python -m (无需 pip install, 只需 PYTHONPATH)
PYTHONPATH=. python -m MetaVirome.cli --help

# 方式 3: 通过工作区根目录脚本
python run_meta.py --help
```

## 命令结构

所有独立子命令的 `-o` 默认是结果根目录，自动添加各自的编号模块目录；已指定标准模块目录则直接使用。
已有运行记录的旧版目录保留原布局。有效的零病毒结果会正常结束并记录跳过步骤，
详见[输出目录、零结果与旧结果恢复](../docs/OUTPUTS_AND_EMPTY_RESULTS.md)。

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

`main-run` 是默认完整分析流程入口，输入已经组装好的 contigs，因此默认不运行
`qc-assembly`。当前主流程串联十个默认分析模块，`run` 下的十一个模块可单独调用。
模块按依赖顺序串联执行，编号输出目录不代表执行顺序。`virus-identification` 已实现
三工具调用、1-of-3 并集、2-of-3 共识与 3-of-3 交集；`votus-cluster` 已实现
CheckV 过滤、MMseqs2 聚类和 vOTU 代表序列 CheckV 质量评估；
`votus-tax-classification` 已实现 MetaVirome 多证据整合模式和 geNomad 独立模式。
`votus-lifestyle-prediction` 已实现 DeePhage 和 PhaTYP 双方法，主流程默认 DeePhage。
`votus-mapping` 已实现 Bowtie2/SAMtools 回贴、并发样本调度及 CoverM 丰度计算。
`virus-binning` 已实现 curated contig/vOTU 双模式、BAM reference 一致性检查、vRhyme
分箱，以及 vMAG 与未分箱病毒基因组目录发布。独立分箱未提供 BAM/coverage 时可从
reads 自动生成专用 BAM；`votus` 模式可安全复用 `05_votu_mapping/bam`。
`votus-diversity` 会核对 mapping 运行记录、vOTU FASTA 与 BAM reference；full/macro
模式自动从 `samples.tsv` 恢复 reads 并生成 MetaPop 归一化表，micro/preprocess 模式
无需归一化。输入 FASTA 会在专用 reference 目录中规范化为大写且每条完整序列占一行，
并校验规范化前后的 ID 和长度。模块还会捕获 MetaPop 内部外部工具失败，并按分析模式
检查关键结果后再发布完成状态。
`votus-AMG` 会针对最终 vOTU 生成匹配的 VirSorter2 DRAM-v FASTA 和 affi 表，随后执行
DRAM-v annotate/distill，并发布统一的 `vOTUs_AMGs.tsv`。
`votus-anti-defense` 使用 DefenseFinder 内集成的 AntiDefenseFinder 模型分析最终 vOTU，
保持各 vOTU 为独立 replicon，并将系统、基因和 HMM 命中映射回原始 vOTU ID。该模块既可
独立调用，也在 `main-run` 中默认读取最终 vOTU 并写入 `10_votus_anti_defense/`。
`qc-assembly` 使用 fastp 质控，并提供默认 MEGAHIT 与可选 metaSPAdes 两条逐样本组装路线。组装完成后默认运行 MetaQUAST，添加 `--no-metaquast` 可跳过评估，也可用 `-i` 直接评估已有 FASTA。
`votus-host-prediction` 已加入主流程默认步骤并调用 iPHoP；提供 MAG 时自动完成 GTDB-Tk de novo 建树、
自定义 iPHoP 数据库构建和预测。PhaBOX2/CHERRY 作为 `--method phabox2` 可选方法。
各模块的完整英文参数说明可通过 `MetaVirome run <子命令> --help` 查看。

```bash
MetaVirome --help
MetaVirome main-run --help
MetaVirome run --help
MetaVirome run votus-host-prediction --help
MetaVirome run votus-AMG --help
MetaVirome run votus-anti-defense --help
```

质控与组装模块示例：

```bash
MetaVirome run qc-assembly \
    -r /path/to/raw_reads \
    -o /path/to/00_qc_assembly \
    -c /path/to/MetaVirome_conda_environments \
    -t 20
```

默认使用 MEGAHIT；资源充足并希望使用 metaSPAdes 时增加 `--assembler metaspades`。
两种组装器的差异、目录输入规则、完整参数和输出结构见
[qc-assembly README](qc_assembly/README.md)。

病毒鉴定模块示例：

```bash
MetaVirome run virus-identification \
    -i /path/to/contigs.fasta \
    -o /path/to/01_virus_identification \
    -m all \
    -l 5000 \
    -t 20 \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

详细说明见 [virus-identification README](virus_identification/README.md)。

vOTU 聚类模块示例：

```bash
MetaVirome run votus-cluster \
    -i /path/to/01_virus_identification/consensus/final_virus_contigs.fasta \
    -o /path/to/02_votus_cluster \
    -t 20 \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

详细说明见 [votus-cluster README](votus_cluster/README.md)。

vOTU 分类学注释模块示例：

```bash
MetaVirome run votus-tax-classification \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/03_taxonomy_classification \
    -m integrated \
    -t 20 \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

`integrated` 是主流程默认模式，综合 RefSeq、marker VOG、vConTACT3 和 geNomad
证据；使用 `-m genomad` 可仅运行 geNomad 分类。详细说明见
[votus-tax-classification README](taxonomy_classification/README.md)。

病毒生活方式预测模块示例：

```bash
MetaVirome run votus-lifestyle-prediction \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/04_lifestyle_prediction \
    -m deephage \
    -t 8 \
    -c /path/to/MetaVirome_conda_environments
```

DeePhage 的四个模型已经内置在源码中，无需另外安装或指定模型目录。主流程默认
使用 DeePhage；使用 `-m phatyp` 可切换到 PhaBOX2/PhaTYP，并自动
调用 `MetaVirome_db/phabox2_db`。详细说明见
[votus-lifestyle-prediction README](lifestyle_prediction/README.md)。

独立 PhaTYP 模式还支持官方通用参数的 MetaVirome 封装：
`--phatyp-proteins`、`--phatyp-midfolder` 和
`--phatyp-protein-coverage`。这些高级选项不会改变 `main-run` 固定使用的
DeePhage 参考脚本默认配置。预计算蛋白 ID 必须采用 `<vOTU_ID>_<ORF_ID>`
形式并至少匹配一个输入 vOTU；中间目录不能占用 PhaBOX2 的正式结果路径。

vOTU 回贴与丰度模块示例：

```bash
MetaVirome run votus-mapping \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -r /path/to/clean_reads \
    -o /path/to/05_votu_mapping \
    -t 20 \
    -c /path/to/MetaVirome_conda_environments
```

该模块不需要数据库，统一调用 `Virome-mapping` 环境中的 Bowtie2、SAMtools 和 CoverM；
默认直接把 Bowtie2 输出交给 samtools sort，不生成中间 SAM，并在总线程预算内并发
处理多个样本，输出 `vOTU_abundance_rpkm_tpm.tsv`。详细说明见
[votus-mapping README](votus_mapping/README.md)。

病毒分箱模块示例：

```bash
MetaVirome run virus-binning \
    --input-mode contigs \
    -i /path/to/02_votus_cluster/checkv_filter/filtered_viruses.fasta \
    -r /path/to/clean_reads \
    -o /path/to/06_virus_binning \
    -t 20 \
    -c /path/to/MetaVirome_conda_environments
```

该模块不需要数据库，调用 `Virome-vRhyme` 环境；根据 reads 自动生成 BAM 时同时调用
`Virome-mapping` 环境。主流程先将 reads 映射到 CheckV curated
病毒 contig，再分箱并合并 vMAG 与未分箱病毒，最后才执行物种水平 vOTU 聚类。
独立子命令的 `--input-mode votus` 保留为已去冗余输入的快速兼容模式。
详细说明见 [virus-binning README](virus_binning/README.md)。

vOTU 多样性模块示例：

```bash
MetaVirome run votus-diversity \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/07_votu_diversity \
    -t 20 \
    -c /path/to/MetaVirome_conda_environments
```

标准项目布局下会自动复用 `05_votu_mapping/bam` 和 `samples.tsv`；也可使用
`--mapping-dir`、显式 `-b`，以及 `--norm-file` 或 `-r`。该模块不需要数据库，
调用 `Virome-MetaPop` 环境。详细说明见
[votus-diversity README](votus_diversity/README.md)。

vOTU 辅助代谢基因模块示例：

```bash
MetaVirome run votus-AMG \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/08_votus_amg \
    -t 20 \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

默认模式先在 `Virome-VirSorter2` 环境运行 `--prep-for-dramv`，再在 `Virome-DRAM-v` 环境执行
annotate 和 distill；如已提供匹配的 DRAM-v FASTA 与 affi 表，则只调用 `Virome-DRAM-v` 环境。
数据库从 `MetaVirome_db/VirSorter2_db` 和 `MetaVirome_db/dram_db` 自动解析。详细说明见
[votus-AMG README](votus_amg/README.md)。

vOTU 抗防御系统预测示例：

```bash
MetaVirome run votus-anti-defense \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/10_votus_anti_defense \
    -t 20 \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

该模块自动调用 `Virome-AntiDefenseFinder` 环境，并解析
`MetaVirome_db/antidefense-finder_db`。默认采用官方 `--coverage 0.4`、
`--db-type gembase` 和模型 GA cutoff；高级用户可以调整 coverage、数据库组织方式、原始结果
保留和日志级别。详细说明见
[votus-anti-defense README](votus_anti_defense/README.md)。

## main-run 参数

可通过 `METAVIROME_CONDA_ENV_DIR` 和 `METAVIROME_DB_DIR` 提供路径。显式参数优先。旧命令继续有效，兼容别名有 `setup-env` 和 `run votus-amg`。


| 参数 | 必需 | 默认值 | 说明 |
|---|---:|---|---|
| `--input_contigs`, `-i` | 是 | — | 宏基因组或病毒组组装 contigs，仅支持 `.fa`、`.fasta` |
| `--input_reads`, `-r` | 是 | — | 双端 reads 目录；自动配对 `*_R1.fastq.gz` 和 `*_R2.fastq.gz` |
| `--output_dir`, `-o` | 是 | — | 主流程输出目录 |
| `--methods`, `--method`, `-m` | 否 | `all` | `all`、`int`、`un`、`vb`、`vs2` 或 `gn` |
| `--len`, `-len`, `-l` | 否 | `5000` | 统一输入长度阈值（bp），最低 `1000` |
| `--checkv-provirus-policy` | 否 | `retain` | 保留原始 contig；可选 `trim` 提取病毒区域或 `exclude` 排除前噬菌体，输出 ID/坐标映射；提取区域还需满足 `--len` |
| `--threads`, `-t` | 否 | `8` | 并行线程数 |
| `--db_dir`, `-d` | 是 | — | `MetaVirome_db` 数据库根目录 |
| `--provide_MAGs`, `-p` | 否 | — | 同一宏基因组重构的 MAG 文件夹，必须为绝对路径 |
| `--conda_env_dir`, `-c` | 是 | — | 存放全部独立 Conda 环境的上级目录 |
| `--host_predictions`, `--host-predictions`, `-hp` | 否 | 启用 | 兼容旧命令；宿主预测现在默认运行 |
| `--no-host-predictions` | 否 | 关闭 | 显式跳过默认宿主预测 |
| `--host-method` | 否 | `iphop` | 主流程宿主预测使用 `iphop` 或 `phabox2` |
| `--plan-only`、`--dry-run` | 否 | 关闭 | 只写计划，不验证工具或数据库 |
| `--check-only` | 否 | 关闭 | 核查资源，不执行分析或写工作流记录 |
| `--resume` | 否 | 关闭 | 输入、参数、数据库和环境指纹一致时安全续跑 |
| `--force` | 否 | 关闭 | 清理当前启用模块管理的结果并重新运行 |
| `--help`, `-h` | 否 | — | 显示主流程参数和说明 |

`--methods all` 同时使用 VIBRANT、VirSorter2 和 geNomad，序列至少被其中
两种方法识别才进入最终病毒集合。`vb`、`vs2` 和 `gn` 分别表示只使用
VIBRANT、VirSorter2 或 geNomad。`--methods int` 同样运行三个工具，但只
保留同时被三种方法识别的严格交集；`--methods un` 保留任意一个工具识别的
并集。

reads 推荐写法：

```bash
-r /path/to/clean_reads
```

目录顶层可同时存放多个样本，例如：

```text
clean_reads/
├── Sample1_R1.fastq.gz
├── Sample1_R2.fastq.gz
├── Sample2_R1.fastq.gz
└── Sample2_R2.fastq.gz
```

程序要求目录中的所有 FASTQ 都能形成唯一的 R1/R2 配对。孤立、重复、空文件或
命名无法识别时，会在流程启动前报错。也兼容显式写法：

```bash
-r '/path/to/Sample1_R1.fastq.gz,/path/to/Sample1_R2.fastq.gz;/path/to/Sample2_R1.fastq.gz,/path/to/Sample2_R2.fastq.gz'
```

显式写法中逗号和分号两侧不能添加空格。reads 仅支持 `.fastq`、`.fastq.gz`。

当前可执行主流程示例：

```bash
MetaVirome main-run \
    -i /path/to/contigs.fasta \
    -r /path/to/clean_reads \
    -o /path/to/MetaVirome_output \
    -m all \
    -l 5000 \
    -t 32 \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

主流程默认在最终 vOTU 生成后执行 `09_votus_host_prediction/`。默认
`--host-method iphop`；未提供 MAG 时直接运行
`iphop predict`，提供 `--provide_MAGs` 时自动运行 GTDB-Tk `de_novo_wf`、
`iphop add_to_db` 和 `iphop predict`。使用 `--host-method phabox2` 可切换到
PhaBOX2/CHERRY 流程。`--provide_MAGs` 会自动启用 MAG 增强模式。只有显式指定
`--no-host-predictions` 才会跳过宿主预测；该选项不能与 `--provide_MAGs` 或非默认
`--host-method` 同时使用。所有宿主预测环境和数据库都会在主流程第一步前检查。
无论是否显式跳过宿主预测，主流程都会在最后运行 AntiDefenseFinder，并将结果写入
`10_votus_anti_defense/`；其 `Virome-AntiDefenseFinder` 环境、模型目录和 ADF XML 也会在第一步前检查。

每次真实执行都会生成 `MetaVirome_execution.json`。十个默认模块（包括宿主预测和抗防御
系统鉴定）必须全部成功，状态才会写为 `completed-implemented-stage`；使用
`--no-host-predictions` 时，仅宿主预测从执行要求中移除。

## Conda 环境映射

所有环境都位于 `--conda_env_dir` 指定的上级目录中。

| 命令 | 环境目录 |
|---|---|
| `MetaVirome main-run` | `MetaVirome`，并按主流程调用下列模块环境 |
| `run qc-assembly` | `Virome-qc_assembly`（fastp、MEGAHIT、metaSPAdes、MetaQUAST） |
| `run virus-identification` | `Virome-VIBRANT`、`Virome-VirSorter2`、`Virome-geNomad` |
| `run votus-cluster` | `Virome-CheckV`、`Virome-MMseqs2` |
| `run votus-tax-classification` | `Virome-Tax`、`Virome-vConTACT3`、`Virome-geNomad`（`genomad` 单方法只使用最后一个） |
| `run votus-lifestyle-prediction` | `Virome-DeePhage` 或 `Virome-PhaBOX2`（按方法选择） |
| `run votus-mapping` | `Virome-mapping`（包含 Bowtie2、SAMtools、CoverM） |
| `run virus-binning` | `Virome-vRhyme`；从 reads 自动生成 BAM 时还需要 `Virome-mapping` |
| `run votus-diversity` | `Virome-MetaPop` |
| `run votus-host-prediction --method iphop` | `Virome-iPHoP`；MAG 模式还使用 `Virome-GTDB-Tk` |
| `run votus-host-prediction --method phabox2` | `Virome-CHERRY`；自动 MAG 模式还使用 `Virome-GTDB-Tk` |
| `run votus-AMG` | `Virome-DRAM-v`；自动准备输入时还调用 `Virome-VirSorter2` |
| `run votus-anti-defense` | `Virome-AntiDefenseFinder`（DefenseFinder/AntiDefenseFinder） |

程序后续通过这些环境的绝对路径调用工具，不要求用户在各步骤之间手动切换环境。

## 数据库目录

`--db_dir` 指向统一的 `MetaVirome_db` 根目录，各工具数据库位于其子目录中：

```text
MetaVirome_db/
├── VIBRANT_db/
│   ├── databases/
│   └── files/
├── VirSorter2_db/
├── geNomad_db/
├── checkv_db/
├── Tax_db/
├── vConTACT3_db/
├── GTDB_R232_db/
├── iPHoP_db/
├── cherry_db/
├── phabox2_db/
├── dram_db/
├── antidefense-finder_db/
└── <其他模块>_db/
```

virus-identification 会从该根目录自动解析三个数据库，不需要分别提供数据库参数。
VirSorter2 的运行命令会显式传入 `MetaVirome_db/VirSorter2_db`，避免依赖某个
Linux 用户主目录中的 VirSorter2 配置。
votus-cluster 同样只接收数据库根目录，并自动解析 `MetaVirome_db/checkv_db`。
votus-tax-classification 会自动解析 `MetaVirome_db/Tax_db`、`MetaVirome_db/vConTACT3_db` 和
`MetaVirome_db/geNomad_db`；默认 integrated 模式使用三个分类环境，`genomad`
单方法只使用 `Virome-geNomad`。
votus-lifestyle-prediction 的 DeePhage 方法不使用数据库；PhaTYP 方法自动解析
`MetaVirome_db/phabox2_db`。
votus-host-prediction 的默认 iPHoP 方法自动解析 `MetaVirome_db/iPHoP_db`；
可选 PhaBOX2 方法自动解析 `MetaVirome_db/cherry_db`。MAG 自动增强模式另外使用
`MetaVirome_db/GTDB_R232_db`。
votus-AMG 自动解析 `MetaVirome_db/dram_db` 中的 DRAM 配置；默认自动准备模式还会
复用 `MetaVirome_db/VirSorter2_db`，但不会把聚类前的 affi 表错误应用到最终 vOTU。
votus-anti-defense 自动解析 `MetaVirome_db/antidefense-finder_db`，其中包含
`defense-finder-models` 和 `CasFinder`，并检查 ADF XML definitions 是否完整。

## 工作流实现

主流程现在会生成 `MetaVirome_plan.json`，记录步骤顺序、依赖、环境和编号输出
目录。框架设计详见 [docs/architecture.md](../docs/architecture.md)。

宿主预测内部工具脚本包括 MAG 准备、GTDB-Tk `de_novo_wf`、iPHoP
`add_to_db` 和 `predict` 包装；用户通常无需直接调用这些脚本。

PhaBOX2 兼容 Python API 使用 `cherry_db`；命令行默认的 iPHoP 方法请通过
`MetaVirome run votus-host-prediction` 调用。

## Python API

```python
from MetaVirome.host_prediction import predict

df = predict(
    contigs_fa="vOTUs.fasta",
    db_dir="./MetaVirome_db/cherry_db/",
    out_dir="./output/",
    mag_dir="./my_mags/",           # 可选
    gtdb_file="./gtdbtk.tsv",       # 可选
    threads=32,
)
```

输出列: `accession | length | host | host_ncbi_lineage | host_gtdb_lineage | score | method | mag_id | alt_hosts`

## 工程结构

```
MetaVirome/
├── setup.py
├── pyproject.toml
├── run_meta.py
├── docs/
│   └── architecture.md
└── MetaVirome/
    ├── cli.py                 # Click CLI 入口
    ├── config.py              # 模块、Conda 环境和数据库目录映射
    ├── core/
    │   ├── executor.py        # 独立 Conda 环境命令执行器
    │   └── workflow.py        # 步骤状态、依赖和流程计划
    ├── commands/
    │   ├── mainrun.py         # 完整分析主流程编排
    │   ├── module_command.py  # 统一子命令输出目录与帮助
    │   └── run.py             # 十个独立功能模块注册中心
    ├── workflows/
    │   ├── main_run.py        # 默认完整流程拓扑
    │   └── gtdb.py            # GTDB-Tk 步骤适配器
    ├── scripts/
    │   ├── run_gtdbtk.py      # GTDB-Tk 内部脚本
    │   ├── run_vibrant.py     # VIBRANT 工具脚本
    │   ├── run_virsorter2.py  # VirSorter2 工具脚本
    │   ├── run_genomad.py     # geNomad 工具脚本
    │   ├── build_virus_consensus.py
    │   ├── build_virus_intersection.py
    │   └── build_virus_union.py
    ├── virus_identification/
    │   ├── cli.py             # 子命令参数
    │   ├── workflow.py        # 三工具环境与命令编排
    │   └── consensus.py       # 1/3 并集、2/3 共识与 3/3 交集算法
    ├── lifestyle_prediction/
    │   ├── cli.py             # DeePhage/PhaTYP 参数
    │   ├── workflow.py        # 双方法环境、结果和续跑编排
    │   └── deephage.py        # 无 MATLAB 的 DeePhage 推理实现
    └── host_prediction/       # 宿主预测模块
```
