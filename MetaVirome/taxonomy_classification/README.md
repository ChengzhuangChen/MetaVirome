# tax-classification 子命令

输出目录：`-o` 默认指定结果根目录，自动添加 `03_taxonomy_classification/`；已指定标准模块目录则直接使用。
已有运行记录的旧目录保留原布局。详见[输出目录与零结果说明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.md)。

`MetaVirome run tax-classification` 对 `votus-cluster` 生成的
`vOTUs.fasta` 进行病毒分类学注释。

推荐输入和输出路径：

```text
/用户自定义输出根目录/
├── 02_votus_cluster/vOTUs.fasta
└── 03_taxonomy_classification/
```

独立运行时，`-o` 默认是结果根目录，自动追加 `03_taxonomy_classification/`；
已经以该标准目录名结尾的路径不会重复嵌套。

## 两种运行模式

### integrated：MetaVirome 多证据模式

这是默认模式，也是 `MetaVirome main-run` 使用的固定模式。处理步骤为：

1. 使用最新版 geNomad `annotate` 对 `vOTUs.fasta` 预测蛋白，同时生成 geNomad
   分类证据；
2. 使用 DIAMOND 将预测蛋白比对到 NCBI RefSeq viral protein 数据库；
3. 使用 HMMER 搜索 marker VOG；
4. 将查询蛋白与 IMG/VR 参考蛋白共同输入 vContact2，构建基因共享网络；
5. 由 MetaVirome 自己的证据引擎统一标准化和选择分类结果。

本页列出的高级参数供独立子命令灵活调整；`main-run` 不会自动采用用户曾在独立
运行中使用的高级设置，而是继续使用固定的默认参数组合。

默认选择规则：

- 优先选择能够注释到更低分类等级的证据；
- 只有最低注释等级相同时，才按
  `refseq,vog,vcontact2,genomad` 的默认顺序决胜；
- 用户可通过 `--evidence-priority` 修改平级证据顺序；
- 所有输入 vOTU 都会出现在最终表中，没有可靠证据的序列明确标记为
  `Unclassified`。

### integrated 默认证据规则

| 证据来源 | 默认生成与筛选规则 | 产生分类证据的条件 |
|---|---|---|
| RefSeq | DIAMOND `E-value≤1e-5`、query coverage≥50%、subject coverage≥50%，每个蛋白只采用最高 bit score 命中。 | 至少 30% 的 vOTU 蛋白具有最佳命中，且出现频率最高的完整谱系占有效命中的比例不低于 50%。最高频谱系并列时不强行分类。 |
| marker VOG | HMMER 报告阈值 `0.01`；只保留 `E-value≤1e-5` 且 full-sequence bit score≥40 的命中；每个蛋白采用 bit score 最高、E-value 更低的 marker。 | 对一个 vOTU 的有效 marker 谱系执行 plurality；最高票并列时不强行分类。VOG 谱系默认最多到 family，genus 和 species 填写为 `NA`。 |
| vContact2 | 默认使用 `Diamond` 生成蛋白关系、`MCL` 生成 protein clusters、`ClusterONE` 生成 viral clusters。 | 仅使用 genus confidence≥0.90 的 cluster；cluster 内至少存在一个 IMG/VR 参考序列，且所有有效参考序列的完整谱系唯一一致，才向同 cluster 的输入 vOTU 传播。 |
| geNomad | 运行当前 `genomad annotate`，默认 sensitivity 4.2、E-value `1e-3`。 | geNomad 给出非空分类谱系。默认限制到 family；启用 lenient taxonomy 后可提供更低等级。 |

最终整合不进行跨方法投票。每个 vOTU 先比较四类证据的最低非 `NA` 等级，选择
能够到达最深分类等级的证据；只有深度完全相同才使用 `--evidence-priority`。
默认平级顺序为 `refseq,vog,vcontact2,genomad`。这种处理避免较浅的高优先级证据
覆盖更具体的分类结果。

