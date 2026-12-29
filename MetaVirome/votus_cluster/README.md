# votus-cluster 子命令

**简体中文** · [繁體中文](README.zh-TW.md)

输出目录：`-o` 默认指定结果根目录，自动添加 `02_votus_cluster/`；已指定标准模块目录则直接使用。
已有运行记录的旧目录保留原布局。详见[输出目录与零结果说明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.md)。

`MetaVirome run votus-cluster` 接收 `virus-identification` 产生的病毒序列，依次完成：

1. CheckV 初次质量评估；
2. 基于 CheckV 结果过滤序列；
3. 使用 MMseqs2 进行核苷酸聚类；
4. 校验并发布标准 vOTU 代表序列和聚类成员表；
5. 对最终 vOTUs 再次运行 CheckV。

最终标准结果为 `vOTUs.fasta`，供宿主预测、分类、reads 回贴等后续模块使用。

## 输入和输出路径

完整主流程约定的前两个模块目录为：

```text
/用户自定义输出根目录/
├── 01_virus_identification/
└── 02_votus_cluster/
```

推荐输入文件为：

```text
/用户自定义输出根目录/01_virus_identification/consensus/final_virus_contigs.fasta
```

独立运行时，`-o` 默认是结果根目录，自动追加 `02_votus_cluster`；
若已写到标准模块目录则直接使用，不会重复嵌套。推荐写法：

```bash
MetaVirome run votus-cluster \
    -i /path/to/01_virus_identification/consensus/final_virus_contigs.fasta \
    -o /path/to/02_votus_cluster \
    -t 20 \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

## 默认处理逻辑

第一次质量评估近似执行：

```bash
checkv end_to_end INPUT checkv_initial \
    --remove_tmp -d MetaVirome_db/checkv_db -t THREADS
```

默认 CheckV 后置过滤规则为：

```text
checkv_quality == "Not-determined"
OR (viral_genes == 0 AND (host_genes > 0 OR provirus == Yes))
```

聚类前排除 Not-determined，即使关闭宿主证据过滤也不保留。默认不设置完整度或污染度阈值。聚类后代表序列的 CheckV 评估不受影响。

**默认过滤不是宿主侧翼切除。** `--checkv-provirus-policy retain` 沿用原始流程，
保留通过过滤的完整 contig。若用于 AMG 或宿主相关分析，可显式选择 `trim`，按
CheckV `contamination.tsv` 的 `region_types` 和 `region_coords_bp` 提取病毒区域；
`exclude` 则排除所有被 CheckV 标记为 provirus 的保留序列。不会根据名称猜测区域。
这些操作发生在默认证据过滤之后，不会重新纳入已被过滤掉的序列。

`trim` 为各病毒区域创建 `原始ID__provirus_编号`，并将原始 ID、1-based 闭区间坐标、
原始长度及保留/排除原因写入 `checkv_filter/sequence_regions.tsv`。
`--checkv-region-min-length` 默认 1000 bp；主流程选择 trim 时自动使用主流程 `--len`。
`filtered_quality_summary.tsv` 仍描述提取前的原始 contig，不应解释为提取后区域的 QC；
最终 `vOTUs_quality_summary.tsv` 会对实际代表序列重新评估。

默认聚类近似执行：

```bash
mmseqs easy-cluster FILTERED_FASTA OUTPUT_PREFIX TMP_DIR \
    --min-seq-id 0.95 -c 0.85 --cov-mode 1 \
    --cluster-mode 2 -e 1e-5 --cluster-reassign \
    --threads THREADS -v 2
```

聚类完成后，MetaVirome 会验证：

- 每条过滤后序列必须且只能属于一个聚类；
- 每个代表序列必须存在于聚类成员表；
- 代表序列 FASTA 与聚类表中的代表 ID 必须完全一致。

验证通过后发布 `vOTUs.fasta`，随后再次运行 CheckV：

```bash
checkv end_to_end vOTUs.fasta checkv_votus \
    --remove_tmp -d MetaVirome_db/checkv_db -t THREADS
