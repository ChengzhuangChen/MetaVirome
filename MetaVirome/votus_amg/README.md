# vOTU 辅助代谢基因鉴定

**简体中文** · [繁體中文](README.zh-TW.md)

输出目录：`-o` 默认指定结果根目录，自动添加 `08_votus_amg/`；已指定标准模块目录则直接使用。
已有运行记录的旧目录保留原布局。详见[输出目录与零结果说明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.md)。

`MetaVirome run votus-AMG` 使用 VirSorter2 与 DRAM-v 对 `votus-cluster` 生成的
`vOTUs.fasta` 进行辅助代谢基因（AMG）鉴定。

## 默认逻辑

```text
vOTUs.fasta
  └── VirSorter2 --prep-for-dramv
        ├── final-viral-combined-for-dramv.fa
        └── viral-affi-contigs-for-dramv.tab
              └── DRAM-v.py annotate
                    └── annotations.tsv
                          └── DRAM-v.py distill
                                └── vOTUs_AMGs.tsv
```

DRAM-v 的 `-v` 参数需要与输入 FASTA 配套的 VirSorter2 affi-contigs 表。因此，默认模式
会针对最终 `vOTUs.fasta` 重新执行一次 `--prep-for-dramv`，不会自动复用聚类前病毒序列
产生的 affi 表。

## 环境和数据库

核心 DRAM-v 环境：

```text
/path/to/MetaVirome_conda_environments/Virome-DRAM-v
```

数据库：

```text
/path/to/MetaVirome_db/dram_db
```

用户在命令中只需提供环境根目录和数据库根目录。程序会自动寻找
`dram_db/DRAM_CONFIG.json`、`dram_db/CONFIG` 或唯一的嵌套配置文件。
该配置必须指向已经完成 DRAM setup 的注释数据库；实际可用的 KEGG、KOfam、
dbCAN、MEROPS 或 UniRef 等数据库会直接影响 `annotations.tsv` 和 AMG 结果内容。

默认自动准备模式还需要：

```text
/path/to/MetaVirome_conda_environments/Virome-VirSorter2
/path/to/MetaVirome_db/VirSorter2_db
```

如果用户已经提供配套的 DRAM-v FASTA 与 affi 表，则只调用 `Virome-DRAM-v` 环境。

## 基础用法

```bash
MetaVirome run votus-AMG \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/08_votus_amg \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments \
    -t 20
```

使用已有 VirSorter2 DRAM-v 输入：

```bash
MetaVirome run votus-AMG \
    -i /path/to/vOTUs.fasta \
    --virsorter-dramv-dir /path/to/virsorter/for-dramv \
    -o /path/to/votus_AMG \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

也可以分别提供：

```bash
--dramv-fasta final-viral-combined-for-dramv.fa \
--virsorter-affi viral-affi-contigs-for-dramv.tab
```

这两个参数必须同时使用。

## 参数

### 基础参数

| 参数 | 必须 | 默认值 | 说明 |
|---|---|---|---|
| `--input_votus`, `--input-votus`, `--input`, `-i` | 是 | — | `votus-cluster` 生成的最终 `vOTUs.fasta` |
| `--output_dir`, `--out`, `-o` | 是 | — | 输出目录；主流程使用 `08_votus_amg` |
| `--db_dir`, `--db-dir`, `-d` | 是 | — | `MetaVirome_db` 根目录 |
| `--conda_env_dir`, `--conda-env-dir`, `-c` | 是 | — | Conda 环境根目录 |
| `--threads`, `-t` | 否 | `8` | VirSorter2 和 DRAM-v annotate 线程数 |
| `--dram-config` | 否 | 自动发现 | 显式指定 DRAM `CONFIG` 或 `DRAM_CONFIG.json` |

### 已准备输入

| 参数 | 必须 | 默认值 | 说明 |
|---|---|---|---|
| `--virsorter-dramv-dir` | 否 | 自动重新运行 VirSorter2 | 包含配套 FASTA 和 affi 表的目录 |
| `--dramv-fasta` | 条件必须 | — | 已准备的 `final-viral-combined-for-dramv.fa` |
| `--virsorter-affi` | 条件必须 | — | 已准备的 `viral-affi-contigs-for-dramv.tab` |

### VirSorter2 参数

以下参数仅用于自动运行 VirSorter2 的准备阶段。若已通过 `--virsorter-dramv-dir` 或
`--dramv-fasta`/`--virsorter-affi` 提供配套输入，则不能再显式设置这些准备参数，
因为此时不会运行 VirSorter2；程序会提前报错而不是静默忽略参数。

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--virsorter-min-length` | `1000` | DRAM-v 准备阶段的最短序列长度，最低 1000 bp |
| `--virsorter-min-score` | `0.5` | 最低病毒评分 |
| `--virsorter-include-groups` | 工具默认值 | 逗号分隔的病毒组 |
| `--virsorter-keep-original-seq` / `--virsorter-trim-original-seq` | 保留 | 是否保留完整病毒预测的原始序列 |
| `--virsorter-remove-tmpdir` / `--virsorter-keep-tmpdir` | 删除 | 是否删除 VirSorter2 临时目录 |
| `--virsorter-viral-gene-enrich-off` | 关闭 | 输入已确认为病毒序列时，关闭“病毒基因多于细胞基因”的富集要求，以提高 vOTU 保留率 |