为了保证结果可重复，RefSeq/VOG 最高频谱系并列或同一 cluster 的参考谱系不一致
时不发布该来源的证据；如果同一个输入 vOTU 被多个 cluster 传播出互相冲突的谱系，
工作流会明确报错而不是静默选择。原始证据仍保存在步骤输出和日志中。

### genomad：geNomad 单方法模式

该模式只执行官方 `genomad annotate`：

```bash
genomad annotate INPUT OUTPUT MetaVirome_db/geNomad_db \
    --threads THREADS \
    --splits 0 \
    --sensitivity 4.2 \
    --evalue 1e-3
```

随后由 MetaVirome 将 geNomad 的 `*_taxonomy.tsv` 转换为相同的标准结果表。
该模式不会运行 DIAMOND、HMMER 或 vContact2，因此只要求
`Virome-geNomad` 环境和 `geNomad_db`。
在 `-m genomad` 下显式提供 RefSeq、marker VOG、vContact2 或
`--evidence-priority` 参数会立即报错，避免参数被静默忽略。

## 基本参数

| 参数 | 必须 | 默认值 | 说明 |
|---|---:|---|---|
| `--input_votus`, `--input-votus`, `--input`, `-i` | 是 | — | 输入 `vOTUs.fasta`。 |
| `--output_dir`, `--out`, `-o` | 是 | — | 结果根目录；自动追加 `03_taxonomy_classification/`，已指定标准模块目录则直接使用。 |
| `--method`, `--methods`, `-m` | 否 | `integrated` | `integrated` 或 `genomad`。 |
| `--threads`, `-t` | 否 | `8` | 并行线程数。 |
| `--db_dir`, `--db`, `-d` | 是 | — | `MetaVirome_db` 根目录。 |
| `--conda_env_dir`, `-c` | 是 | — | MetaVirome Conda 环境根目录。 |
| `--dry-run` | 否 | 关闭 | 显示完整命令计划，不运行外部软件。 |
| `--resume` | 否 | 关闭 | 输入和全部参数一致时续跑。 |
| `--force` | 否 | 关闭 | 清理本模块管理的旧结果并重新运行。 |
| `--help`, `-h` | 否 | — | 显示英文详细帮助。 |

## geNomad 参数

