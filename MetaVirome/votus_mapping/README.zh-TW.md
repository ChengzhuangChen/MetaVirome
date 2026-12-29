# votus-mapping 子指令

[简体中文](README.md) · **繁體中文** · [專案首頁](../../README.zh-TW.md)

輸出目錄：`-o` 預設指定結果根目錄，自動添加 `05_votu_mapping/`；已指定標準模組目錄則直接使用。
已有執行記錄的舊目錄保留原配置。詳見[輸出目錄與零結果說明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.zh-TW.md)。

`MetaVirome run votus-mapping` 將 `votus-cluster` 產生的 `vOTUs.fasta` 作為參考序列，
把一個或多個宏基因組雙端定序樣本回比到 vOTU，產生座標排序 BAM、BAM 索引、
比對統計和 CoverM 相對豐度表。

該模組不使用資料庫，只呼叫以下環境：

```text
/path/to/MetaVirome_conda_environments/Virome-mapping
```

該環境需安裝 Bowtie2、SAMtools 和 CoverM。MetaVirome 透過環境絕對路徑呼叫工具，
使用者無需手動執行 `conda activate`。

## reads 輸入格式

推薦直接提供存放雙端定序資料的目錄：

```bash
-r /path/to/clean_reads
```

程式只掃描該目錄頂層，不遞歸掃描子目錄，自動配對以下命名：

```text
Sample_R1.fastq.gz      Sample_R2.fastq.gz
Sample_R1_001.fastq.gz  Sample_R2_001.fastq.gz
Sample.1.fastq          Sample.2.fastq
Sample-1.fastq.gz       Sample-2.fastq.gz
```

接受 `.fastq`、`.fastq.gz`、`.fq` 和 `.fq.gz`。目錄中每一個 FASTQ 都必須能按樣本名形成唯一的
R1/R2 配對；孤立 R1、孤立 R2、重複 mate、空檔案或不符合命名規範的 FASTQ 都會在
啟動分析前回報錯誤並列出檔案。仍相容舊的 `-r 'R1,R2;R1,R2'` 寫法。

同一個 reads 檔案不能重複出現在不同樣本或不同 mate 中；重複輸入會直接回報錯誤，不再自動
改成另一個樣本名後重複計數。樣本 ID 按大小寫不敏感規則檢查唯一性。

範例：

```bash
MetaVirome run votus-mapping \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -r /path/to/clean_reads \
    -o /path/to/05_votu_mapping \
    -t 20 \
    -c /path/to/MetaVirome_conda_environments
```

## 預設流程與效率優化

```text
vOTUs.fasta
  -> bowtie2-build（每次執行只建一次索引）
  -> Bowtie2 --very-sensitive（不同樣本可並行）
  -> 管道直接傳給 samtools sort（不產生中間 SAM）
  -> samtools quickcheck / index / flagstat
  -> CoverM contig --methods rpkm tpm
  -> vOTU_abundance_rpkm_tpm.tsv
```

`--threads` 是總執行緒預算。未指定 `--sample-jobs` 時，程式會結合樣本數和執行緒數
自動並行最多 4 個樣本，並為每個並行樣本分別分配 Bowtie2 與 SAMtools 執行緒，避免
簡單地讓每個樣本占用全部執行緒。BAM 預設採用 SAMtools 自身的壓縮設定；獨立子指令
允許使用者調整。主流程保持參考指令碼的 Bowtie2 和 SAMtools 預設行為。

## 參數

