# votus-diversity 子命令

**简体中文** · [繁體中文](README.zh-TW.md)

输出目录：`-o` 默认指定结果根目录，自动添加 `07_votu_diversity/`；已指定标准模块目录则直接使用。
已有运行记录的旧目录保留原布局。详见[输出目录与零结果说明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.md)。

`MetaVirome run votus-diversity` 使用 MetaPop 对 `votus-cluster` 生成的
`vOTUs.fasta` 进行种群内微多样性、样本内/样本间宏多样性及可视化分析。

该模块固定调用：

```text
/path/to/MetaVirome_conda_environments/Virome-MetaPop
```

不需要 `MetaVirome_db` 数据库目录。MetaPop 环境内需要安装 MetaPop、SAMtools、
bcftools、Prodigal、R 及其官方要求的 R/Python 依赖。MetaVirome 使用环境绝对路径
执行，无需用户手动运行 `conda activate`。

## 默认逻辑

```text
02_votus_cluster/vOTUs.fasta
  + 05_votu_mapping/bam/*.sorted.bam
  + 05_votu_mapping/samples.tsv 中的双端 reads
        │
        ├── 核对 votus-mapping 已完成状态和 vOTU FASTA 内容指纹
        ├── 核对每个 BAM header 的 reference ID 与长度
        ├── full/macro 模式统计 R1 和 R2 FASTQ records，生成无表头归一化表
        ├── 建立 MetaPop 所需的 BAM 与 FASTA 输入目录
        └── MetaPop preprocessing
              ├── microdiversity
              ├── macrodiversity
              └── visualization
```

主流程默认输出固定为：

```text
07_votu_diversity/
```

MetaPop 当前源码实际要求 `--reference` 指向一个包含 FASTA 文件的目录。用户仍只需
通过 `-i` 提供单个 `vOTUs.fasta`，MetaVirome 会自动建立兼容目录，并生成大写、每条
完整序列占一行的暂存 FASTA。程序会核对规范化前后的序列 ID 和长度完全一致，原始
输入文件不会被修改。运行前还会检查
MetaPop、SAMtools、BCFtools、Prodigal、Rscript 以及官方要求的 Python/R packages 是否
可用，并要求 SAMtools、BCFtools 版本不低于 1.10。受控包装器会为 MetaPop 内部
mpileup 调用补建缺失的 FASTA 索引，
同时捕获 SAMtools、BCFtools、Prodigal 和 Rscript 的所有非零退出；失败会写入明确记录
并使模块失败。由于
MetaPop 当前 FASTA 合并逻辑只接受 `A/C/G/T/N`，MetaVirome 会在启动前拒绝包含其他
字符的序列。规范化也避免换行后的最后一行恰好只有一个碱基时被 MetaPop 静默忽略。

## 推荐用法：自动复用 votus-mapping

标准主流程目录中无需重复提供 BAM 和 reads：

```bash
MetaVirome run votus-diversity \
    -i /path/to/MetaVirome_output/02_votus_cluster/vOTUs.fasta \
    -o /path/to/MetaVirome_output/07_votu_diversity \
    -t 20 \
    -c /path/to/MetaVirome_conda_environments
```

程序会自动查找同一项目下的 `05_votu_mapping/bam/`。自动复用要求：

- `05_votu_mapping/votus_mapping_run.json` 的状态为 `completed`；
- 运行记录中的 vOTU FASTA SHA-256 与当前 `-i` 完全一致；
- 每个 BAM 均存在 `.bai`；
- `05_votu_mapping/samples.tsv` 能恢复每个样本的 R1/R2 文件；
- BAM header 的 reference ID 和 reference length 与 `-i` 完全一致。

非标准目录可显式指定：

```bash
MetaVirome run votus-diversity \
    -i /path/to/vOTUs.fasta \
    --mapping-dir /path/to/05_votu_mapping \
    -o /path/to/07_votu_diversity \
    -c /path/to/MetaVirome_conda_environments
```

## 显式 BAM 与归一化输入

