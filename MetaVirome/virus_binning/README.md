# virus-binning 子命令

**简体中文** · [繁體中文](README.zh-TW.md)

输出目录：`-o` 默认指定结果根目录，自动添加 `06_virus_binning/`；已指定标准模块目录则直接使用。
已有运行记录的旧目录保留原布局。详见[输出目录与零结果说明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.md)。

`MetaVirome run virus-binning` 使用 vRhyme 对病毒 contig 进行分箱，重构病毒宏基因组组装基因组（vMAG）。默认采用最终 vOTU 聚类前的 CheckV curated 病毒 contig。

主流程默认输入为：

```text
02_votus_cluster/checkv_filter/filtered_viruses.fasta
06_virus_binning/viral_contig_mapping/bam/*.sorted.bam
```

主流程输出固定为：

```text
06_virus_binning/
```

该模块不需要 MetaVirome 数据库，只调用：

```text
/path/to/MetaVirome_conda_environments/Virome-vRhyme
/path/to/MetaVirome_conda_environments/Virome-mapping  # 仅在根据 reads 自动生成 BAM 时需要
```

`Virome-vRhyme` 环境中需要安装 vRhyme 及其运行依赖；自动生成 BAM 时还需要 `Virome-mapping` 环境。MetaVirome 使用环境绝对路径执行，无需用户手动运行 `conda activate`。

## 默认逻辑

```text
CheckV curated viral contigs + matching BAM files
  -> vRhyme coverage processing
  -> sequence feature calculation
  -> preset binning iterations
  -> protein redundancy scoring
  -> best iteration selection
  -> canonical MetaVirome output names
  -> retain one multi-record FASTA per vMAG/unbinned genome
  -> short-link analysis catalog (10 Ns by default)
  -> long-link CheckV catalog (1500 Ns by default)
  -> final vOTU clustering
  -> select the matching long-link representatives for final CheckV
```

vRhyme 官方建议至少使用 2–3 个样本的 BAM，以提高覆盖协方差信息；一个样本也可以运行。用于分箱的序列最低长度不能低于 2000 bp。短于阈值的病毒 contig 保留为未分箱病毒，不进入 bin 构建。

如果所有病毒序列均短于分箱阈值，MetaVirome 不启动 vRhyme，而是生成可审计的零分箱
结果，记录 `skip_reason=no_eligible_scaffolds`。contigs 模式仍构建全部未分箱病毒目录，
主流程继续后续聚类，不会因用户选择 `-l 1000` 而仅在分箱阶段中断。分箱下限仍为 2000 bp。

## BAM 输入

推荐把 reads 映射到与 `-i` 完全相同的 curated contig FASTA，再提供 BAM 目录：

```bash
MetaVirome run virus-binning \
    --input-mode contigs \
    -i /path/to/02_votus_cluster/checkv_filter/filtered_viruses.fasta \
    -b /path/to/06_virus_binning/viral_contig_mapping/bam \
    -o /path/to/06_virus_binning \
    -t 20 \
    -c /path/to/MetaVirome_conda_environments
```

`-b/--bam-input` 可以是单个 BAM 或目录，并可重复使用。目录只扫描顶层的 `*.bam`，不递归扫描子目录。MetaVirome 会在运行 vRhyme 前同时检查 BAM header 的 reference ID 与 reference length 是否和输入 FASTA 完全一致，防止误用针对旧 FASTA 建立的 BAM。

如果没有提供 `-b` 和 `--coverage-table`，可以使用 `-r/--input-reads` 让独立子命令自动调用 `Virome-mapping` 环境中的 Bowtie2 和 SAMtools。reads 支持目录自动配对或 `R1,R2;R1,R2` 表达式：

```bash
MetaVirome run virus-binning \
    --input-mode contigs \
    -i /path/to/02_votus_cluster/checkv_filter/filtered_viruses.fasta \
    -r /path/to/clean_reads \
    -o /path/to/06_virus_binning \
    -t 20 \
    -c /path/to/MetaVirome_conda_environments
```

自动 mapping 固定针对当前 `-i` FASTA 建立索引，并启用 `--no-unal --no-discordant`。结果写入 `06_virus_binning/viral_contig_mapping/bam/`，随后自动传递给 vRhyme。

