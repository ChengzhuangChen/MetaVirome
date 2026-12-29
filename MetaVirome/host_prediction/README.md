# votus-host-prediction：vOTU 宿主预测

**简体中文** · [繁體中文](README.zh-TW.md)

输出目录：`-o` 默认指定结果根目录，自动添加 `09_votus_host_prediction/`；已指定标准模块目录则直接使用。
已有运行记录的旧目录保留原布局。详见[输出目录与零结果说明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.md)。

`MetaVirome run votus-host-prediction` 用于预测聚类后 vOTU 的细菌或古菌宿主。推荐输入 `MetaVirome run votus-cluster` 生成的 `vOTUs.fasta`，也支持用户自行准备的 `.fa`、`.fna` 或 `.fasta` 文件。

## 软件选择

- `--method iphop`：默认方法，也是 `MetaVirome main-run` 的默认宿主预测流程。
- `--method phabox2`：可选的 PhaBOX2/CHERRY 兼容流程，保留原有的蛋白相似性、AAI、CRISPR、前噬菌体、tRNA 和 k-mer 参数。

MetaVirome 只接收数据库根目录和 Conda 环境根目录，然后自动解析：

```text
<CONDA_ENV_DIR>/Virome-iPHoP    # iPHoP
<DB_DIR>/iPHoP_db                  # iPHoP 数据库

<CONDA_ENV_DIR>/Virome-CHERRY             # PhaBOX2/CHERRY
<DB_DIR>/cherry_db                 # PhaBOX2 数据库

<CONDA_ENV_DIR>/Virome-GTDB-Tk            # 自动 MAG 增强模式
<DB_DIR>/GTDB_R232_db              # GTDB-Tk R232 数据库
```

用户在命令中只需提供 `<DB_DIR>` 和 `<CONDA_ENV_DIR>`，无需直接写子数据库或具体环境路径。

## iPHoP 默认流程

### 基础模式

不提供 `--mag_dir` 时直接运行：

```text
iphop predict → 宿主属级、基因组级和逐工具详细结果
```

### MAG 增强模式

提供 `--mag_dir` 后，MetaVirome 按照 iPHoP 自定义宿主数据库的逻辑执行：

```text
规范化 MAG 文件名并准备 .fasta 目录
  → GTDB-Tk marker identify，判定 MAG 所属域
  → 仅为存在合格 MAG 的域运行 de_novo_wf
  → iphop add_to_db
  → iphop predict
```

如果已经有合格的 GTDB-Tk `de_novo_wf` 输出，可以用 `--iphop-gtdb-dir` 复用。该目录必须包含至少一个 `gtdbtk.*.decorated.tree` 文件。它不是 `classify_wf` 生成的 summary TSV。

自动建树按域隔离输出，真实非零返回码会中止并记录 failed，不会因另一域成功就记为完成。
没有合格 MAG 的域记录为 skipped。`metavirome_gtdbtk_denovo.json` 记录每个 MAG 的纳入、
排除及原因；发布到根目录的树和 `infer/` 中的 taxonomy 文件必须配套。无 MAG 纳入时失败。
本次修正增加了宿主流程版本记录，旧版结果不能直接以 `--resume` 作为新逻辑的已验证结果；
请保留旧结果，并选择新输出目录，或在确认后显式使用 `--force` 重建。

纯数字 MAG 文件名会自动增加 `MAG_` 前缀，其他不安全字符会转换为下划线。原始 MAG 不会被修改。

## 常用参数

| 参数 | 必须 | 默认值 | 说明 |
|---|---:|---:|---|
| `--input_votus`, `-i` | 是 | — | 聚类后的 vOTU FASTA。 |
| `--output_dir`, `-o` | 是 | — | 本模块输出目录。 |
| `--db_dir`, `-d` | 是 | — | `MetaVirome_db` 根目录。 |
| `--conda_env_dir`, `-c` | 是 | — | Conda 环境上级目录。 |
| `--method` | 否 | `iphop` | `iphop` 或 `phabox2`。 |
| `--mode` | 否 | `auto` | 自动根据 `--mag_dir` 选择 `basic` 或 `mag`。 |
| `--threads`, `-t` | 否 | `8` | 线程数。 |
| `--mag_dir` | 否 | — | 自定义 MAG FASTA 目录；提供后进入 MAG 增强模式。 |
| `--dry-run` | 否 | 关闭 | 检查资源并显示计划，不执行外部软件。 |
| `--resume` | 否 | 关闭 | 仅在输入、参数和资源一致时安全续跑。 |
| `--force` | 否 | 关闭 | 只清理本模块管理的结果后重新运行。 |

