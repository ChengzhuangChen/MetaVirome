# votus-mapping 子命令

**简体中文** · [繁體中文](README.zh-TW.md)

输出目录：`-o` 默认指定结果根目录，自动添加 `05_votu_mapping/`；已指定标准模块目录则直接使用。
已有运行记录的旧目录保留原布局。详见[输出目录与零结果说明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.md)。

`MetaVirome run votus-mapping` 将 `votus-cluster` 生成的 `vOTUs.fasta` 作为参考序列，
把一个或多个宏基因组双端测序样本回贴到 vOTU，生成坐标排序 BAM、BAM 索引、
比对统计和 CoverM 相对丰度表。

该模块不使用数据库，只调用以下环境：

```text
/path/to/MetaVirome_conda_environments/Virome-mapping
```

该环境需安装 Bowtie2、SAMtools 和 CoverM。MetaVirome 通过环境绝对路径调用工具，
用户无需手动执行 `conda activate`。

## reads 输入格式

推荐直接提供存放双端测序数据的目录：

```bash
-r /path/to/clean_reads
```

程序只扫描该目录顶层，不递归扫描子目录，自动配对以下命名：

```text
Sample_R1.fastq.gz      Sample_R2.fastq.gz
Sample_R1_001.fastq.gz  Sample_R2_001.fastq.gz
Sample.1.fastq          Sample.2.fastq
Sample-1.fastq.gz       Sample-2.fastq.gz
```

接受 `.fastq`、`.fastq.gz`、`.fq` 和 `.fq.gz`。目录中每一个 FASTQ 都必须能按样本名形成唯一的
R1/R2 配对；孤立 R1、孤立 R2、重复 mate、空文件或不符合命名规范的 FASTQ 都会在
启动分析前报错并列出文件。仍兼容旧的 `-r 'R1,R2;R1,R2'` 写法。

同一个 reads 文件不能重复出现在不同样本或不同 mate 中；重复输入会直接报错，不再自动
改成另一个样本名后重复计数。样本 ID 按大小写不敏感规则检查唯一性。

示例：

```bash
MetaVirome run votus-mapping \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -r /path/to/clean_reads \
    -o /path/to/05_votu_mapping \
    -t 20 \
    -c /path/to/MetaVirome_conda_environments
```

## 默认流程与效率优化

```text
vOTUs.fasta
  -> bowtie2-build（每次运行只建一次索引）
  -> Bowtie2 --very-sensitive（不同样本可并发）
  -> 管道直接传给 samtools sort（不生成中间 SAM）
  -> samtools quickcheck / index / flagstat
  -> CoverM contig --methods rpkm tpm
  -> vOTU_abundance_rpkm_tpm.tsv
```

`--threads` 是总线程预算。未指定 `--sample-jobs` 时，程序会结合样本数和线程数
自动并发最多 4 个样本，并为每个并发样本分别分配 Bowtie2 与 SAMtools 线程，避免
简单地让每个样本占用全部线程。BAM 默认采用 SAMtools 自身的压缩设置；独立子命令
允许用户调整。主流程保持参考脚本的 Bowtie2 和 SAMtools 默认行为。

## 参数