在 `--input-mode votus` 下，如果没有提供 BAM、coverage table 或 reads，MetaVirome 会自动查找标准项目目录中的 `05_votu_mapping/bam/*.bam`。非标准位置可以使用 `--votu-mapping-dir /path/to/05_votu_mapping` 指定。自动复用要求存在状态为 completed 的 `votus_mapping_run.json`、对应的 `.bam.bai`，并核对原始 vOTU FASTA 内容指纹；随后还会检查 BAM reference ID 和长度。旧 FASTA 生成的 BAM 不会被静默复用。独立管理、没有 MetaVirome manifest 的 BAM 应通过 `-b` 显式提供。

## coverage table 输入

也可以提供 vRhyme 原生 `-c` 格式的 coverage table：

```bash
MetaVirome run virus-binning \
    --input-mode contigs \
    -i /path/to/02_votus_cluster/checkv_filter/filtered_viruses.fasta \
    --coverage-table /path/to/vRhyme_coverage_values.tsv \
    -o /path/to/06_virus_binning \
    -c /path/to/MetaVirome_conda_environments
```

BAM 和 coverage table 必须二选一。使用 coverage table 时，MetaVirome 会预检列数、数值、重复 scaffold、未知 scaffold及达到分箱长度阈值的 scaffold 是否齐全；read identity、末端 mask 和 coverage outlier 参数不适用。

## 参数

| 参数 | 必须 | 默认值 | 说明 |
|---|---:|---|---|
| `--input_votus`, `--input-votus`, `--input-contigs`, `--input-viruses`, `--input`, `-i` | 是 | — | 输入 curated 病毒 contig 或 vOTU FASTA |
| `--input-mode` | 否 | `contigs` | `contigs`：推荐且生成完整病毒基因组目录；`votus`：已去冗余输入的快速兼容模式 |
| `--bam-input`, `--bam`, `--bam-dir`, `-b` | 否 | 自动解析 | 显式 BAM 文件或 BAM 目录；可重复；与 `--coverage-table` 二选一 |
| `--coverage-table` | 否 | 自动解析 | vRhyme 原生 coverage table；与 BAM 输入二选一 |
| `--input_reads`, `--input-reads`, `--reads`, `-r` | 条件必须 | — | 未提供 BAM/coverage 时，用双端 reads 自动生成 BAM；支持 reads 目录或 `R1,R2;R1,R2` |
| `--votu-mapping-dir`, `--mapping-dir` | 否 | 自动查找 `05_votu_mapping` | `votus` 模式下指定已有 votus-mapping 输出目录或其 `bam/` 子目录 |
| `--output_dir`, `--out`, `-o` | 是 | — | 输出目录；主流程固定为 `06_virus_binning` |
| `--threads`, `-t` | 否 | `8` | vRhyme 并行进程数 |
| `--conda_env_dir`, `-c` | 是 | — | 包含 `Virome-vRhyme` 环境的上级目录 |
| `--proteins` | 否 | vRhyme 自动预测 | Prodigal 格式蛋白 FASTA；必须与 `--genes` 同时提供 |
| `--genes` | 否 | vRhyme 自动预测 | Prodigal 格式核酸基因 FASTA；必须与 `--proteins` 同时提供 |
| `--min-scaffold-length`, `-l` | 否 | `2000` | 用于分箱的最短序列；最低只能设置为 2000 bp |
| `--vrhyme-read-identity` | 否 | `0.97` | BAM 覆盖计算的 read 最低一致性 |
| `--vrhyme-mask` | 否 | `150` | vOTU 两端各屏蔽的覆盖碱基数 |
| `--vrhyme-outliers` | 否 | `4.0` | 去除超过平均值多少个标准差的覆盖异常值；`0` 关闭 |
| `--vrhyme-bin-size` | 否 | `2` | 每个 bin 的最少 scaffold 数 |
| `--vrhyme-iterations` | 否 | `20` | 分箱预设迭代数，范围 `10–20` |
| `--vrhyme-max-redundant-proteins`, `--vrhyme-red` | 否 | `50` | 报告 bin 时允许的最大冗余蛋白数 |
| `--vrhyme-coverage-threshold` | 否 | `0.80` | 判定 scaffold 在样本中存在的平均覆盖阈值 |
| `--vrhyme-model` | 否 | `hybrid` | `hybrid`、`ET` 或 `NN` |
| `--vrhyme-max-gc` | 否 | `0.20` | scaffold 两两比较前的最大 GC 距离 |
| `--vrhyme-min-kmer` | 否 | `0.60` | 最低四核苷酸频率相似度预筛选阈值 |
| `--vrhyme-max-edges` | 否 | 动态 `3–6` | 每个网络节点的最大边数；不指定时保留 vRhyme 动态默认值 |
| `--vrhyme-penalty-weight` | 否 | `0.20` | Cohen's d 覆盖距离惩罚权重 |
| `--vrhyme-penalty-number` | 否 | `10` | 最大覆盖距离惩罚数；vRhyme 还会结合样本数限制 |
| `--vrhyme-refine-members` | 否 | `4` | 成员数达到该值的候选 bin 执行细化 |
| `--vrhyme-keep-circular` | 否 | 关闭 | 保留环状/完整序列参与分箱 |
| `--vrhyme-prefix` | 否 | `vRhyme_#__` | 分箱序列名前缀；必须包含 `#` 作为 bin 编号占位符 |
| `--vrhyme-speed` | 否 | 关闭 | 允许数值库使用额外 CPU 线程，可能超过 `--threads` |
| `--catalog-linker-length` | 否 | `10` | 单记录分析目录中连接同一 vMAG contig 的短 N 间隔；用于 MMseqs2 及常规下游 |
| `--checkv-linker-length` | 否 | `1500` | CheckV 专用目录中连接同一 vMAG contig 的长 N 间隔 |
| `--dry-run` | 否 | 关闭 | 输出执行计划，不创建结果 |
| `--resume` | 否 | 关闭 | 相同输入、环境和参数下续跑 |
| `--force` | 否 | 关闭 | 清理该模块管理的旧结果后重新运行 |
| `--help`, `-h` | 否 | — | 显示完整英文帮助 |