| 參數 | 必須 | 預設值 | 說明 |
|---|---:|---|---|
| `--input_votus`, `--input-votus`, `--input`, `-i` | 是 | — | vOTU FASTA；支援 `.fa`、`.fna`、`.fasta` |
| `--input_reads`, `--input-reads`, `--reads`, `-r` | 是 | — | 推薦提供雙端 reads 目錄；也相容 `R1,R2;R1,R2` |
| `--output_dir`, `--out`, `-o` | 是 | — | 輸出目錄；主流程固定為 `05_votu_mapping` |
| `--threads`, `-t` | 否 | `8` | 總執行緒預算；CoverM 使用該執行緒數 |
| `--conda_env_dir`, `-c` | 是 | — | 包含 `Virome-mapping` 環境的上級目錄 |
| `--sample-jobs` | 否 | 自動 | 並行處理的樣本數；自動模式最多 4 個 |
| `--bowtie2-threads` | 否 | 自動 | 每個並行樣本的 Bowtie2 執行緒數 |
| `--samtools-threads` | 否 | 自動 | 每個並行樣本的 SAMtools 附加執行緒數；允許 `0` |
| `--sort-memory` | 否 | `4G` | samtools sort 每執行緒記憶體，支援整數或 K/M/G 後綴 |
| `--sort-compression-level` | 否 | SAMtools 預設 | BAM 壓縮等級 `0–9`；低值更快、高值更省磁碟 |
| `--bowtie2-index-offrate` | 否 | Bowtie2 預設 | Bowtie2 索引 SA 採樣率；較低值增加索引記憶體並可能加快多命中搜尋 |
| `--bowtie2-preset` | 否 | `very-sensitive` | `very-fast`、`fast`、`sensitive`、`very-sensitive` |
| `--bowtie2-orientation` | 否 | `fr` | 雙端方向：`fr`、`rf` 或 `ff` |
| `--bowtie2-local` / `--bowtie2-end-to-end` | 否 | end-to-end | 局部或端到端比對 |
| `--bowtie2-dovetail` | 否 | 關閉 | 將 dovetail 配對視為 concordant |
| `--bowtie2-no-contain` | 否 | 關閉 | 不把一端完全包含另一端的情況視為 concordant |
| `--bowtie2-no-overlap` | 否 | 關閉 | 不把兩端重疊的情況視為 concordant |
| `--bowtie2-no-mixed` | 否 | 關閉 | 關閉配對失敗後的單端回退搜尋 |
| `--bowtie2-no-discordant` | 否 | 關閉 | 不報告 discordant 配對 |
| `--bowtie2-min-insert` | 否 | Bowtie2 預設 | 最小插入片段長度 `-I` |
| `--bowtie2-max-insert` | 否 | Bowtie2 預設 | 最大插入片段長度 `-X` |
| `--bowtie2-k` | 否 | Bowtie2 預設 | 每條 read 最多報告的比對數 `-k` |
| `--bowtie2-seed` | 否 | Bowtie2 預設 | Bowtie2 隨機種子 |
| `--bowtie2-score-min` | 否 | Bowtie2 預設 | 最低得分函式，例如 `L,-0.6,-0.6` |
| `--bowtie2-trim5` | 否 | `0` | 從每條 read 的 5′ 端裁剪的堿基數 |
| `--bowtie2-trim3` | 否 | `0` | 從每條 read 的 3′ 端裁剪的堿基數 |
| `--bowtie2-no-unal` | 否 | 關閉 | 不把未比對 reads 寫入 BAM，減少體積和 I/O |
| `--coverm-methods` | 否 | `rpkm,tpm` | CoverM 指標，英文逗號分隔 |
| `--coverm-min-read-aligned-length` | 否 | CoverM 預設 `0` | 單條 read 最少比對堿基數 |
| `--coverm-min-mapq` | 否 | CoverM 預設 `0` | 最低比對 MAPQ，範圍 `0–254`；設為 `0` 時 CoverM 仍排除 MAPQ 255 |
| `--coverm-min-read-percent-identity` | 否 | CoverM 預設 `0` | 單條 read 最低一致性百分比 |
| `--coverm-min-read-aligned-percent` | 否 | CoverM 預設 `0` | 單條 read 最低比對覆蓋百分比 |
| `--coverm-min-read-aligned-length-pair` | 否 | CoverM 預設 | 一對 reads 合計最少比對堿基數；會要求 proper pair |
| `--coverm-min-read-percent-identity-pair` | 否 | CoverM 預設 | 一對 reads 的最低整體一致性百分比；會要求 proper pair |
| `--coverm-min-read-aligned-percent-pair` | 否 | CoverM 預設 | 一對 reads 的最低整體比對覆蓋百分比；會要求 proper pair |
| `--coverm-trim-min` | 否 | CoverM 預設 `5` | `trimmed_mean` 去除的低覆蓋位置百分位；僅與該方法一起使用 |
| `--coverm-trim-max` | 否 | CoverM 預設 `95` | `trimmed_mean` 保留到的高覆蓋位置百分位；僅與該方法一起使用 |
| `--coverm-proper-pairs-only` | 否 | 關閉 | 只使用 proper-pair 比對 |
| `--coverm-exclude-supplementary` | 否 | 關閉 | 排除 supplementary 比對 |
| `--coverm-include-secondary` | 否 | 關閉 | 納入 CoverM 預設排除的 secondary 比對 |
| `--coverm-min-covered-fraction` | 否 | CoverM 預設 `0` | 覆蓋比例低於閾值的 vOTU 記為 0，範圍 `0–1` |
| `--coverm-contig-end-exclusion` | 否 | CoverM 預設 `75` | 計算時從 vOTU 兩端各排除的堿基數 |
| `--coverm-output-format` | 否 | `dense` | `dense` 或 `sparse` |
| `--coverm-no-zeros` | 否 | 關閉 | 不輸出豐度為 0 的 vOTU |
| `--dry-run` | 否 | 關閉 | 只顯示計畫，不建立輸出 |
| `--resume` | 否 | 關閉 | 相同輸入、環境和參數下跳過指紋驗證通過的步驟 |
| `--force` | 否 | 關閉 | 僅清理該模組管理的結果後重新執行 |
| `--help`, `-h` | 否 | — | 顯示完整英文幫助 |