```

## 参数

| 参数 | 必须 | 默认值 | 说明 |
|---|---:|---|---|
| `--input_viruses`, `--input-viruses`, `--input`, `-i` | 是 | — | 输入病毒 FASTA，支持 `.fa`、`.fna`、`.fasta`。 |
| `--output_dir`, `--out`, `-o` | 是 | — | 结果根目录；自动追加 `02_votus_cluster/`，已指定标准模块目录则直接使用。 |
| `--threads`, `-t` | 否 | `8` | CheckV 和 MMseqs2 使用的线程数。 |
| `--db_dir`, `--db`, `-d` | 是 | — | MetaVirome 数据库根目录；自动使用其中的 `checkv_db`。 |
| `--conda_env_dir`, `-c` | 是 | — | Conda 环境根目录；自动使用 `Virome-CheckV` 和 `Virome-MMseqs2`。 |
| `--checkv-remove-tmp` / `--checkv-keep-tmp` | 否 | 删除 | 删除或保留两次 CheckV 的临时文件。 |
| `--checkv-filter-host-evidence` / `--no-checkv-filter-host-evidence` | 否 | 开启 | 开启或关闭默认宿主/前噬菌体证据过滤规则。 |
| `--checkv-require-viral-genes` | 否 | 关闭 | 删除 CheckV 报告 `viral_genes=0` 的全部序列。 |
| `--checkv-provirus-policy` | 否 | `retain` | `retain` 保留完整 contig；`trim` 提取病毒区域；`exclude` 排除前噬菌体。 |
| `--checkv-region-min-length` | 否 | `1000` | trim 模式下病毒区域最短长度，最低 1000 bp。 |
| `--checkv-min-completeness` | 否 | 不过滤 | 删除 completeness 低于指定百分比的序列，范围 `0–100`。 |
| `--checkv-remove-missing-completeness` | 否 | 关闭 | 同时删除 completeness 为 `NA` 的序列；要求设置最低完整度。 |
| `--checkv-max-contamination` | 否 | 不过滤 | 删除 contamination 高于指定百分比的序列，范围 `0–100`。 |
| `--checkv-allowed-qualities` | 否 | 保留四个已判定等级 | 逗号分隔的保留等级。 |
| `--mmseqs-min-seq-id` | 否 | `0.95` | MMseqs2 最低核苷酸序列一致性。 |
| `--mmseqs-coverage` | 否 | `0.85` | MMseqs2 最低比对覆盖度，即 `-c`。 |
| `--mmseqs-cov-mode` | 否 | `1` | 覆盖度模式，允许 `0–5`；模式 1 对 target 应用阈值。 |
| `--mmseqs-cluster-mode` | 否 | `2` | 聚类模式，允许 `0–3`；模式 2 为按序列长度进行 greedy clustering。 |
| `--mmseqs-evalue` | 否 | `1e-5` | 最大比对 E-value，必须大于 0。 |
| `--mmseqs-cluster-reassign` / `--no-mmseqs-cluster-reassign` | 否 | 开启 | 开启或关闭级联聚类成员重新分配。 |
| `--mmseqs-sensitivity` | 否 | MMseqs2 默认 | 预过滤灵敏度 `-s`，范围 `1.0–7.5`。 |
| `--mmseqs-kmer-size` | 否 | MMseqs2 默认 | k-mer 长度 `-k`；`0` 表示自动选择。 |
| `--mmseqs-max-seqs` | 否 | MMseqs2 默认 | 每条 query 的最大预过滤结果数。 |
| `--mmseqs-seq-id-mode` | 否 | MMseqs2 默认 | 一致性分母：`0`=比对长度，`1`=较短序列，`2`=较长序列。 |
| `--mmseqs-min-aln-len` | 否 | MMseqs2 默认 | 最短比对长度。 |
| `--mmseqs-cluster-steps` | 否 | MMseqs2 默认 | 级联聚类步数，范围 `1–9`。 |
| `--mmseqs-single-step-clustering` | 否 | 关闭 | 使用单步聚类；必须同时关闭 cluster reassign。 |
| `--mmseqs-split-memory-limit` | 否 | MMseqs2 默认 | 每个数据库分块的最大内存，例如 `32G`。 |
| `--mmseqs-db-load-mode` | 否 | MMseqs2 默认 | 加载模式：`0`=auto、`1`=fread、`2`=mmap、`3`=mmap+touch。 |
| `--mmseqs-mask-mode` | 否 | MMseqs2 默认 | 低复杂度屏蔽：`0`=关闭、`1`=开启。 |
| `--mmseqs-mask-lower-case` / `--no-mmseqs-mask-lower-case` | 否 | MMseqs2 默认 | 明确设置小写残基是否参与 k-mer 搜索。 |
| `--mmseqs-verbosity` | 否 | `2` | MMseqs2 日志等级，允许 `0–3`。 |
| `--keep-mmseqs-tmp` | 否 | 关闭 | 保留 MMseqs2 临时目录以便排错。 |
| `--dry-run` | 否 | 关闭 | 只显示执行计划，不创建输出或运行软件。 |
| `--resume` | 否 | 关闭 | 在输入和配置完全一致时续跑，并跳过已验证步骤。 |
| `--force` | 否 | 关闭 | 清理本模块管理的旧结果后重新运行。 |
| `--help`, `-h` | 否 | — | 显示英文参数和详细说明。 |

## CheckV 高级过滤条件

高级过滤条件采用“任意一个条件命中即删除”的组合方式：

- `--checkv-require-viral-genes`：`viral_genes == 0` 时删除；
- `--checkv-min-completeness X`：数值型 completeness 小于 `X` 时删除；
- `--checkv-remove-missing-completeness`：同时删除 completeness 为 `NA` 的序列；
- `--checkv-max-contamination X`：数值型 contamination 大于 `X` 时删除；
- `--checkv-allowed-qualities`：仅保留列出的 CheckV 等级。

允许的质量等级为：`Complete`、`High-quality`、`Medium-quality`、
`Low-quality`。

这些选项是 MetaVirome 对 CheckV `quality_summary.tsv` 的后置筛选，不是
`checkv end_to_end` 的原生命令参数。

示例：

```bash
MetaVirome run votus-cluster \
    -i /path/to/01_virus_identification/consensus/final_virus_contigs.fasta \
    -o /path/to/02_votus_cluster \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments \
    --checkv-min-completeness 50 \
    --checkv-remove-missing-completeness \
    --checkv-max-contamination 10 \
    --checkv-allowed-qualities Complete,High-quality,Medium-quality