以下参数同时服务于两种模式，因为 integrated 模式也使用 geNomad 生成统一蛋白
输入和一类分类证据。

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--genomad-splits` | `0` | marker 数据库分块数；增大可降低内存占用，但运行更慢。 |
| `--genomad-sensitivity` | `4.2` | geNomad 内部 MMseqs2 marker 搜索灵敏度。 |
| `--genomad-evalue` | `1e-3` | geNomad marker 搜索最大 E-value。 |
| `--genomad-lenient-taxonomy` | 关闭 | 允许 geNomad 注释到 family 以下等级。 |
| `--genomad-full-ictv-lineage` | 关闭 | 请求包含 subrealm、subfamily 等隐藏等级的完整 ICTV 谱系。MetaVirome 会提取八个主等级写入标准表。 |
| `--genomad-use-minimal-db` | 关闭 | 使用更小的 marker 数据库；速度更快但灵敏度降低。 |
| `--genomad-cleanup` | 关闭 | 完成后删除 geNomad 中间文件。 |
| `--genomad-verbose`, `--genomad-quiet` | `verbose` | 开启或关闭 geNomad 自身的运行信息；MetaVirome 步骤日志始终保留。 |

这些参数对应最新版 geNomad `annotate` 的当前官方参数。启用完整 ICTV 谱系时，
原始 geNomad 表仍会完整保留；MetaVirome 根据 geNomad 官方等级顺序提取 realm、
kingdom、phylum、class、order、family、genus 和 species，避免 subrank 发生列错位。

## integrated 模式参数

下表参数仅在 `-m integrated` 时影响 RefSeq、VOG、vContact2 或证据整合。
`-m genomad` 不会启动这些工具。

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--refseq-evalue` | `1e-5` | DIAMOND 最大 E-value。 |
| `--refseq-query-cover` | `50` | DIAMOND 最低 query 覆盖百分比。 |
| `--refseq-subject-cover` | `50` | DIAMOND 最低 subject 覆盖百分比。 |
| `--refseq-max-targets` | `10000` | 每条蛋白最多报告的目标数。 |
| `--refseq-sensitivity` | `default` | DIAMOND 灵敏度预设：`default`、`faster`、`fast`、`mid-sensitive`、`sensitive`、`more-sensitive`、`very-sensitive` 或 `ultra-sensitive`。 |
| `--refseq-min-identity` | 未设置 | DIAMOND 最低氨基酸一致性百分比。 |
| `--refseq-top` | 未设置 | 保留与最佳 bit score 相差指定百分比以内的命中；设置后替代 `--refseq-max-targets`。 |
| `--refseq-block-size` | DIAMOND 默认 | DIAMOND block size；减小通常可降低内存需求。 |
| `--refseq-index-chunks` | DIAMOND 默认 | DIAMOND seed index 分块数；较少分块通常更快但更耗内存。 |
| `--refseq-matrix` | `BLOSUM62` | DIAMOND 氨基酸评分矩阵。 |
| `--refseq-min-protein-fraction` | `0.30` | 一个 vOTU 中至少有多少比例的蛋白具有 RefSeq 最佳命中。 |
| `--refseq-min-consensus` | `0.50` | RefSeq 命中中主导谱系的最低支持比例。 |
| `--vog-report-evalue` | `0.01` | HMMER 报告阈值。 |
| `--vog-hit-evalue` | `1e-5` | MetaVirome 保留 marker VOG 命中的最大 E-value。 |
| `--vog-min-bitscore` | `40` | marker VOG 命中的最低 full-sequence bit score。 |
| `--vog-max-sensitivity` | 关闭 | 使用 HMMER `--max`，提高灵敏度但会显著降低速度。 |
| `--vog-disable-bias-filter` | 关闭 | 使用 HMMER `--nobias` 关闭 composition-bias filter。 |
| `--vcontact-min-confidence` | `0.90` | 使用 vContact2 cluster 证据的最低 genus confidence。 |
| `--vcontact-rel-mode` | `Diamond` | vContact2 蛋白关系计算方法：`Diamond` 或 `BLASTP`。当前配套 vContact2 0.11.3 没有实现其帮助中列出的 MMSeqs2 分支，因此不开放该选项。 |
| `--vcontact-pcs-mode` | `MCL` | protein cluster 方法：`MCL` 或 `ClusterONE`。 |
| `--vcontact-vcs-mode` | `ClusterONE` | viral cluster 方法：`ClusterONE` 或 `MCL`。 |
| `--vcontact-cluster-one-jar` | 环境内默认路径 | ClusterONE JAR 的可选覆盖路径。 |
| `--evidence-priority` | `refseq,vog,vcontact2,genomad` | 最低注释等级相同时的证据优先顺序。 |

RefSeq 证据要求“蛋白命中比例”和“主导谱系比例”同时达到阈值。发生主导谱系
并列时不强行分类。marker VOG 同票并列时同样不产生该类证据。vContact2 只在同一
cluster 中的 IMG/VR 参考序列具有唯一一致谱系时才向查询 vOTU 传播分类。

## 环境和数据库

```text
MetaVirome_conda_environments/
├── Virome-Tax/
├── Virome-vContact2/
└── Virome-geNomad/

MetaVirome_db/
├── Tax_db/
│   ├── NCBI_RefSeq_viral.dmnd
│   ├── pro2ictv_8_rank_tax.txt
│   ├── marker_VOG.hmm
│   ├── VOG_marker_table.txt
│   ├── IMGVR_high-quality_phage_vOTU_representatives.faa
│   └── IMGVR_high-quality_phage_vOTU_representatives_pro2viral_gn_map.csv
└── geNomad_db/
```