`--coverm-methods` 支援 CoverM contig 官方方法：`mean`、`trimmed_mean`、
`coverage_histogram`、`covered_fraction`、`covered_bases`、`variance`、`length`、
`count`、`metabat`、`reads_per_base`、`anir`、`rpkm` 和 `tpm`。其中
`coverage_histogram` 和 `metabat` 會改變表格結構，通常不應與常規單值指標混用。
三個 `*-pair` 閾值中的任意一個啟用時，MetaVirome 會按 CoverM 的要求自動加入
`--proper-pairs-only`；無需再手動重複指定該開關。

## 主流程中的 mapping

`MetaVirome main-run` 會自動使用輸入 reads 和
`02_votus_cluster/vOTUs.fasta`，把結果寫入 `05_votu_mapping/`。主流程不開放 mapping
高級調節參數，固定採用參考指令碼預設值：Bowtie2 `--very-sensitive`、samtools sort
每執行緒記憶體 `4G`、CoverM `--methods rpkm tpm`。需要高級參數時，單獨執行
`MetaVirome run votus-mapping`。

## 輸出目錄

```text
05_votu_mapping/
├── votus_mapping_run.json
├── samples.tsv
├── bowtie2_index/
│   ├── vOTUs.*.bt2 或 vOTUs.*.bt2l
│   └── index_manifest.json
├── bam/
│   ├── Sample.sorted.bam
│   └── Sample.sorted.bam.bai
├── flagstat/
│   └── Sample.flagstat.txt
├── logs/
│   ├── votus_mapping.log
│   ├── bowtie2_index.log
│   ├── Sample.mapping.log
│   ├── Sample.bowtie2.stderr.log
│   ├── coverm_abundance.log
│   └── 每一步對應的 .log.json
└── vOTU_abundance_rpkm_tpm.tsv
```

Bowtie2 比對率摘要儲存在每個樣本的 `*.bowtie2.stderr.log`；SAMtools 的總 reads、
mapped、properly paired 等統計儲存在 `flagstat/`；完整指令、執行緒分配、環境檢查、
步驟狀態和錯誤 traceback 記錄在 `logs/votus_mapping.log`。

相同設定中斷後使用 `--resume`。修改 reads、參數或環境後，應使用 `--force` 或新
輸出目錄。不同樣本的 BAM 可獨立續跑；只要索引仍通過驗證，一個樣本重跑不會強制
重跑其他已經驗證成功的樣本，但 CoverM 彙整表會重新產生。