PhaBOX2 方法的 `--resume` 现在同时核对输入、MAG/GTDB 输入、数据库目录清单、Conda
包记录及结果 TSV/JSON 的内容指纹。已完成结果内容变化或缺少旧输出指纹时会拒绝续跑，
请使用新目录或明确 `--force`；不会把“文件存在”当作结果已验证。重复成功续跑保留原完成记录。
CRISPR 数据库须有非空的 `.nhr/.nin/.nsq` 配套索引，不能只留下一个索引文件。

### iPHoP 参数

| 参数 | 必须 | 默认值 | 说明 |
|---|---:|---:|---|
| `--iphop-min-score` | 否 | `90` | 最终宿主报告最低分数，范围 75–100。 |
| `--iphop-no-qc` / `--iphop-qc` | 否 | `--iphop-no-qc` | 是否跳过 iPHoP 输入 QC；默认沿用原流程的 `--no_qc`。 |
| `--iphop-add-tsv-output` | 否 | 关闭 | 请求 iPHoP 的附加 TSV 输出。 |
| `--iphop-debug` | 否 | 关闭 | 保留额外中间结果用于排错。 |
| `--iphop-max-thread-wish` | 否 | — | 限制并行 WIsH 进程数，需要 iPHoP 1.4.2+；所附 1.4.1 环境不支持，会提前报错。 |
| `--iphop-single-thread-wish` | 否 | 关闭 | 以单进程方式运行 WIsH；不能与上一参数同时使用。 |
| `--iphop-gtdb-dir` | 否 | — | 已有的 GTDB-Tk `de_novo_wf` 输出；仅 MAG 模式。 |
| `--iphop-bacteria-outgroup` | 否 | `p__Patescibacteriota` | 自动细菌 de novo 建树的外群。 |
| `--iphop-archaea-outgroup` | 否 | `p__Altiarchaeota` | 自动古菌 de novo 建树的外群。 |

PhaBOX2 的完整可调参数可通过以下命令查看：

```bash
MetaVirome run votus-host-prediction --help
```

这些参数只可与 `--method phabox2` 一起使用；iPHoP 专用参数也不能与 `--method phabox2` 混用，防止用户误以为参数已经传给另一软件。

## 使用示例

iPHoP 基础模式：

```bash
MetaVirome run votus-host-prediction \
  -i /path/to/02_votus_cluster/vOTUs.fasta \
  -o /path/to/09_votus_host_prediction \
  -d /path/to/MetaVirome_db \
  -c /path/to/MetaVirome_conda_environments \
  -t 20
```

iPHoP MAG 增强模式：

```bash
MetaVirome run votus-host-prediction \
  -i /path/to/02_votus_cluster/vOTUs.fasta \
  -o /path/to/09_votus_host_prediction \
  -d /path/to/MetaVirome_db \
  -c /path/to/MetaVirome_conda_environments \
  --mag_dir /path/to/MAGs \
  -t 20
```

PhaBOX2 可选模式：

```bash
MetaVirome run votus-host-prediction \
  -i /path/to/02_votus_cluster/vOTUs.fasta \
  -o /path/to/09_votus_host_prediction \
  -d /path/to/MetaVirome_db \
  -c /path/to/MetaVirome_conda_environments \
  --method phabox2 \
  -t 20
```

[主流程完整示例](../README.md#main-run-参数)默认启用 iPHoP。选择 PhaBOX2 时需要完整安装范围，并在示例末尾追加 `--host-method phabox2`。

确实需要跳过宿主预测时可显式添加 `--no-host-predictions`。旧写法 `-hp` 和
`--host_predictions` 仍然兼容，但不再是启用默认宿主预测所必需的参数。

## iPHoP 输出

```text
09_votus_host_prediction/
├── 01_custom_iphop_database/       # 仅 MAG 增强模式
│   ├── 00_MAGs_fasta/
│   ├── 01_gtdbtk_denovo/
│   └── 02_iphop_custom_db/
├── 02_iphop_prediction/
│   ├── Host_prediction_to_genus_m90.csv
│   ├── Host_prediction_to_genome_m90.csv
│   └── Detailed_output_by_tool.csv
├── vOTU_host_predictions.tsv       # MetaVirome 统一发布的属级结果
├── votus_host_prediction_summary.tsv
├── votus_host_prediction_run.json
└── logs/
```

所有包装脚本和执行日志使用英文。失败时，主日志、每一步的独立日志和 JSON 运行记录都会保留错误类型、命令和 traceback，便于定位问题。

## 上游文档

- [iPHoP 官方仓库与使用说明](https://github.com/simroux/iphop)
- [GTDB-Tk de_novo_wf](https://ecogenomics.github.io/GTDBTk/commands/de_novo_wf.html)
- [PhaBOX2 官方仓库](https://github.com/KennthShang/PhaBOX)
