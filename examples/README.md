# 🧪 MetaVirome sample data

English · [简体中文](#简体中文)

These five files contain synthetic data only. The three random contigs serve as a mock assembly. Both samples were drawn from these contigs, so the reads and assembly match. No real sample or reference genome was used.

| Input | Files | Contents |
|---|---|---|
| Mock assembly | [contigs.fasta](contigs.fasta) | 3 sequences of 6,000, 8,000 and 10,000 bp |
| Demo01 | [R1](reads/Demo01_R1.fastq.gz) · [R2](reads/Demo01_R2.fastq.gz) | 1,000 pairs × 150 bp per end |
| Demo02 | [R1](reads/Demo02_R1.fastq.gz) · [R2](reads/Demo02_R2.fastq.gz) | 1,000 pairs × 150 bp per end |

Random seed `20261228`. Each pair covers the two ends of a 300–440 bp fragment in opposite orientations. All bases have a fixed Phred score of 40. Leave the FASTQ files compressed.

## Preview the inputs

After [activating MetaVirome](../docs/INSTALL.md), run this from the repository root with both installation paths exported.

```bash
MetaVirome main-run -i examples/contigs.fasta -r examples/reads \
  -o example_preview --plan-only
```

Open `example_preview/MetaVirome_plan.json` and look for both pairs under `metadata.input_reads`. The preview writes a plan without running analysis tools. Use this dataset to check input handling. It is unsuitable for measuring virus detection accuracy or validating biological results.

## 简体中文

这套数据完全由随机序列生成。先生成 3 条模拟组装序列，再从中抽取片段，分别生成 Demo01 和 Demo02 两个样本的双端 reads。没有使用真实样本或参考基因组，也没有对 reads 重新组装。

每个样本包含 1,000 对 PE150 reads，片段长度为 300–440 bp，所有碱基的模拟质量值均为 Q40。FASTQ 文件无需解压。

按照[中文安装指南](../docs/INSTALL.zh-CN.md)激活环境并设置安装路径后，在项目根目录运行上方命令。打开 `example_preview/MetaVirome_plan.json`，检查 `metadata.input_reads` 是否包含两个样本的 R1 和 R2 文件。预览只写入运行计划。示例适合检查输入格式和配对，不能用于验证病毒检出率或生物学结论。
