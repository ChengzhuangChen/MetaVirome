# 输出目录、零结果与旧结果恢复

**简体中文** · [繁體中文](OUTPUTS_AND_EMPTY_RESULTS.zh-TW.md)

## 主命令与独立子命令统一的目录规则

`MetaVirome main-run -o /path/to/results` 在结果根目录下创建各编号模块目录。
独立子命令现在也遵循同一规则：`-o` 默认指定结果根目录，由程序添加模块目录名。

| 子命令 | 自动添加的模块目录 |
|---|---|
| `qc-assembly` | `00_qc_assembly` |
| `virus-identification` | `01_virus_identification` |
| `votus-cluster` | `02_votus_cluster` |
| `votus-tax-classification` | `03_taxonomy_classification` |
| `votus-lifestyle-prediction` | `04_lifestyle_prediction` |
| `votus-mapping` | `05_votu_mapping` |
| `virus-binning` | `06_virus_binning` |
| `votus-diversity` | `07_votu_diversity` |
| `votus-AMG` | `08_votus_amg` |
| `votus-host-prediction` | `09_votus_host_prediction` |
| `votus-anti-defense` | `10_votus_anti_defense` |

例如：

```bash
MetaVirome run virus-identification \
  -i /path/to/contigs.fasta \
  -o /path/to/results \
  -d /path/to/MetaVirome_db \
  -c /path/to/MetaVirome_conda_environments
```

结果写入 `/path/to/results/01_virus_identification/`。
如果 `-o` 已经写成 `/path/to/results/01_virus_identification`，程序直接使用该目录，
不会再添加一层同名目录。帮助中的 `OUTPUT_DIR` 指解析后的模块结果目录。

已经存在对应模块运行记录的旧版自定义目录保留原布局，并显示英文提示；原有的
`--resume` / `--force` 校验继续生效。若同时发现旧版记录和同名编号子目录，会拒绝
自动猜测，要求显式指定编号模块目录。自动添加的模块目录若是符号链接，也会拒绝猜测目标。

`qc-assembly` 独立于 `main-run`。启用 MetaQUAST 后，`00_qc_assembly/metaquast/` 下的 `report.tsv` 和 `report.html` 应覆盖所有输入文件。缺失报告或遗漏样本时，评估失败。
Python 配置对象及内部流程调用仍使用明确的模块路径，不会自动重复添加编号。

## 什么情况下会正常结束为“零病毒结果”

以下情况属于有效的无结果，而不是软件执行失败：

- 鉴定软件正常结束，但没有序列满足选定的共识、交集或并集规则。
- CheckV 正常结束且输入 ID 一致，但所有序列被当前过滤条件排除。
- 前噬菌体排除或区域长度筛选后没有剩余序列。

主流程将 `MetaVirome_execution.json` 的状态写为 `completed-no-viruses`，
记录停止阶段、原因、已完成模块、跳过模块和旧结果归档位置，然后正常退出。
不会继续运行分箱、MMseqs2、丰度及其他注释。

独立 `votus-cluster` 在完整模式下保留空的 `vOTUs.fasta`、表头形式的结果表、
`no_viruses.json` 以及已有过滤报告和英文日志。空质量表不表示真正执行过最终 CheckV；
运行记录会明确列出未运行步骤。主流程中的 CheckV 过滤阶段不会伪造已完成的最终 vOTUs。
独立鉴定也会在自己的运行记录中明确标记 `completed-no-viruses`。

以下情况仍然报错，不会被包装成零病毒结果：工具非零退出、预期文件缺失、输入文件损坏、
CheckV 与 FASTA ID 不匹配、坐标非法、数据库或环境缺失。
原始输入为空或没有任何序列达到鉴定长度门槛，仍属于需要用户检查的输入问题。

## 如何避免旧结果混入空结果运行

若当前流程正常结束为零病毒结果，但结果目录中还有先前的下游产物，程序只移动明确列入
模块管理范围的过期产物，保存在结果根目录的 `previous_results/no-viruses-*/` 中。
独立聚类或 CheckV 阶段也可能在自己的模块目录下创建同名归档目录。
每份归档带有 `archive_manifest.json`，记录原路径、新路径及移动状态，便于追溯恢复。

归档不是删除；未纳入程序管理范围的笔记等文件会留在原处。原始 contigs、reads、MAG、
数据库和环境不能被归档。已明确关闭的宿主模块不会因空结果而被移动。
有效的当前鉴定与过滤诊断仍然保留。归档不会被当作当前结果自动读取，也不会由常规
`--force` 自动清除。

需要恢复时，先查看归档清单并确认原路径没有本次新文件，再将所需文件复制到独立的恢复目录；
不要直接覆盖正在使用的结果。若归档移动失败，执行记录会标记失败，不会宣称空结果处理已完成。

## 重复运行与输入保护

主流程已有分析记录时，不带 `--resume`/`--force` 的重复运行会在修改旧计划和执行记录前拒绝。
`--plan-only` 请写到另一个目录，避免预览覆盖真实运行的计划。`--resume` 还会在写入前核对
原主流程计划中的配置；修改输入路径、方法、阈值或启用模块时请使用新目录或明确 `--force`。
单独的 `00_qc_assembly/` 结果不会阻止在同一结果根目录启动主流程。

所有模块的 `--force` 会先检查全部待清理目标，拒绝与原始输入、可选输入、数据库或环境
重叠的路径及符号链接目标，再执行清理。AMG 的预处理 FASTA/affi 表、配置、自定义注释表，
宿主预测的 MAG 与已有 GTDB 输出等也受保护。拒绝后不会先删除一部分旧结果。

`--force` 会删除模块拥有的旧结果，不是自动备份命令；保留旧分析时优先使用新的结果根目录。

## 分析阈值保持独立

降低鉴定 `-l` 不会自动改变下游科学阈值。例如，默认 DRAM-v 最短序列仍为 `2500 bp`，
PhaTYP 可选分支最短序列仍为 `5000 bp`，MetaPop 默认覆盖碱基检出阈值仍为 `5000`。
主流程在 `-l < 5000` 时会显示相关英文提醒；短序列不一定在所有下游模块都有有效结果。

独立 vRhyme 的最大冗余蛋白数默认 `50`，主流程仍采用更保守的 `5`。
这些明确的默认设置没有因本次目录与边界修复而改变。