| 参数 | 必须 | 默认值 | 说明 |
|---|---:|---|---|
| `--input_votus`, `--input-votus`, `--input`, `-i` | 是 | — | vOTU FASTA；支持 `.fa`、`.fna`、`.fasta` |
| `--input_reads`, `--input-reads`, `--reads`, `-r` | 是 | — | 推荐提供双端 reads 目录；也兼容 `R1,R2;R1,R2` |
| `--output_dir`, `--out`, `-o` | 是 | — | 输出目录；主流程固定为 `05_votu_mapping` |
| `--threads`, `-t` | 否 | `8` | 总线程预算；CoverM 使用该线程数 |
| `--conda_env_dir`, `-c` | 是 | — | 包含 `Virome-mapping` 环境的上级目录 |
| `--sample-jobs` | 否 | 自动 | 并发处理的样本数；自动模式最多 4 个 |
| `--bowtie2-threads` | 否 | 自动 | 每个并发样本的 Bowtie2 线程数 |
| `--samtools-threads` | 否 | 自动 | 每个并发样本的 SAMtools 附加线程数；允许 `0` |
| `--sort-memory` | 否 | `4G` | samtools sort 每线程内存，支持整数或 K/M/G 后缀 |
| `--sort-compression-level` | 否 | SAMtools 默认 | BAM 压缩等级 `0–9`；低值更快、高值更省磁盘 |
| `--bowtie2-index-offrate` | 否 | Bowtie2 默认 | Bowtie2 索引 SA 采样率；较低值增加索引内存并可能加快多命中搜索 |
| `--bowtie2-preset` | 否 | `very-sensitive` | `very-fast`、`fast`、`sensitive`、`very-sensitive` |
| `--bowtie2-orientation` | 否 | `fr` | 双端方向：`fr`、`rf` 或 `ff` |
| `--bowtie2-local` / `--bowtie2-end-to-end` | 否 | end-to-end | 局部或端到端比对 |
| `--bowtie2-dovetail` | 否 | 关闭 | 将 dovetail 配对视为 concordant |
| `--bowtie2-no-contain` | 否 | 关闭 | 不把一端完全包含另一端的情况视为 concordant |
| `--bowtie2-no-overlap` | 否 | 关闭 | 不把两端重叠的情况视为 concordant |
| `--bowtie2-no-mixed` | 否 | 关闭 | 关闭配对失败后的单端回退搜索 |
| `--bowtie2-no-discordant` | 否 | 关闭 | 不报告 discordant 配对 |
| `--bowtie2-min-insert` | 否 | Bowtie2 默认 | 最小插入片段长度 `-I` |
| `--bowtie2-max-insert` | 否 | Bowtie2 默认 | 最大插入片段长度 `-X` |
| `--bowtie2-k` | 否 | Bowtie2 默认 | 每条 read 最多报告的比对数 `-k` |
| `--bowtie2-seed` | 否 | Bowtie2 默认 | Bowtie2 随机种子 |
| `--bowtie2-score-min` | 否 | Bowtie2 默认 | 最低得分函数，例如 `L,-0.6,-0.6` |
| `--bowtie2-trim5` | 否 | `0` | 从每条 read 的 5′ 端裁剪的碱基数 |
| `--bowtie2-trim3` | 否 | `0` | 从每条 read 的 3′ 端裁剪的碱基数 |
| `--bowtie2-no-unal` | 否 | 关闭 | 不把未比对 reads 写入 BAM，减少体积和 I/O |
| `--coverm-methods` | 否 | `rpkm,tpm` | CoverM 指标，英文逗号分隔 |
| `--coverm-min-read-aligned-length` | 否 | CoverM 默认 `0` | 单条 read 最少比对碱基数 |
| `--coverm-min-mapq` | 否 | CoverM 默认 `0` | 最低比对 MAPQ，范围 `0–254`；设为 `0` 时 CoverM 仍排除 MAPQ 255 |
| `--coverm-min-read-percent-identity` | 否 | CoverM 默认 `0` | 单条 read 最低一致性百分比 |
| `--coverm-min-read-aligned-percent` | 否 | CoverM 默认 `0` | 单条 read 最低比对覆盖百分比 |
| `--coverm-min-read-aligned-length-pair` | 否 | CoverM 默认 | 一对 reads 合计最少比对碱基数；会要求 proper pair |
| `--coverm-min-read-percent-identity-pair` | 否 | CoverM 默认 | 一对 reads 的最低整体一致性百分比；会要求 proper pair |
| `--coverm-min-read-aligned-percent-pair` | 否 | CoverM 默认 | 一对 reads 的最低整体比对覆盖百分比；会要求 proper pair |
| `--coverm-trim-min` | 否 | CoverM 默认 `5` | `trimmed_mean` 去除的低覆盖位置百分位；仅与该方法一起使用 |
| `--coverm-trim-max` | 否 | CoverM 默认 `95` | `trimmed_mean` 保留到的高覆盖位置百分位；仅与该方法一起使用 |
| `--coverm-proper-pairs-only` | 否 | 关闭 | 只使用 proper-pair 比对 |
| `--coverm-exclude-supplementary` | 否 | 关闭 | 排除 supplementary 比对 |
| `--coverm-include-secondary` | 否 | 关闭 | 纳入 CoverM 默认排除的 secondary 比对 |
| `--coverm-min-covered-fraction` | 否 | CoverM 默认 `0` | 覆盖比例低于阈值的 vOTU 记为 0，范围 `0–1` |
| `--coverm-contig-end-exclusion` | 否 | CoverM 默认 `75` | 计算时从 vOTU 两端各排除的碱基数 |
| `--coverm-output-format` | 否 | `dense` | `dense` 或 `sparse` |
| `--coverm-no-zeros` | 否 | 关闭 | 不输出丰度为 0 的 vOTU |
| `--dry-run` | 否 | 关闭 | 只显示计划，不创建输出 |
| `--resume` | 否 | 关闭 | 相同输入、环境和参数下跳过指纹验证通过的步骤 |
| `--force` | 否 | 关闭 | 仅清理该模块管理的结果后重新运行 |
| `--help`, `-h` | 否 | — | 显示完整英文帮助 |

