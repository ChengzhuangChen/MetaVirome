# `MetaVirome run qc_assembly`

输出目录：`-o` 默认指定结果根目录，自动添加 `00_qc_assembly/`；已指定标准模块目录则直接使用。
已有运行记录的旧目录保留原布局。详见[输出目录与零结果说明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.md)。

该模块针对宏基因组双端 reads 依次执行 fastp 质控和宏基因组组装。每个样本独立处理，最终在
`assembled_contigs/` 中发布一个标准化命名的 contig FASTA。运行环境固定为：

```text
<CONDA_ENV_DIR>/Virome-qc_assembly
```

## 两种组装软件的区别

| 软件 | 特点 | 更适合的场景 |
|---|---|---|
| MEGAHIT（默认） | 速度快、内存效率高，适合大规模宏基因组数据；默认使用软件自身的多 k-mer 调度 | 样本较多、群落复杂、计算时间或内存有限 |
| metaSPAdes | 多 k-mer 图组装通常更耗时、占用更多内存，适合在资源充足时追求更充分的组装 | 样本较少、内存充足、希望比较另一种高灵敏度组装结果 |

两种软件没有对所有数据集都绝对占优。建议同一个项目保持统一的组装软件和参数；若需要比较，使用不同输出目录分别运行，避免结果混用。

## 默认参数

参考提供的 fastp 和 SPAdes 脚本：

- fastp：合格碱基阈值 `Q20`，过滤后最短 read 长度 `50 bp`。
- metaSPAdes：`-k 21,33,55,77`、`--memory 300`、`--only-assembler`。
- MEGAHIT：作为默认组装器，采用软件标准 k-mer 调度、`0.9` 内存比例和 `200 bp` 最短输出 contig。
- 总线程数默认 `20`；为避免多个大型组装任务同时占满内存，默认一次只组装一个样本，可用 `--sample-jobs` 显式增加并发数。

## 输入方式

推荐直接提供 reads 目录：

```bash
MetaVirome run qc_assembly \
    -r /path/to/raw_reads \
    -o /path/to/00_qc_assembly \
    -c /path/to/MetaVirome_conda_environments \
    -t 20
```

目录示例：

```text
raw_reads/
├── Sample1_R1.fastq.gz
├── Sample1_R2.fastq.gz
├── Sample2_R1_001.fastq.gz
└── Sample2_R2_001.fastq.gz
```

也支持原有的 `R1,R2;R1,R2` 写法：

```bash
MetaVirome run qc_assembly \
    -r '/path/to/S1_R1.fastq.gz,/path/to/S1_R2.fastq.gz;/path/to/S2_R1.fastq.gz,/path/to/S2_R2.fastq.gz' \
    -o /path/to/00_qc_assembly \
    -c /path/to/MetaVirome_conda_environments
```

逗号和分号两侧不能有空格。支持 `.fastq`、`.fastq.gz`、`.fq` 与 `.fq.gz`。

## 选择 metaSPAdes

```bash
MetaVirome run qc_assembly \
    -r /path/to/raw_reads \
    -o /path/to/00_qc_assembly_metaspades \
    -c /path/to/MetaVirome_conda_environments \
    --assembler metaspades \
    --metaspades-k 21,33,55,77 \
    --metaspades-memory-gb 300
```

默认使用 `--metaspades-only-assembler`，与提供的脚本一致。若希望让 SPAdes 自己执行错误校正，可改用 `--metaspades-error-correction`，但 fastp 已经完成基本质控，且该步骤会进一步增加运行时间和磁盘消耗。

## 主要输出

```text
00_qc_assembly/
├── clean_reads/                  # fastp 清洁双端 reads
├── fastp_reports/                # 每个样本的 HTML 与 JSON 报告
├── assembly_work/                # 组装软件原始输出
├── assembled_contigs/            # 标准化发布的 SAMPLE.contigs.fasta
├── logs/                         # 英文工作流日志、步骤日志及 JSON 执行记录
├── samples.tsv                   # 输入、清洁 reads 与 contig 文件对应关系
└── qc_assembly_run.json          # 参数、输入指纹和运行状态
```

同一输出目录再次运行时，参数和输入完全一致可使用 `--resume`；更改参数后应使用新目录或 `--force`。`--force` 只清理该模块管理的输出路径。
