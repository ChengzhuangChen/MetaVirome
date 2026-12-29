# virus-identification

**简体中文** · [繁體中文](README.zh-TW.md)

输出目录：`-o` 默认指定结果根目录，自动添加 `01_virus_identification/`；已指定标准模块目录则直接使用。
已有运行记录的旧目录保留原布局。详见[输出目录与零结果说明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.md)。

使用 VIBRANT、VirSorter2 和 geNomad 从组装 contigs 中鉴定病毒序列。
命令行中的 `MetaVirome run virus-identification --help` 和 `-h` 提供完整英文
参数说明；本 README 保持中文，便于项目安装和分析逻辑说明。

## 命令

```bash
MetaVirome run virus-identification \
    --input_contigs /path/to/contigs.fasta \
    --output_dir /path/to/01_virus_identification \
    --methods all \
    --len 5000 \
    --threads 20 \
    --db_dir /path/to/MetaVirome_db \
    --conda_env_dir /path/to/MetaVirome_conda_environments
```

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--input_contigs`, `-i` | 必需 | 输入 `.fa` 或 `.fasta` contigs |
| `--output_dir`, `-o` | 必需 | 模块输出目录 |
| `--methods`, `--method`, `-m` | `all` | `all`、`int`、`un`、`vb`、`vs2` 或 `gn` |
| `--len`, `-len`, `-l` | `5000` | 三个工具统一使用的最短 contig 长度；最低 `1000` bp |
| `--threads`, `-t` | `8` | 每个工具的线程数 |
| `--db_dir`, `-d` | 必需 | `MetaVirome_db` 根目录 |
| `--conda_env_dir`, `-c` | 必需 | 独立 Conda 环境上级目录 |
| `--virsorter-min-score` | `0.5` | VirSorter2 最低评分 |
| `--resume` | 关闭 | 相同配置续跑，并跳过已经确认完成的步骤 |
| `--force` | 关闭 | 清理该模块管理的旧结果后从头运行 |
| `--dry-run` | 关闭 | 只显示所有 `conda run` 命令 |

## 输出目录与续跑策略

默认只允许使用新的输出目录或不含 MetaVirome 模块结果的目录。如果目录中已经
存在一次 `virus-identification` 的结果，用户必须明确选择一种策略：

- `--resume`：仅当分析参数、输入路径、输入文件 SHA-256、所选数据库目录清单和
  Conda `conda-meta` 包记录均与上次记录一致时允许续跑；步骤记录必须为
  `completed`，且当前全部输出文件的大小和 SHA-256
  必须与步骤完成时一致，才会跳过该步骤；任一上游步骤需要重跑时，其步骤目录和
  全部下游步骤目录都会在重建前安全清理；
- `--force`：删除 `input/`、`VIBRANT/`、`VirSorter2/`、`geNomad/`、
  `consensus/`、`logs/` 和旧运行记录，然后从头运行。输出目录中的其他用户文件
  不会被删除；
- `--resume` 与 `--force` 不能同时使用。

每次运行的整体状态和完整参数保存在
`virus_identification_run.json`。如果修改了 `--len`、软件阈值、鉴定方法或输入
文件，应使用新的输出目录或显式使用 `--force`。

如果上一次运行中 VIBRANT 目录不完整且缺少目标 FASTA，MetaVirome 不会向这个
目录继续追加内容，而是要求用户使用 `--force` 安全地重新开始。

## 数据库自动解析

用户只需要把 `--db_dir` 指向统一数据库根目录：

```text
/path/to/MetaVirome_db/
├── VIBRANT_db/
│   ├── databases/
│   └── files/
├── VirSorter2_db/
└── geNomad_db/
```

MetaVirome 自动把三个工具分别连接到上述目录。VirSorter2 会显式执行
`--db-dir /path/to/MetaVirome_db/VirSorter2_db`，不依赖用户主目录中保存的
VirSorter2 默认数据库配置。数据库下载、初始化和版本选择由安装教程负责，运行
流程只读取这些已经准备好的目录。

## 工具高级参数

这些参数只用于独立命令 `MetaVirome run virus-identification`。未提供时不会改变
主流程的脚本默认行为。
如果当前 `--methods/-m` 没有运行某个软件，却显式提供了该软件的高级参数，
命令会直接报错，不会静默忽略该参数。

### VIBRANT

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--vibrant-min-orfs` | VIBRANT 默认值 4 | scaffold 最少 ORF 数，不能小于 4 |
| `--vibrant-virome` | 关闭 | 输入数据大部分预期为病毒时启用 virome 模式 |
| `--vibrant-no-plot` | 关闭 | 跳过结果图形生成 |

