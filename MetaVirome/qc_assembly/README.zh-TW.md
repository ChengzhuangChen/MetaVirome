# `MetaVirome run qc-assembly`

[简体中文](README.md) · **繁體中文** · [專案首頁](../../README.zh-TW.md)

輸出目錄：`-o` 預設指定結果根目錄，自動添加 `00_qc_assembly/`；已指定標準模組目錄則直接使用。
已有執行記錄的舊目錄保留原配置。詳見[輸出目錄與零結果說明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.zh-TW.md)。

該模組針對宏基因組雙端 reads 依次執行 fastp 品質控制和宏基因組組裝。每個樣本獨立處理，最終在
`assembled_contigs/` 中發布一個標準化命名的 contig FASTA。執行環境固定為：

```text
<CONDA_ENV_DIR>/Virome-qc_assembly
```

## 兩種組裝軟體的區別

| 軟體 | 特點 | 更適合的場景 |
|---|---|---|
| MEGAHIT（預設） | 速度快、記憶體效率高，適合大規模宏基因組資料；預設使用軟體自身的多 k-mer 調度 | 樣本較多、群落復雜、計算時間或記憶體有限 |
| metaSPAdes | 多 k-mer 圖組裝通常更耗時、占用更多記憶體，適合在資源充足時追求更充分的組裝 | 樣本較少、記憶體充足、希望比較另一種高靈敏度組裝結果 |

兩種軟體沒有對所有資料集都絕對占優。建議同一個專案保持統一的組裝軟體和參數；若需要比較，使用不同輸出目錄分別執行，避免結果混用。

## 預設參數

參考提供的 fastp 和 SPAdes 指令碼：

- fastp：合格堿基閾值 `Q20`，過濾後最短 read 長度 `50 bp`。
- metaSPAdes：`-k 21,33,55,77`、`--memory 300`、`--only-assembler`。
- MEGAHIT：作為預設組裝器，採用軟體標準 k-mer 調度、`0.9` 記憶體比例和 `200 bp` 最短輸出 contig。
- 總執行緒數預設 `20`；為避免多個大型組裝任務同時占滿記憶體，預設一次只組裝一個樣本，可用 `--sample-jobs` 顯式增加並行數。

## 輸入方式

推薦直接提供 reads 目錄：

```bash
MetaVirome run qc-assembly \
    -r /path/to/raw_reads \
    -o /path/to/00_qc_assembly \
    -c /path/to/MetaVirome_conda_environments \
    -t 20
```

目錄範例：

```text
raw_reads/
├── Sample1_R1.fastq.gz
├── Sample1_R2.fastq.gz
├── Sample2_R1_001.fastq.gz
└── Sample2_R2_001.fastq.gz
```

也支援原有的 `R1,R2;R1,R2` 寫法：

```bash
MetaVirome run qc-assembly \
    -r '/path/to/S1_R1.fastq.gz,/path/to/S1_R2.fastq.gz;/path/to/S2_R1.fastq.gz,/path/to/S2_R2.fastq.gz' \
    -o /path/to/00_qc_assembly \
    -c /path/to/MetaVirome_conda_environments
```

逗號和分號兩側不能有空格。支援 `.fastq`、`.fastq.gz`、`.fq` 與 `.fq.gz`。

## 選擇 metaSPAdes

```bash
MetaVirome run qc-assembly \
    -r /path/to/raw_reads \
    -o /path/to/00_qc_assembly_metaspades \
    -c /path/to/MetaVirome_conda_environments \
    --assembler metaspades \
    --metaspades-k 21,33,55,77 \
    --metaspades-memory-gb 300
```

預設使用 `--metaspades-only-assembler`，與提供的指令碼一致。若希望讓 SPAdes 自己執行錯誤校正，可改用 `--metaspades-error-correction`，但 fastp 已經完成基本品質控制，且該步驟會進一步增加執行時間和磁碟消耗。

## 用 MetaQUAST 評估 contigs

`Virome-qc_assembly` 已包含 QUAST 5.3.0 提供的 `metaquast` 指令。評估不需要額外資料庫。以下範例假定已啟用 MetaVirome 並設定 `METAVIROME_CONDA_ENV_DIR`，也可以用 `-c` 指定環境的上層目錄。

**從 reads 開始。** 所有樣本組裝完成後，預設會自動執行一次 MetaQUAST，使用總執行緒預算產生一份聯合報告。只需要品質控制與組裝時，加上 `--no-metaquast`。舊指令碼中的 `--metaquast` 仍然有效。若要用 `--resume` 繼續先前未啟用評估的組裝工作，請同時加上 `--no-metaquast` 以維持原有設定。

```bash
MetaVirome run qc-assembly -r examples/reads -o assembly -t 8
```

**已有 contigs。** 選擇以下一個指令。`-i` 自動啟用 MetaQUAST，跳過品質控制與組裝，不與 `-r` 同用。也可以直接評估舊版本產生的 `assembled_contigs/`，無需用 `--force` 重新組裝。

```bash
MetaVirome run qc-assembly -i examples/contigs.fasta -o assessment
MetaVirome run qc-assembly -i assembly/00_qc_assembly/assembled_contigs -o comparison
```

目錄模式只讀取目前層的未壓縮 `.fa`、`.fasta` 或 `.fna` 檔案。每個 FASTA 檔案對應報告中的一欄。程式去掉副檔名和末尾的 `.contigs` 作為欄名。名稱須以字母或數字開頭，可包含點、底線和連字號，忽略大小寫後不得重複。

在輸出根目錄的 `00_qc_assembly/metaquast/` 下開啟 `report.html`，或讀取 `report.tsv`。`--metaquast-min-contig` 預設 500 bp，僅用於評估。比較多份組裝結果時應使用相同的長度下限。N50 反映組裝連續性，不能單獨用來判斷完整性或準確性。該模式關閉參考序列搜尋和下載，不提供參考基因組比對指標。

`--dry-run` 可預覽指令。`-i` 模式把執行記錄儲存為 `metaquast_run.json`，日誌位於 `logs/metaquast_assessment.log`。`--resume` 會核對輸入檔案、參數和報告。報告缺失或樣本不全時，檢查 `logs/metaquast.log`，確認每個檔案都含有達到長度下限的 contig。修改參數時建議選擇新目錄。

## 主要輸出

```text
00_qc_assembly/
├── clean_reads/                  # fastp 清潔雙端 reads
├── fastp_reports/                # 每個樣本的 HTML 與 JSON 報告
├── assembly_work/                # 組裝軟體原始輸出
├── assembled_contigs/            # 標準化發布的 SAMPLE.contigs.fasta
├── metaquast/                    # 預設產生的聯合評估報告
├── logs/                         # 英文工作流日誌、步驟日誌及 JSON 執行記錄
├── samples.tsv                   # 輸入、清潔 reads 與 contig 檔案對應關係
└── qc_assembly_run.json          # 參數、輸入指紋和執行狀態
```

同一輸出目錄再次執行時，參數和輸入完全一致可使用 `--resume`；變更參數後應使用新目錄或 `--force`。`--force` 只清理該模組管理的輸出路徑。