`--coverm-methods` 支持 CoverM contig 官方方法：`mean`、`trimmed_mean`、
`coverage_histogram`、`covered_fraction`、`covered_bases`、`variance`、`length`、
`count`、`metabat`、`reads_per_base`、`anir`、`rpkm` 和 `tpm`。其中
`coverage_histogram` 和 `metabat` 会改变表格结构，通常不应与常规单值指标混用。
三个 `*-pair` 阈值中的任意一个启用时，MetaVirome 会按 CoverM 的要求自动加入
`--proper-pairs-only`；无需再手动重复指定该开关。

## 主流程中的 mapping

`MetaVirome main-run` 会自动使用输入 reads 和
`02_votus_cluster/vOTUs.fasta`，把结果写入 `05_votu_mapping/`。主流程不开放 mapping
高级调节参数，固定采用参考脚本默认设置：Bowtie2 `--very-sensitive`、samtools sort
每线程内存 `4G`、CoverM `--methods rpkm tpm`。需要高级参数时，单独运行
`MetaVirome run votus-mapping`。

## 输出目录

```text
05_votu_mapping/
├── votus_mapping_run.json
├── samples.tsv
├── bowtie2_index/
│   ├── vOTUs.*.bt2 或 vOTUs.*.bt2l
│   └── index_manifest.json
├── bam/
│   ├── Sample.sorted.bam
│   └── Sample.sorted.bam.bai
├── flagstat/
│   └── Sample.flagstat.txt
├── logs/
│   ├── votus_mapping.log
│   ├── bowtie2_index.log
│   ├── Sample.mapping.log
│   ├── Sample.bowtie2.stderr.log
│   ├── coverm_abundance.log
│   └── 每一步对应的 .log.json
└── vOTU_abundance_rpkm_tpm.tsv
```

Bowtie2 比对率摘要保存在每个样本的 `*.bowtie2.stderr.log`；SAMtools 的总 reads、
mapped、properly paired 等统计保存在 `flagstat/`；完整命令、线程分配、环境检查、
步骤状态和错误 traceback 记录在 `logs/votus_mapping.log`。

相同配置中断后使用 `--resume`。修改 reads、参数或环境后，应使用 `--force` 或新
输出目录。不同样本的 BAM 可独立续跑；只要索引仍通过验证，一个样本重跑不会强制
重跑其他已经验证成功的样本，但 CoverM 汇总表会重新生成。