### VirSorter2

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--virsorter-include-groups` | 工具默认值 | 英文逗号分隔的病毒组或自定义分类器名称 |
| `--virsorter-provirus-off` | 关闭 | 跳过前病毒步骤以缩短运行时间 |
| `--virsorter-max-orf-per-seq` | 不设置 | 长序列 ORF 抽样上限；要求同时关闭前病毒步骤 |
| `--virsorter-prep-for-dramv` | 关闭 | 可选；启用时生成并检查 DRAM-v 兼容文件 |
| `--virsorter-keep-original-seq` / `--virsorter-trim-original-seq` | 保留 | 是否保留完整病毒预测的原始序列 |
| `--virsorter-remove-tmpdir` / `--virsorter-keep-tmpdir` | 删除 | 是否删除临时目录 |

VirSorter2 官方内置组包括 `dsDNAphage`、`NCLDV`、`RNA`、`ssDNA` 和
`lavidaviridae`。程序不限制这里的名称，以便使用用户在 VirSorter2 中安装的
自定义分类器。

### geNomad

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--genomad-splits` | 不设置 | MMseqs2 搜索拆分数；增大可降低内存占用 |
| `--genomad-taxonomy-mode` | `current-default` | `current-default` 或 `lenient` |
| `--genomad-filter-preset` | `tool-default` | 工具默认、严格或宽松的后分类过滤 |
| `--genomad-min-score` | 工具默认值 | 最低分类得分；不能与 conservative/relaxed 预设同时使用 |
| `--genomad-sensitivity` | 工具默认值 | MMseqs2 标记搜索灵敏度 |
| `--genomad-restart` | 关闭 | 覆盖已有中间结果 |
| `--genomad-disable-find-proviruses` | 关闭 | 跳过前病毒识别 |
| `--genomad-disable-nn-classification` | 关闭 | 跳过神经网络和聚合分类 |
| `--genomad-verbose` | 关闭 | 显示 geNomad 日志；原脚本默认为 quiet |
| `--genomad-keep-intermediate` | 关闭 | 保留中间文件；原脚本默认为 cleanup |

MetaVirome 以最新版 geNomad 为目标。`current-default` 不传递额外 taxonomy
参数，使用 geNomad 当前默认行为；`lenient` 会添加 `--lenient-taxonomy`。
旧版本的 `--conservative-taxonomy` 已从 MetaVirome 中删除。

`--genomad-filter-preset conservative` 控制的是结果过滤严格程度，并不是旧版
`--conservative-taxonomy` 的直接替代，因此主流程不会默认启用它。

例如，在内存受限的服务器上运行新版 geNomad：

```bash
MetaVirome run virus-identification \
    -i contigs.fasta -o virus_identification -m gn \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments \
    --genomad-filter-preset conservative \
    --genomad-splits 8
```

## main-run 默认配置

`MetaVirome main-run` 使用 `main-run-defaults` profile：

- VIBRANT：不启用 `-virome`、`-no_plot` 或自定义 ORF 阈值；
- VirSorter2：`--keep-original-seq --rm-tmpdir --min-score 0.5 ... all`；
- geNomad：最新版 `end-to-end` 默认 taxonomy，使用 `--quiet --cleanup`，后分类
  过滤采用工具默认值；
- `--len`、`--threads` 和鉴定方法仍以 main-run 用户参数为准。

因此，新增高级参数不会隐式改变完整主流程。

## 方法逻辑

运行任一方法前，MetaVirome 都先在核心 `MetaVirome` 环境中按 `--len/-len/-l`
过滤原始 FASTA。VIBRANT、VirSorter2、geNomad 和最终集合计算使用同一个过滤后
的 FASTA，因此 `gn`、`un` 等模式也遵守相同的长度阈值。长度阈值最低为
`1000` bp，默认是 `5000` bp。

- `all`：运行 VIBRANT、VirSorter2 和 geNomad，至少两种方法支持才保留；
- `int`：运行三个工具，仅保留 VIBRANT ∩ VirSorter2 ∩ geNomad 的严格交集；
- `un`：运行三个工具，保留 VIBRANT ∪ VirSorter2 ∪ geNomad 的并集；
- `vb`：只运行 VIBRANT，所有 VIBRANT 预测进入最终集合；
- `vs2`：只运行 VirSorter2；
- `gn`：只运行 geNomad。

单工具模式分别生成 `vibrant_only.fasta`、`virsorter2_only.fasta` 或
`genomad_only.fasta`，同时仍生成供后续模块统一调用的
`consensus/final_virus_contigs.fasta`。

VirSorter2 不再使用 SIF/Apptainer，正式流程在
`Virome-VirSorter2` 环境中运行：