```

## ID 一致性和空结果处理

输入 FASTA 标题中第一个空白字符前的内容作为序列 ID。输入 FASTA ID、CheckV
`contig_id` 以及 MMseqs2 成员 ID 必须保持一致且唯一。

- FASTA 或 CheckV 表中存在重复 ID 时立即失败；
- CheckV ID 和 FASTA ID 集合必须完全一致；
- FASTA 序列缺少 CheckV 记录时，该序列不会进入过滤后 FASTA；
- CheckV 表含有 FASTA 中不存在的 ID 时，同样视为结果完整性错误；
- ID 不一致时，程序先写出审计文件，再在 MMseqs2 启动前终止；
- 日志列出前 10 个异常 ID，`filter_summary.tsv` 记录两类异常的完整数量；
- 对最终 `vOTUs.fasta` 运行 CheckV 时，`quality_summary.tsv` 也必须恰好包含
  每一个 vOTU ID，不允许缺失或出现额外 ID。

如果全部序列被过滤，流程也会在 MMseqs2 启动前终止，但以下诊断文件会先完整写出：

- `filtered_quality_summary.tsv`
- `removed_by_checkv_filter.ids.txt`
- `filter_summary.tsv`

因此错误信息中提到的过滤报告始终可供检查，不会再出现“先报错、报告尚未生成”的情况。

## 环境和数据库

```text
MetaVirome_conda_environments/
├── Virome-CheckV/
└── Virome-MMseqs2/

MetaVirome_db/
└── checkv_db/
```

程序会在第一个耗时步骤启动前统一检查数据库和两个 Conda 环境，然后通过
`conda run --prefix` 调用，无需用户手动激活环境。

## 输出文件

```text
02_votus_cluster/
├── checkv_initial/
│   └── quality_summary.tsv
├── checkv_filter/
│   ├── filtered_viruses.fasta
│   ├── filtered_quality_summary.tsv
│   ├── removed_by_checkv_filter.ids.txt
│   └── filter_summary.tsv
├── mmseqs/
│   ├── votus_rep_seq.fasta
│   └── votus_cluster.tsv
├── checkv_votus/
│   └── quality_summary.tsv
├── logs/
│   ├── votus_cluster.log
│   ├── checkv_initial.log
│   ├── checkv_filter.log
│   ├── mmseqs_votu_cluster.log
│   ├── publish_votu_outputs.log
│   └── checkv_votus.log
├── vOTUs.fasta
├── vOTU_clusters.tsv
├── vOTU_clustering_summary.tsv
├── vOTUs_quality_summary.tsv
└── votus_cluster_run.json
```

每个步骤日志还会生成对应的 `.log.json` 状态记录。`filter_summary.tsv` 包含过滤
数量、删除原因、质量等级以及 FASTA/CheckV ID 一致性统计。

## 输出目录复用

- 新任务：使用新目录，不添加 `--resume` 或 `--force`；
- 输入和全部参数完全相同：使用 `--resume`；
- 修改输入、路径或任一参数：使用 `--force`，或者改用新输出目录；
- `--resume` 和 `--force` 不能同时使用。

续跑会核对完整参数、输入路径、输入文件 SHA-256、CheckV 数据库目录清单、
CheckV/MMseqs2 Conda 包记录、步骤状态以及每个步骤输出文件
的 SHA-256。上游步骤需要重跑时，模块会重新生成其下游结果，防止旧 CheckV 或
MMseqs2 结果与新参数混用。

## 软件官方文档

- [CheckV](https://pypi.org/project/checkv/)
- [MMseqs2](https://github.com/soedinglab/MMseqs2)
