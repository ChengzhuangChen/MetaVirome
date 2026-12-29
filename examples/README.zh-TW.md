# 🧪 MetaVirome 範例資料

[English](README.md) · [简体中文](README.md#简体中文) · **繁體中文** · [專案首頁](../README.zh-TW.md)

這套資料共約 433 KiB。先產生 3 條隨機序列作為模擬組裝結果，再從中抽取片段，產生 Demo01、Demo02、Demo03、Demo04 和 Demo05 共 5 個樣本的雙端 reads。沒有使用真實樣本或參考基因組，也沒有對 reads 重新組裝。

| 輸入 | 檔案 | 內容 |
|---|---|---|
| 模擬組裝 | [contigs.fasta](contigs.fasta) | 3 條序列，長度分別為 6,000、8,000 和 10,000 bp |
| Demo01 | [R1](reads/Demo01_R1.fastq.gz) · [R2](reads/Demo01_R2.fastq.gz) | 1,000 對，每端 150 bp |
| Demo02 | [R1](reads/Demo02_R1.fastq.gz) · [R2](reads/Demo02_R2.fastq.gz) | 1,000 對，每端 150 bp |
| Demo03 | [R1](reads/Demo03_R1.fastq.gz) · [R2](reads/Demo03_R2.fastq.gz) | 1,000 對，每端 150 bp |
| Demo04 | [R1](reads/Demo04_R1.fastq.gz) · [R2](reads/Demo04_R2.fastq.gz) | 1,000 對，每端 150 bp |
| Demo05 | [R1](reads/Demo05_R1.fastq.gz) · [R2](reads/Demo05_R2.fastq.gz) | 1,000 對，每端 150 bp |

隨機種子為 `20261228`。每個樣本包含 1,000 對 PE150 reads，片段長度為 300–440 bp，所有堿基的模擬品質值均為 Q40。FASTQ 檔案無需解壓。

## 預覽輸入

依照[繁體中文安裝指南](../docs/INSTALL.zh-TW.md)啟用環境並設定路徑後，在專案根目錄執行下列指令。

```bash
MetaVirome main-run -i examples/contigs.fasta -r examples/reads \
  -o example_preview --plan-only
```

開啟 `example_preview/MetaVirome_plan.json`，檢查 `metadata.input_reads` 是否包含 5 個樣本的全部 10 個 FASTQ 檔案。預覽只寫入執行計畫。範例適合檢查輸入格式和配對，不能用於驗證病毒檢出率或生物學結論。
