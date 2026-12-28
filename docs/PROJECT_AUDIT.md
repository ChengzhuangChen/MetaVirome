# 项目逻辑、参数与部署核查

首次核查日期：2026-10-19；最近复核日期：2026-10-20。核查对象为当前源码、命令行、环境定义、数据库安装器及教程。
这是框架级代码核查与离线回归验证，不代表已经完成 Linux 全新部署或真实样本分析。
安装步骤仍统一见[完整安装说明](INSTALL.md)，此处不重复建立另一套安装教程。

## 主流程实际依赖

`main-run` 输入已组装 contigs 和双端 reads，默认不执行 `qc_assembly`。

```text
Assembled contigs
  -> shared length filtering and virus identification
  -> initial CheckV and evidence/region curation
  -> reads mapped to curated viral contigs
  -> vRhyme binning and viral genome catalog
  -> MMseqs2 clustering and final CheckV
  -> final vOTUs.fasta
  -> taxonomy -> lifestyle -> vOTU mapping -> MetaPop
  -> DRAM-v -> host prediction -> anti-defense prediction
```

主流程按上述顺序串行运行。分类、生活方式、最终 mapping、多样性、AMG、宿主及抗防御
均以最终 vOTU 为基础。分箱默认使用去冗余前的 curated contigs 及其专用 BAM；这些 BAM
不能替代最终 vOTU mapping 的 BAM。`02_votus_cluster/` 分别在分箱前执行 curate、分箱后
执行 cluster，因此输出目录编号不是时间顺序。

## 各子命令参数与资源约定

完整英文选项、范围和说明以 `MetaVirome run <子命令> --help` 为准；下面核对关键默认值，
不是全部参数清单。主流程的固定 profile 不会自动继承用户在独立子命令中修改的参数。

| 子命令 | 核心默认逻辑或参数 | 环境与数据库 |
|---|---|---|
| `qc_assembly` | fastp 质控，默认 MEGAHIT，可选 metaSPAdes；独立执行 | `Virome-qc_assembly`；无数据库 |
| `virus-identification` | `-m all` 表示至少 2/3 支持；`int` 为 3/3、`un` 为 1/3；统一 `-l 5000`，最低 1000 | `Virome-VIBRANT`、`Virome-VirSorter2`、`Virome-geNomad` 按方法选择；对应 `VIBRANT_db`、`VirSorter2_db`、`geNomad_db` |
| `votus-cluster` | CheckV 过滤后 MMseqs2；默认 identity 0.95、coverage 0.85；代表序列再次 CheckV | `Virome-CheckV`、`Virome-mmseq2`；`checkv_db` |
| `tax-classification` | 默认 integrated，可选 genomad；vContact2 关系方法为 Diamond 或 BLASTP | integrated 使用 `Virome-Tax`、`Virome-vContact2`、`Virome-geNomad`；`Tax_db`、`geNomad_db` |
| `lifestyle-prediction` | 默认 DeePhage，可选 PhaTYP；四个 DeePhage 模型随源码提供 | `Virome-DeePhage` 或 `Virome-phabox2`；后者使用 `phabox2_db` |
| `votus-mapping` | Bowtie2、samtools、CoverM；丰度指标默认 `rpkm,tpm` | `Virome-mapping`；无数据库 |
| `virus-binning` | 默认 contigs 模式；最短 scaffold 默认且最低 2000；未提供 BAM/coverage 时可由 reads 建 BAM | `Virome-vRhyme`；自动 mapping 另需 `Virome-mapping` |
| `votus-diversity` | MetaPop；复用与输入 FASTA 一致的 BAM；full/macro 需要归一化来源；`-r` 不负责生成 BAM | `Virome-metapop`；无数据库 |
| `votus-AMG` | 针对最终 vOTU 准备 VirSorter2 DRAM-v 配套输入，再 annotate/distill；可提供已准备输入对 | `Virome-dramv`、`dram_db`；自动准备另需 `Virome-VirSorter2`、`VirSorter2_db` |
| `votus-host-prediction` | 默认 iPHoP，可选 phabox2；提供 MAG 时自动进入增强模式 | iPHoP：`Virome-host_prediction`、`iPHoP_db`；PhaBOX：`Virome-cherry`、`cherry_db`；自动 MAG 处理另需 `Virome-gtdb-tk`、`GTDB_R232_db` |
| `votus-anti-defense` | DefenseFinder 的 AntiDefenseFinder 模型；保留独立 vOTU replicon | `Virome-antidefense`、`antidefense-finder_db` |

所有独立子命令的 `-o` 默认指定结果根目录，自动添加编号模块目录；已经指定标准模块目录
则不重复嵌套。旧版带运行记录的自定义模块目录仍按原布局读取，详见[输出与恢复规则](OUTPUTS_AND_EMPTY_RESULTS.md)。
`-d/-c` 指定数据库根目录和所有环境的上级目录，不是某一个工具的子目录。

## 首轮修正

