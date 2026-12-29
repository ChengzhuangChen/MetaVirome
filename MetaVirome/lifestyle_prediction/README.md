# votus-lifestyle-prediction 子命令

**简体中文** · [繁體中文](README.zh-TW.md)

输出目录：`-o` 默认指定结果根目录，自动添加 `04_lifestyle_prediction/`；已指定标准模块目录则直接使用。
已有运行记录的旧目录保留原布局。详见[输出目录与零结果说明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.md)。

`MetaVirome run votus-lifestyle-prediction` 对 `votus-cluster` 产生的
`vOTUs.fasta` 进行病毒生活方式预测。独立运行时，`-o` 默认是结果根目录，自动追加 `04_lifestyle_prediction/`；
主流程使用：

```text
/用户自定义输出根目录/
├── 02_votus_cluster/vOTUs.fasta
└── 04_lifestyle_prediction/
```

## 两种方法

### DeePhage

`-m deephage`（别名 `-m dp`）是默认方法，也是 `MetaVirome main-run` 的固定
默认方法。运行环境为：

```text
MetaVirome_conda_environments/Virome-DeePhage
```

MetaVirome 已集成纯 Python DeePhage 推理逻辑，直接调用四个原始 Keras 模型，
不依赖 MATLAB 或 MATLAB Runtime。默认参数来自参考脚本：

- cutoff：`0.4`
- batch size：`128`
- 每处理 `1000` 条序列报告一次进度
- 数学库线程数使用 `--threads`

`cutoff=0.4` 对应：

| DeePhage score | 输出类别 |
|---|---|
| `score <= 0.3` | `temperate` |
| `0.3 < score < 0.5` | `uncertain_temperate` |
| `0.5 <= score < 0.7` | `uncertain_virulent` |
| `score >= 0.7` | `virulent` |

四个模型文件已经随 MetaVirome 源码内置在：

```text
MetaVirome/lifestyle_prediction/deephage_models/
```

目录中包含：

```text
100_400_all_train_model.h5
400_800_all_train_model.h5
800_1200_all_train_model.h5
1200_1800_all_train_model.h5
```

用户无需另外下载、安装、复制模型或指定模型目录。MetaVirome 会自动解析上述
源码内目录，并默认依据同目录的 `SHA256SUMS` 校验四个模型的 SHA-256。

### PhaTYP

`-m phatyp`（别名 `-m pt`）通过最新版 PhaBOX2 调用 PhaTYP：

```bash
phabox2 \
    --task phatyp \
    --contigs vOTUs.fasta \
    --outpth 01_phatyp/phabox2_output \
    --dbdir MetaVirome_db/phabox2_db \
    --threads 8 \
    --len 5000
```

对应资源：

```text
MetaVirome_conda_environments/Virome-PhaBOX2/
MetaVirome_db/phabox2_db/
```

PhaTYP 主要用于原核病毒。默认 `--phatyp-min-length 5000`。低于该阈值的输入
vOTU 即使未由 PhaTYP 输出，也会保留在 MetaVirome 规范结果中，并标记为
`below_minimum_length`；达到阈值却缺少结果时，流程会失败，防止静默丢失序列。

PhaBOX2 官方说明 PhaTYP 没有额外的任务专用参数，只使用通用参数。MetaVirome
因此只开放确实会作用于 PhaTYP 的通用设置：

- `--phatyp-proteins`：传入已经预测好的蛋白 FASTA，对应 PhaBOX2 `--proteins`；
- `--phatyp-midfolder`：指定 PhaBOX2 intermediate 子目录，对应 `--midfolder`；
- `--phatyp-protein-coverage`：设置 PhaTYP DIAMOND query/subject coverage，
  对应源码实际使用的 `--cov`；
- `--phatyp-min-length` 和 `--threads`：分别对应 `--len` 和 `--threads`。

官方 PhaBOX2 v2.2 的 `--len` 默认值是 `3000`，但 MetaVirome 按本项目参考脚本
继续使用 `5000`，从而保持独立子命令和未来主流程行为一致。未设置
`--phatyp-protein-coverage` 时不显式传递 `--cov`，由 PhaBOX2 使用其默认值 `50`。
预计算蛋白 ID 应遵循 PhaBOX2 使用的 `<contig_id>_<orf_id>` 形式，程序通过最后
一个下划线把蛋白映射回 contig。蛋白 FASTA 可以包含来自其他 contig 的额外记录，
但至少必须有一条蛋白能够映射到本次输入的 vOTU；否则 MetaVirome 会在启动
PhaBOX2 前报错。`--phatyp-midfolder` 不能使用 `final_prediction`、
`filtered_contigs.fa` 或它们的子路径，避免中间文件覆盖 PhaBOX2 的正式结果。

MetaVirome 会自动寻找包含序列 ID 和 lifestyle 列的 PhaTYP 结果表。如果某个
PhaBOX2 版本生成多份候选表，可通过 `--phatyp-result-file` 明确指定。

## 参数