默认 ClusterONE 文件位置为：

```text
MetaVirome_conda_environments/Virome-vContact2/bin/cluster_one-1.0.jar
```

如安装位置不同，可通过 `--vcontact-cluster-one-jar` 指定。只有 PC 或 VC 模式选择
`ClusterONE` 时才检查并传入该 JAR；两者都选择 `MCL` 时不要求 ClusterONE。integrated 模式会在
第一个耗时步骤开始前统一检查三个环境、两个数据库目录、六个分类数据库文件和
ClusterONE JAR；geNomad 模式只检查自己实际使用的环境和数据库。

## 使用示例

默认 integrated 模式：

```bash
MetaVirome run tax-classification \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/03_taxonomy_classification \
    -t 20 \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

高灵敏度 integrated 示例：

```bash
MetaVirome run tax-classification \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/03_taxonomy_classification \
    -m integrated \
    --refseq-sensitivity very-sensitive \
    --refseq-min-identity 30 \
    --vog-max-sensitivity \
    --vcontact-rel-mode Diamond \
    --vcontact-pcs-mode MCL \
    --vcontact-vcs-mode ClusterONE \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

geNomad 单方法：

```bash
MetaVirome run tax-classification \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/03_taxonomy_classification \
    -m genomad \
    --genomad-splits 8 \
    --genomad-lenient-taxonomy \
    --genomad-full-ictv-lineage \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

## 主要输出

```text
03_taxonomy_classification/
├── 01_genomad_annotation/
│   ├── genomad_output/
│   ├── vOTU.Taxonomy.raw.tsv
│   ├── vOTUs.proteins.faa
│   └── vOTUs.protein_to_votu.csv
├── 02_protein_evidence/               # 仅 integrated
│   ├── refseq/viral_refseq.diamond.tsv
│   └── vog/marker_vog.hmmsearch.tblout
├── 03_gene_sharing_network/           # 仅 integrated
│   ├── input/
│   ├── vcontact2_output/
│   └── genome_by_genome_overview.csv
├── logs/
├── vOTU_taxonomy.tsv
├── vOTU_taxonomy_evidence.tsv
├── taxonomy_summary.tsv
└── taxonomy_classification_run.json
```

`vOTU_taxonomy.tsv` 包含：

- vOTU ID；
- realm、kingdom、phylum、class、order、family、genus、species 八个字段；
- 标准化 taxonomy 字符串；
- 最低已注释等级；
- 最终采用的证据来源及支持信息；
- `Classified` 或 `Unclassified` 状态。

`vOTU_taxonomy_evidence.tsv` 保留每个 vOTU 的全部可用证据，而不仅是最终被选择的
证据，方便审计方法间差异。`taxonomy_summary.tsv` 汇总输入数量、分类率、证据
覆盖量、最终证据来源和最低注释等级。

## 输出目录复用和日志

- 新分析使用空的新目录；
- 完全相同的输入和参数使用 `--resume`；
- 修改任何阈值、方法、数据库或输入后使用 `--force` 或新目录；
- `--resume` 和 `--force` 不能同时使用。

续跑会校验完整配置、输入 FASTA SHA-256、所选数据库目录清单、Conda
`conda-meta` 包记录、步骤状态和全部步骤输出文件的 SHA-256。
每一步均有英文 `.log` 和 `.log.json` 记录；工作流总日志为
`logs/taxonomy_classification.log`。某一步失败或输出发生变化时不会复用为已完成结果。

## 调用软件

- [geNomad](https://github.com/apcamargo/genomad)
- [DIAMOND](https://github.com/bbuchfink/diamond)
- [HMMER](https://github.com/EddyRivasLab/hmmer)
- [vContact2](https://bitbucket.org/MAVERICLab/vcontact2/)
