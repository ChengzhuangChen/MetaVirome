# 项目流程图与图标

**简体中文** · [繁體中文](VISUALS.zh-TW.md)

## MetaVirome 主流程

![MetaVirome workflow](assets/metavirome-workflow.svg)

[可编辑 SVG](assets/metavirome-workflow.svg) · [高清 PNG](assets/metavirome-workflow.png)

主图展示默认流程。中央展示病毒识别、CheckV 过滤、分箱、聚类和 vOTU 目录。右侧展示可选组装、MetaQUAST 评估和双端 reads 的用途。首次 CheckV 过滤排除 `Not-determined`，聚类后的 CheckV 评估代表序列质量。

底部按分析主题归类。分箱前的 contig 比对和最终 vOTU 比对分别生成 BAM 文件。箭头表示数据依赖，`main-run` 按顺序执行。图中的 AMG 和宿主关联均为计算预测。

## 图标与文字标识

![MetaVirome wordmark](assets/metavirome-wordmark.svg)

图标采用噬菌体与双链序列的组合，配色以青绿、蓝色和少量紫色为主。
背景透明，SVG 可无损缩放。

- [独立图标 SVG](assets/metavirome-icon.svg) / [PNG](assets/metavirome-icon.png)
- [横向标识 SVG](assets/metavirome-wordmark.svg) / [PNG](assets/metavirome-wordmark.png)

## 代码依据与核对范围

MetaVirome v0.1.2 的分类节点展示 vConTACT3 和 RefSeq v230。SVG 为可编辑源图，PNG 按两倍分辨率导出。

| 图中内容 | 本地源码 |
|---|---|
| 主流程顺序、过滤/分箱/最终聚类衔接、两次 mapping 输入 | [mainrun.py](../MetaVirome/commands/mainrun.py) |
| 输出目录编号和主流程计划 | [main_run.py](../MetaVirome/workflows/main_run.py) |
| 独立环境、数据库目录约定 | [config.py](../MetaVirome/config.py) |
| 鉴定方法、共识/交集/并集规则 | [virus_identification/workflow.py](../MetaVirome/virus_identification/workflow.py) |
| CheckV 策略及 MMseqs2 默认阈值 | [votus_cluster/workflow.py](../MetaVirome/votus_cluster/workflow.py) |
| 宿主默认后端与 MAG 增强分支 | [host_branch.py](../MetaVirome/workflows/host_branch.py) |

抗防御环境统一为 `Virome-AntiDefenseFinder`，数据库仍是 `antidefense-finder_db`。
此图不表示数据库已下载、软件已部署，或真实生物学数据已经完成运行。