`--virsorter-viral-gene-enrich-off` 适合仅借助 VirSorter2 生成 DRAM-v 配套文件的场景；
默认保持关闭，以延续原流程的筛选行为，用户可按数据来源主动开启。

### DRAM-v annotate 参数

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--dramv-min-contig-size` | `2500` | 进入 DRAM-v 基因预测的最短 contig |
| `--dramv-split-contigs` | 关闭 | 在注释前让 DRAM-v 拆分输入 contig |
| `--dramv-prodigal-mode` | `meta` | `train`、`meta` 或 `single` |
| `--dramv-translation-table` | `11` | Prodigal 翻译表，范围 1–25 |
| `--dramv-bit-score-threshold` | `60` | 正向搜索最低 bit score |
| `--dramv-rbh-bit-score-threshold` | `350` | reciprocal best hit 最低 bit score |
| `--dramv-kofam-use-dbcan2-thresholds` | 关闭 | 对 KOfam 使用 dbCAN2 风格阈值 |
| `--dramv-use-uniref` | 关闭 | 启用 UniRef；显著增加时间和内存需求 |
| `--dramv-low-mem-mode` | 关闭 | 跳过 UniRef，并优先使用 KOfam |
| `--dramv-skip-trnascan` | 关闭 | 跳过 tRNAscan |
| `--dramv-keep-tmp-dir` | 关闭 | 保留 DRAM-v 临时文件 |
| `--dramv-verbose` | 关闭 | 输出更详细的 DRAM-v 日志 |

`--dramv-use-uniref` 和 `--dramv-low-mem-mode` 互斥。

### DRAM-v distill 参数

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--dramv-groupby-column` | `scaffold` | 用作病毒基因组片段单位的注释列 |
| `--dramv-max-auxiliary-score` | `3` | 作为潜在 AMG 保留的最大 auxiliary score |
| `--dramv-remove-transposons` | 关闭 | 排除具有转座子证据的 scaffold 上的基因 |
| `--dramv-remove-fs` | 关闭 | 排除靠近 scaffold 末端的基因 |
| `--dramv-custom-distillate` | 无 | 自定义 distillate 表 |

### 运行控制

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--dry-run` | 关闭 | 只显示执行计划 |
| `--resume` | 关闭 | 输入、参数、数据库和环境一致时安全续跑 |
| `--force` | 关闭 | 删除模块管理的旧结果后重新运行 |

## 输出目录

```text
08_votus_amg/
├── 01_virsorter2_prep_for_dramv/     # 自动准备模式
│   └── pass/for-dramv/
│       ├── final-viral-combined-for-dramv.fa
│       └── viral-affi-contigs-for-dramv.tab
├── 02_dramv_annotate/
│   └── annotations.tsv
├── 03_dramv_distill/
│   ├── amg_summary.tsv
│   ├── vMAG_stats.tsv                 # DRAM-v 版本支持时生成
│   └── product.html                   # DRAM-v 版本支持时生成
├── vOTUs_AMGs.tsv                     # 规范化发布的 AMG 主结果
├── votus_AMG_summary.tsv              # 输入、注释和 AMG 数量统计
├── votus_amg_run.json
└── logs/
    ├── votus_AMG.log
    ├── 01_virsorter2_prep_for_dramv.log
    ├── 02_dramv_annotate.log
    └── 03_dramv_distill.log
```

只有 DRAM-v annotate 结果包含 `auxiliary_score`、distill 成功生成非空
`amg_summary.tsv`，并且所有外部命令返回成功后，运行记录才会标记为 completed。