独立子命令保留 vRhyme 官方默认的 `--vrhyme-max-redundant-proteins 50`，并开放高级调节项。主流程采用更保守的 `5`，用于降低高蛋白冗余 vMAG 进入最终目录的风险；NCLDV 等特殊数据可使用独立子命令调高该阈值。

## 输出目录

```text
06_virus_binning/
├── virus_binning_run.json
├── vrhyme_results/                    # 完整原始 vRhyme 输出
├── vRhyme_best_bins.membership.tsv    # 固定名称的最佳 bin 成员表
├── vRhyme_best_bins.summary.tsv       # 固定名称的最佳 bin 汇总表
├── vRhyme_best_bins_fasta/            # 固定名称的最佳 bin FASTA 目录
├── vRhyme_binning_summary.tsv         # MetaVirome 输出核验摘要
├── viral_genome_catalog.fasta         # 短连接的单记录分析目录
├── viral_genome_catalog_checkv.fasta  # 1500-N 的 CheckV 专用目录
├── viral_genome_catalog_genomes/      # 每个病毒基因组一个 FASTA；vMAG 保留多 contig
├── viral_genome_catalog.membership.tsv
├── viral_genome_catalog.summary.tsv
├── viral_contig_mapping/              # main-run 的分箱专用 BAM
└── logs/
    ├── virus_binning.log
    ├── vrhyme.log
    ├── publish_vrhyme.log
    └── 每一步对应的 .log.json
```

`contigs` 模式以 `viral_genome_catalog_genomes/` 作为不人为连接 contig 的标准基因组目录，同时发布两个明确分工的单记录表示：10-N 短连接目录用于 MMseqs2 聚类及常规下游，1500-N 长连接目录只用于 CheckV。最终 vOTU 代表确定后，MetaVirome 会按 ID 从长连接目录中抽取同一批代表，再进行最终 CheckV。所有未进入 bin 的病毒 contig 均保留为单序列病毒。`votus` 快速模式只发布 vRhyme 结果，不重复构建病毒基因组目录。

如果 vRhyme 正常退出但没有形成多-contig bin，MetaVirome 只有在官方 `log_vRhyme_*.log` 中找到明确的零分箱证据后，才会记录 zero-bin 结果并保留全部输入病毒；“退出码为 0 但没有结果和明确日志证据”会按错误处理，避免掩盖中断或异常。