`-b/--bam-input` 可以是单个 BAM 或只包含 BAM 的目录，并可重复使用。`full` 或
`macro` 模式下，显式 BAM 没有 MetaVirome mapping 运行记录，因此必须另外提供以下
两种归一化来源之一。`micro` 和 `preprocess` 模式不进行宏多样性分析，可以不提供
reads 或归一化表。

第一种是提供 reads 目录：

```bash
MetaVirome run votus-diversity \
    -i /path/to/vOTUs.fasta \
    -b /path/to/votu_bam \
    -r /path/to/clean_reads \
    -o /path/to/votu_diversity \
    -c /path/to/MetaVirome_conda_environments
```

`-r` 的目录扫描、样本 ID 和双端配对规则与 `votus-mapping` 完全一致，也兼容引号包裹的
`R1,R2;R1,R2` 表达式。MetaVirome 会分别统计两端 FASTQ records，要求 R1/R2
记录数相同，再以两端记录数之和作为样本 library count。

第二种是直接提供 MetaPop 归一化表：

```bash
MetaVirome run votus-diversity \
    -i /path/to/vOTUs.fasta \
    -b /path/to/votu_bam \
    --norm-file /path/to/metapop_norm_counts.tsv \
    -o /path/to/votu_diversity \
    -c /path/to/MetaVirome_conda_environments
```

归一化文件必须是无表头、Tab 分隔的两列文件，第一列为去掉 `.bam` 的样本 ID，
第二列为正数 reads 数或测序碱基数：

```text
Sample1	52000000
Sample2	43000000
```

## 样本选择

旧脚本中水体和沉积物的样本名筛选规则属于特定项目，不写死在 MetaVirome 中。
通用子命令可使用：

- `--sample-file samples.txt`：每行一个样本 ID，空行和 `#` 注释忽略；
- `--sample-regex REGEX`：对 BAM 样本 ID 应用正则表达式；
- 两者同时提供时取两个筛选结果的交集。

未知样本、筛选后无样本、缺失 BAM/read/norm 记录都会在 MetaPop 启动前报错。

## 参数