1. 统一各模块 `--force` 的清理前保护：先检查全部目标，再允许删除，覆盖原始输入、
   可选输入、reads/BAM、MAG、数据库和环境。补齐 AMG 与 iPHoP 的缺失保护，并在
   PhaBOX 自动 GTDB 清理之前保护原始 MAG。遇到符号链接清理目标拒绝继续。
2. 主流程重复运行先检查旧记录；拒绝运行、配置不一致的 `--resume` 或同目录预览时，
   不再先覆盖旧计划和执行记录。独立 QC 结果仍可与主流程共用结果根目录。
3. 数据库 `--check-only` 与安装后的最终验证会检查已有安装状态；failed/running/损坏
   的记录不会仅因关键文件存在而通过。无状态的外部导入库仍只能获得结构级验证。
4. 环境安装器补充根目录检查、核心环境与其专用命令入口检查，以及复用环境的 YAML
   基线校验记录。环境版本/build 约束保持不变，GTDB-Tk 仍使用用户指定的 2.7.2。
5. 移除 vContact2 未实现的 MMSeqs2 关系分支；保留默认 Diamond 与可选 BLASTP，
   环境检查补充 BLAST 与 MCL 的相关入口。依据[上游执行实现](https://github.com/MAVERIC-Labs/vcontact2/blob/master/bin/vcontact2)，
   不能仅凭工具 argparse 列出了选项，就认为运行分支可用。
6. 修正聚类、分类和生活方式教程的旧 `-o` 说明，清除已接入模块仍“待实现”的描述；
   常用教程及 CLI 示例统一采用 `/path/to/`。代码注释、帮助与日志保持英文，教程保持中文。
7. 修正过时的测试：reads 已支持 `.fq`、帮助自动换行、复用测试目录的 fixture。
   新增清理保护、旧记录保护、主流程续跑、安装状态与所有公开帮助的回归用例。

## 2026-10-20 复核与新增修正

- PhaBOX2 宿主预测补齐数据库/环境来源指纹、MAG 内容指纹和结果 TSV/JSON 指纹。
  连续续跑不再重建并丢失原完成记录；无旧指纹或结果变化时明确拒绝复用。
- 主流程在第一步前复用安装器的数据库结构和状态检查，选取整个默认流程需要的资源；
  空目录、缺失索引、无效 DRAM 配置及 failed/running 安装状态不会当作已就绪。
- 核查 CRISPR 数据库索引是否齐全且非空，不再以单个 `.n*` 文件推断完整 BLAST 数据库。
- 工具环境启动检查从部分环境扩展到全部 18 个工具环境，共 27 个不同封装脚本。
  推荐 `set_up_env` 入口也会校验核心包内四个 DeePhage 模型，而非只在一体化安装入口校验。
- AMG 接受现成 DRAM-v 输入时拒绝同时显式设置不再生效的 VirSorter2 准备参数。
- 重复 reads 文件会报错，避免同一数据自动改名后重复计数；API 样本 ID 也统一检查大小写唯一性。
- 通用步骤续跑拒绝非对象或缺少实际产物的完成记录；执行后无法读取或计算指纹的输出记为失败。
- 默认分析方法、科学阈值、19 个环境的版本约束及数据库来源未变；未重新加入冻结数据库导入教程。

## 安装核对结论与发布边界

- 全功能范围为 19 个环境（核心 1 个、工具 18 个）；默认 main-run 范围为 15 个，
  加 MAG 为 16 个。环境和数据库根目录可独立自定义；具体命令及容量预算见安装说明。
- GTDB-Tk 2.7.2 与 R232 的版本范围符合[GTDB-Tk 官方兼容表](https://ecogenomics.github.io/GTDBTk/installing/index.html)。
  iPHoP 固定 June 2025 数据源及校验值未变，不静默切换为 latest。
- iPHoP June 2025 自身参考基于 R226；自定义 MAG 当前使用用户指定的 R232 建树。
  这不是同一参考版本，MAG 增强分支仍需在 Linux 上验证参考叶节点、分类名称和 add_to_db
  的实际兼容情况。不能仅由两种数据库分别通过文件检查推断端到端兼容。
  参考[iPHoP 数据版本与 MAG 增强说明](https://github.com/simroux/iphop)。
- 当前 vOTU 是 MMseqs2 核苷酸相似聚类的代表序列；对拼接 vMAG 应保留其 scaffold 成员表，
  不把本流程的序列 identity/coverage 阈值自动表述为经过全基因组 ANI 验证的物种界限。
- 结构检查不是数据库全内容校验，也不是外部工具功能测试。保留环境导出、来源记录和日志；
  不应宣称“所有工具最新版已兼容”或“新服务器保证一次安装成功”。

最近一次完整离线回归：383 项通过，2 项 Linux 专用集成测试跳过；27 个封装脚本的
`--help` 启动检查通过；105 个 Python 文件和 4 个 Shell 脚本通过语法检查，21 份文档的本地
链接检查通过。公开命令的 `-h/--help` 英文检查包含在测试中。未创建真实 Conda 生信环境、
未下载大型数据库、未运行真实生信分析。正式发布前仍需在干净 Linux 目录完成安装、
小型数据主流程、全部可选方法、零命中及断点恢复的实测。
