# `MetaVirome run qc-assembly`

**简体中文** · [繁體中文](README.zh-TW.md)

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
MetaVirome run qc-assembly \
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
MetaVirome run qc-assembly \
    -r '/path/to/S1_R1.fastq.gz,/path/to/S1_R2.fastq.gz;/path/to/S2_R1.fastq.gz,/path/to/S2_R2.fastq.gz' \
    -o /path/to/00_qc_assembly \
    -c /path/to/MetaVirome_conda_environments
```

逗号和分号两侧不能有空格。支持 `.fastq`、`.fastq.gz`、`.fq` 与 `.fq.gz`。

## 选择 metaSPAdes

```bash
MetaVirome run qc-assembly \
    -r /path/to/raw_reads \
    -o /path/to/00_qc_assembly_metaspades \
    -c /path/to/MetaVirome_conda_environments \
    --assembler metaspades \
    --metaspades-k 21,33,55,77 \
    --metaspades-memory-gb 300
```

默认使用 `--metaspades-only-assembler`，与提供的脚本一致。若希望让 SPAdes 自己执行错误校正，可改用 `--metaspades-error-correction`，但 fastp 已经完成基本质控，且该步骤会进一步增加运行时间和磁盘消耗。

## 用 MetaQUAST 评估 contigs

`Virome-qc_assembly` 已包含 QUAST 5.3.0 提供的 `metaquast` 命令。评估不需要额外数据库。以下示例假定已激活 MetaVirome 并设置 `METAVIROME_CONDA_ENV_DIR`，也可以用 `-c` 指定环境的父目录。

**从 reads 开始。** 所有样本组装完成后，默认自动运行一次 MetaQUAST，使用总线程预算生成一份联合报告。只需质控和组装时，加上 `--no-metaquast`。旧脚本中的 `--metaquast` 仍然有效。若要用 `--resume` 继续此前未启用评估的组装任务，请同时加上 `--no-metaquast`，保持原有配置。

```bash
MetaVirome run qc-assembly -r examples/reads -o assembly -t 8
```

**已有 contigs。** 选择以下一条命令。`-i` 自动启用 MetaQUAST，跳过质控与组装，不与 `-r` 同用。也可以直接评估旧版本生成的 `assembled_contigs/`，无需用 `--force` 重新组装。

```bash
MetaVirome run qc-assembly -i examples/contigs.fasta -o assessment
MetaVirome run qc-assembly -i assembly/00_qc_assembly/assembled_contigs -o comparison
```

目录模式只读取当前层的未压缩 `.fa`、`.fasta` 或 `.fna` 文件。一个 FASTA 对应报告中的一列。程序去掉扩展名和末尾的 `.contigs` 作为列名。名称须以字母或数字开头，可包含点、下划线和短横线，忽略大小写后不得重复。

在输出根目录的 `00_qc_assembly/metaquast/` 下打开 `report.html`，或读取 `report.tsv`。`--metaquast-min-contig` 默认 500 bp，仅用于评估。比较多份组装结果时应使用相同的长度下限。N50 反映组装连续性，不能单独用来判断完整性或准确性。该模式关闭参考序列搜索和下载，不提供参考基因组比对指标。

`--dry-run` 可预览命令。`-i` 模式把运行记录保存为 `metaquast_run.json`，日志位于 `logs/metaquast_assessment.log`。`--resume` 会核对输入文件、参数和报告。报告缺失或样本不全时，检查 `logs/metaquast.log`，确认每个文件都含有达到长度下限的 contig。修改参数时建议选择新目录。

## 主要输出

```text
00_qc_assembly/
├── clean_reads/                  # fastp 清洁双端 reads
├── fastp_reports/                # 每个样本的 HTML 与 JSON 报告
├── assembly_work/                # 组装软件原始输出
├── assembled_contigs/            # 标准化发布的 SAMPLE.contigs.fasta
├── metaquast/                    # 默认生成的联合评估报告
├── logs/                         # 英文工作流日志、步骤日志及 JSON 执行记录
├── samples.tsv                   # 输入、清洁 reads 与 contig 文件对应关系
└── qc_assembly_run.json          # 参数、输入指纹和运行状态
```

同一输出目录再次运行时，参数和输入完全一致可使用 `--resume`；更改参数后应使用新目录或 `--force`。`--force` 只清理该模块管理的输出路径。
