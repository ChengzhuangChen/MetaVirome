# votus-anti-defense 子命令

**简体中文** · [繁體中文](README.zh-TW.md)

输出目录：`-o` 默认指定结果根目录，自动添加 `10_votus_anti_defense/`；已指定标准模块目录则直接使用。
已有运行记录的旧目录保留原布局。详见[输出目录与零结果说明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.md)。

`MetaVirome run votus-anti-defense` 使用 AntiDefenseFinder 检测聚类后 vOTU 中已知的
抗防御系统。推荐输入 `MetaVirome run votus-cluster` 生成的 `vOTUs.fasta`。
该模块也已加入 `MetaVirome main-run` 默认流程，固定读取
`02_votus_cluster/vOTUs.fasta` 并输出到 `10_votus_anti_defense/`。

## 运行逻辑

1. 检查输入 FASTA、Conda 环境、模型数据库、软件版本和所需命令行选项。
2. 将每条 vOTU 规范化为唯一临时 ID，同时保存原始 ID、完整 header 和序列长度映射。
3. 以核酸 FASTA 调用 DefenseFinder；Pyrodigal 在软件内部预测蛋白。
4. 使用 `--antidefensefinder-only`，只运行抗防御系统模型。
5. 默认采用 `gembase`，因此不同 vOTU 被视为不同的有序 replicon，系统不会跨 vOTU
   错误拼接。
6. 将系统、系统基因和 HMM 命中坐标映射回原始 vOTU ID，并生成统一汇总表。

## 环境和数据库

```text
/path/to/MetaVirome_conda_environments/Virome-AntiDefenseFinder
/path/to/MetaVirome_db/antidefense-finder_db
```

模型目录必须包含：

```text
antidefense-finder_db/
├── defense-finder-models/
│   ├── definitions/
│   ├── profiles/
│   └── metadata.yml
└── CasFinder/
    ├── definitions/
    ├── profiles/
    └── metadata.yml
```

ADF 模型位于 `defense-finder-models` 内部，无需再下载单独的序列数据库。数据库安装器使用
该环境中的 `defense-finder update --models-dir` 获取官方模型快照。

## 参数

| 参数 | 必需 | 默认值 | 说明 |
|---|---:|---|---|
| `--input_votus`, `--input-votus`, `--input`, `-i` | 是 | — | 聚类后的核酸 `vOTUs.fasta` |
| `--output_dir`, `--out`, `-o` | 是 | — | 输出目录 |
| `--db_dir`, `--db-dir`, `-d` | 是 | — | `MetaVirome_db` 根目录 |
| `--conda_env_dir`, `--conda-env-dir`, `-c` | 是 | — | Conda 环境上级目录 |
| `--threads`, `-t` | 否 | `8` | DefenseFinder workers 数量 |
| `--coverage` | 否 | `0.4` | HMM profile 最低覆盖比例，范围 `(0, 1]` |
| `--db-type` | 否 | `gembase` | `ordered_replicon`、`gembase` 或 `unordered` |
| `--preserve-raw` / `--no-preserve-raw` | 否 | 保留 | 是否保留 MacSyFinder 原始结果 |
| `--skip-model-version-check` / `--check-model-version` | 否 | 跳过 | 是否联网检查模型版本 |
| `--no-cut-ga` | 否 | 关闭 | 关闭模型 GA cutoff；高级选项，可能降低可靠性 |
| `--log-level` | 否 | `INFO` | DefenseFinder 日志级别 |
| `--index-dir` | 否 | 输出目录内 | MacSyFinder index 保存目录 |
| `--dry-run` | 否 | 关闭 | 仅显示执行计划 |
| `--resume` | 否 | 关闭 | 参数和资源指纹一致时安全续跑 |
| `--force` | 否 | 关闭 | 删除本模块管理的结果后重新运行 |
| `--help`, `-h` | 否 | — | 显示英文帮助 |

默认不启用 `--no-cut-ga`，因此保留模型自己的 gathering thresholds。普通分析建议继续使用
默认 `--coverage 0.4 --db-type gembase`。

## 示例

```bash
MetaVirome run votus-anti-defense \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/10_votus_anti_defense \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments \
    -t 20
```

需要提高 profile 覆盖阈值时：

```bash
MetaVirome run votus-anti-defense \
    -i /path/to/vOTUs.fasta \
    -o /path/to/votus_anti_defense \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments \
    --coverage 0.6 \
    --log-level DEBUG
```

## 输出

```text
OUTPUT_DIR/
├── 00_preflight/
│   └── runtime.json
├── 00_input/
│   ├── vOTUs.fasta
│   └── vOTU_id_map.tsv
├── 01_antidefensefinder/
│   ├── vOTUs.prt
│   ├── vOTUs_defense_finder_systems.tsv
│   ├── vOTUs_defense_finder_genes.tsv
│   └── vOTUs_defense_finder_hmmer.tsv
├── 02_summary/
│   ├── protein_to_vOTU.tsv
│   ├── antidefense_systems.with_vOTU.tsv
│   ├── antidefense_genes.with_vOTU.tsv
│   ├── antidefense_hmmer.with_vOTU.tsv
│   ├── vOTU_antidefense_summary.tsv
│   ├── antidefense_type_summary.tsv
│   └── run_summary.tsv
├── logs/
└── votus_anti_defense_run.json
```

`vOTU_antidefense_summary.tsv` 每条输入 vOTU 保留一行。`status` 包括：

- `system_detected`：检测到完整抗防御系统。
- `hmm_hits_only`：存在 HMM 命中，但未满足完整系统规则。
- `no_hit`：预测到蛋白，但没有抗防御命中。
- `no_predicted_proteins`：没有预测到蛋白。

HMM-only 命中与完整系统分开保存，避免把单个 profile 命中直接解释为完整抗防御系统。

## 续跑与日志

重复使用非空输出目录时必须明确选择 `--resume` 或 `--force`。`--resume` 会比较输入、参数、
Conda 环境和模型数据库指纹，并只跳过输出指纹完整的步骤。所有流程日志、外部程序输出和失败
诊断均为英文，便于在 Linux 集群上定位问题。