| 参数 | 必须 | 默认值 | 说明 |
|---|---:|---|---|
| `--input_votus`, `--input-votus`, `--input`, `-i` | 是 | — | `votus-cluster` 生成的 `vOTUs.fasta` |
| `--bam-input`, `--bam`, `--bam-dir`, `-b` | 否 | 自动查找 | 显式 BAM 文件或顶层 BAM 目录；可重复使用 |
| `--mapping-dir`, `--votu-mapping-dir` | 否 | 自动查找 `05_votu_mapping` | 指定已完成的 mapping 目录或其 `bam/` 子目录 |
| `--input_reads`, `--input-reads`, `--reads`, `-r` | full/macro 条件必须 | 自动从 `samples.tsv` 恢复 | 用于计算 library count 的双端 reads 目录或配对表达式 |
| `--norm-file` | full/macro 条件必须 | 自动统计 reads | 已计算的无表头两列 MetaPop 归一化表；与 `-r` 二选一 |
| `--sample-file` | 否 | 全部样本 | 每行一个待保留样本 ID |
| `--sample-regex` | 否 | — | 通过正则表达式筛选 BAM 样本 ID |
| `--output_dir`, `--out`, `-o` | 是 | — | 输出目录；主流程固定为 `07_votu_diversity` |
| `--threads`, `-t` | 否 | `8` | MetaPop 线程数 |
| `--conda_env_dir`, `-c` | 是 | — | 包含 `Virome-MetaPop` 环境的上级目录 |
| `--analysis-mode` | 否 | `full` | `full`、`preprocess`、`micro` 或 `macro` |
| `--genes` | 否 | MetaPop/Prodigal 自动预测 | Prodigal `-d` 格式的核酸基因 FASTA |
| `--r-library` | 否 | R 默认库 | MetaPop 使用的 R package 目录 |
| `--metapop-id-min` | 否 | `95` | read alignment 最低一致性百分比 |
| `--metapop-min-len` | 否 | `50` | read 最短比对长度（bp） |
| `--metapop-min-cov` | 否 | `20` | 进入微多样性分析的最低覆盖广度百分比 |
| `--metapop-min-dep` | 否 | `10` | 进入微多样性分析的最低截断平均深度 |
| `--metapop-trunc` | 否 | `10` | 计算截断平均深度时两端各移除的百分比，允许范围 `0–49.9` |
| `--metapop-global-identity` | 否 | 关闭 | 以完整 read 长度而不是比对长度计算一致性 |
| `--metapop-min-qual` | 否 | `20` | SNP 初始碱基调用的最低 PHRED 分数 |
| `--metapop-min-obs` | 否 | `2` | SNP minor allele 的最低观察次数 |
| `--metapop-min-pct` | 否 | `1` | SNP minor allele 的最低种群百分比 |
| `--metapop-ref-sample` | 否 | — | 作为跨样本 SNP 参考的 BAM 样本 ID |
| `--metapop-subsample-size` | 否 | `10` | 微多样性计算时每个 SNP 位点的最大下采样深度 |
| `--metapop-whole-genomes` | 否 | 关闭 | 将每条输入参考序列作为完整基因组处理 |
| `--metapop-genome-detection-cutoff` | 否 | `0` | 宏多样性检出的最低覆盖碱基百分比；非 0 时使用百分比判定 |
| `--metapop-minimum-bases-for-detection` | 否 | `5000` | 百分比阈值为 0 时，宏多样性检出的最低覆盖碱基数，必须至少为 `1` |
| `--metapop-plot-all` | 否 | 关闭 | 绘制所有合格 vOTU，可能显著延长运行时间 |
| `--metapop-snp-scale` | 否 | `local` | 可视化使用 `local`、`global` 或 `both` SNP 尺度 |
| `--metapop-no-viz` | 否 | 关闭 | 跳过可视化，仅保留所选数值分析 |
| `--dry-run` | 否 | 关闭 | 输出执行计划，不创建结果 |
| `--resume` | 否 | 关闭 | 输入、环境、样本和参数完全一致时安全续跑 |
| `--force` | 否 | 关闭 | 清理该模块管理的旧结果后重新运行 |
| `--help`, `-h` | 否 | — | 显示完整英文帮助 |

`--analysis-mode micro` 表示预处理、微多样性和相应可视化，但跳过宏多样性；
`macro` 表示预处理、宏多样性和预处理相关可视化，但跳过微多样性；
`preprocess` 在过滤和覆盖统计完成后停止。`micro` 和 `preprocess` 不要求归一化来源，
也不会为了归一化扫描 FASTQ。主流程固定使用 `full`，并保持其余 MetaPop 参数为上表
默认值。

## 输出目录

```text
07_votu_diversity/
├── votu_diversity_run.json
├── metapop_inputs/
│   ├── bam/                         # 规范化样本名的 BAM 软链接
│   ├── reference/vOTUs.fasta        # 规范化后的 MetaPop 目录式 reference 输入
│   ├── metapop_norm_counts.tsv
│   ├── samples.used.tsv
│   └── inputs_manifest.json
├── metapop_results/
│   ├── MetaPop/                     # MetaPop 原始完整结果
│   ├── MetaVirome_MetaPop.completed.json
│   └── metapop_tool_wrappers/
└── logs/
    ├── votu_diversity.log
    ├── prepare_metapop_inputs.log
    ├── metapop.log
    └── 每一步对应的 .log.json
```

`votu_diversity_run.json` 只有在 MetaPop 返回成功、所有受控外部子进程成功，并且当前
分析模式的关键结果完整时才写为 `completed`。预处理逐样本核对 breadth/depth 文件；
`micro` 核对全局和局部 contig 微多样性表；`macro` 核对原始/归一化丰度表和 alpha
多样性表；请求可视化时还要求生成非空可视化文件。相同配置续跑会重新核对这些清单，
并核对 vOTU FASTA 内容、BAM/read 文件元数据、归一化表、样本筛选和 `metapop`
环境的 Conda package 记录，避免缺失结果或旧阈值结果被误判为完成。