```bash
virsorter run \
    --keep-original-seq \
    --rm-tmpdir \
    -i contigs.fasta \
    -w output/pass \
    --min-length 5000 \
    --min-score 0.5 \
    -j 20 \
    --db-dir /path/to/MetaVirome_db/VirSorter2_db \
    all
```

## 共识映射

各工具结果先映射回原始 contig ID。支持以下常见标题变化：

- VirSorter2：`contig||full`、`contig||provirus...`；
- geNomad：`contig|provirus_...`、`contig_provirus_1`；
- VIBRANT：`contig_fragment_1`；
- 坐标后缀：`contig|123-456`。

标题无法匹配时，使用完整序列 SHA-256 匹配作为兜底。无法映射的预测不会
静默丢弃，而是记录到 `unmatched_prediction_headers.tsv`。如果某个非空预测
FASTA 中没有任何记录能够映射回过滤后的输入，流程会直接报错，提示检查标题
格式。VIBRANT 启动前，MetaVirome 会验证输入为非空的 IUPAC 核酸 FASTA，并
拒绝 VIBRANT 不兼容的、包含 `fragment` 的输入序列标题。只有输入验证通过、
运行日志不含明确错误且 VIBRANT 明确报告 `No phages found` 时，MetaVirome 才会
生成合法的空结果 FASTA，让其他工具和集合计算继续运行。非法核酸字符、空序列、
不兼容标题或 VIBRANT 错误日志都会使该步骤失败，不会再被误判成零命中。

## 日志和错误诊断

运行日志统一使用英文，便于用户搜索软件官方报错和在 GitHub issue 中提供信息。

- `logs/virus_identification.log`：总流程日志。记录完整配置和输入 SHA-256、执行
  计划、数据库与 Conda 环境预检、步骤开始/完成/跳过、失败类型、Python traceback、
  恢复运行建议和最终结果路径；
- `logs/length_filter.log`、`VIBRANT.log`、`VirSorter2.log`、`geNomad.log` 和
  `consensus.log`：各步骤详细日志。记录 UTC 开始与结束时间、主机平台、Conda
  环境、工作目录、完整命令、外部软件原始输出、运行耗时、返回码和预期输出检查；
- 每个步骤日志旁边的 `*.log.json`：机器可读执行记录，包含状态、命令、返回码、
  耗时、缺失输出以及已生成文件的大小和修改时间；
- `virus_identification_run.json`：整个模块的运行状态和配置记录。

命令失败时，终端会显示简短英文错误并指向总流程日志。应先查看
`virus_identification.log` 最后的 `ERROR` 区域，再打开其中指出的最近步骤日志。
使用 `--resume` 时，总流程日志会追加本次续跑记录；使用 `--force` 时，模块管理的
旧日志会和旧结果一起清理。

## 输出

```text
01_virus_identification/
├── virus_identification_run.json
├── input/
│   ├── contigs_min_5000bp.fasta
│   └── length_filter_summary.tsv
├── VIBRANT/
├── VirSorter2/
│   └── pass/
│       ├── final-viral-combined.fa
│       └── for-dramv/                    # 仅启用 --virsorter-prep-for-dramv
│           ├── final-viral-combined-for-dramv.fa
│           └── viral-affi-contigs-for-dramv.tab
├── geNomad/
├── consensus/
│   ├── final_virus_contigs.fasta
│   ├── consensus_2of3.fasta             # -m all
│   ├── consensus_2of3.ids.txt            # -m all
│   ├── intersection_3of3.fasta           # -m int
│   ├── intersection_3of3.ids.txt          # -m int
│   ├── union_1of3.fasta                    # -m un
│   ├── union_1of3.ids.txt                  # -m un
│   ├── vibrant_only.fasta                   # -m vb
│   ├── virsorter2_only.fasta                # -m vs2
│   ├── genomad_only.fasta                   # -m gn
│   ├── virus_method_support.tsv
│   ├── set_relationship_summary.tsv
│   └── unmatched_prediction_headers.tsv
└── logs/
    ├── virus_identification.log
    ├── length_filter.log
    ├── length_filter.log.json
    ├── VIBRANT.log
    ├── VIBRANT.log.json
    ├── VirSorter2.log
    ├── VirSorter2.log.json
    ├── geNomad.log
    ├── geNomad.log.json
    ├── consensus.log
    └── consensus.log.json
```

后续流程统一使用 `consensus/final_virus_contigs.fasta`。
每次只生成当前模式对应的一套筛选 FASTA；`final_virus_contigs.fasta` 始终
指向当前模式的最终结果。

## 官方参数参考

- [AnantharamanLab/VIBRANT](https://github.com/AnantharamanLab/VIBRANT)
- [jiarong/VirSorter2](https://github.com/jiarong/VirSorter2)
- [apcamargo/genomad](https://github.com/apcamargo/genomad)