| 参数 | 必须 | 默认值 | 说明 |
|---|---:|---:|---|
| `--input_votus`, `--input-votus`, `--input`, `-i` | 是 | — | `votus-cluster` 生成的 `vOTUs.fasta`。 |
| `--output_dir`, `--out`, `-o` | 是 | — | 结果根目录；自动追加 `04_lifestyle_prediction/`，已指定标准模块目录则直接使用。 |
| `--method`, `--methods`, `-m` | 否 | `deephage` | `deephage/dp` 或 `phatyp/pt`。 |
| `--threads`, `-t` | 否 | `8` | DeePhage 数学库线程或 PhaTYP 线程。 |
| `--db_dir`, `--db`, `-d` | 仅 PhaTYP | — | MetaVirome 数据库根目录；PhaTYP 自动使用 `phabox2_db`，DeePhage 不需要该参数。 |
| `--conda_env_dir`, `-c` | 是 | — | MetaVirome Conda 环境根目录。 |
| `--deephage-cutoff` | 否 | `0.4` | 以 0.5 为中心的不确定区间宽度，范围 `[0,1)`。 |
| `--deephage-batch-size` | 否 | `128` | Keras 推理 batch size。 |
| `--deephage-strict-bases` | 否 | 关闭 | 遇到未识别碱基时失败；默认按原逻辑编码为全零行。 |
| `--deephage-progress-every` | 否 | `1000` | 每 N 条序列记录进度；`0` 关闭。 |
| `--deephage-verify-checksums` | 否 | 开启 | 存在 `SHA256SUMS` 时校验模型。 |
| `--deephage-skip-checksums` | 否 | — | 关闭模型校验。 |
| `--phatyp-min-length` | 否 | `5000` | 传给 PhaBOX2 `--len` 的最短长度，最低 `1000`。 |
| `--phatyp-proteins` | 否 | — | 可选的预计算蛋白 FASTA；ID 使用 `<vOTU_ID>_<ORF_ID>`，且至少一条须匹配输入 vOTU。 |
| `--phatyp-midfolder` | 否 | PhaBOX2 默认值 | PhaBOX2 输出目录下的安全相对 intermediate 路径；不能占用正式结果路径。 |
| `--phatyp-protein-coverage` | 否 | PhaBOX2 默认 `50` | PhaTYP DIAMOND query 和 subject coverage 百分比，范围 `0–100`。 |
| `--phatyp-result-file` | 否 | 自动识别 | 指定 PhaTYP 结果表。 |
| `--phatyp-runtime-check` | 否 | 开启 | 运行前检查 torch/transformers 兼容性。 |
| `--phatyp-skip-runtime-check` | 否 | — | 跳过兼容性检查。 |
| `--dry-run` | 否 | 关闭 | 只显示执行计划。 |
| `--resume` | 否 | 关闭 | 对完全相同的配置续跑。 |
| `--force` | 否 | 关闭 | 删除本模块管理的结果并重跑。 |

方法专用参数只能与对应方法一起使用。例如，`-m phatyp` 不能同时提供
`--deephage-cutoff`。

## 使用示例

主流程默认等价的 DeePhage 方法：

```bash
MetaVirome run votus-lifestyle-prediction \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/04_lifestyle_prediction \
    -m deephage \
    -t 8 \
    -c /path/to/MetaVirome_conda_environments
```

PhaTYP 方法：

```bash
MetaVirome run votus-lifestyle-prediction \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/04_lifestyle_prediction \
    -m phatyp \
    -t 20 \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments \
    --phatyp-min-length 5000
```

使用预计算蛋白并调整 PhaTYP 蛋白比对覆盖率：

```bash
MetaVirome run votus-lifestyle-prediction \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/04_lifestyle_prediction \
    -m phatyp \
    -t 20 \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments \
    --phatyp-proteins /path/to/vOTUs_proteins.faa \
    --phatyp-midfolder phatyp_intermediate \
    --phatyp-protein-coverage 65
```

## 输出

```text
04_lifestyle_prediction/
├── lifestyle_prediction_run.json
├── 01_deephage/                       # DeePhage 方法
│   └── deephage_prediction.csv
├── 01_phatyp/                         # PhaTYP 方法
│   ├── phabox2_output/
│   └── phatyp_prediction.raw.tsv
├── vOTU_lifestyle.tsv
├── lifestyle_summary.tsv
└── logs/
    ├── lifestyle_prediction.log
    ├── deephage.log 或 phatyp.log
    ├── deephage.log.json 或 phatyp.log.json
    ├── publish_lifestyle.log
    └── publish_lifestyle.log.json
```

`vOTU_lifestyle.tsv` 包含：`votu_id`、`length`、`lifestyle`、`score`、
`method`、`status` 和 `raw_label`。所有输入 vOTU 都会保留。

## 输出目录复用

- 新任务不添加 `--resume` 或 `--force`；
- 输入、资源指纹和全部参数一致时使用 `--resume`；
- 修改任何配置后使用 `--force` 或新的输出目录；
- 续跑会比较步骤记录、Conda 包记录、PhaBOX2 数据库清单、内置模型 SHA-256
  和输出文件 SHA-256；
- 上游步骤需要重跑时，其全部下游结果会自动重建。

## 项目与许可

- [DeePhage](https://github.com/shufangwu/DeePhage)
- [PhaBOX2](https://github.com/KennthShang/PhaBOX)

DeePhage 衍生代码和模型继续遵循其原始 LGPL-3.0 许可，详情见
`DEEPPHAGE_NOTICE.md`。
