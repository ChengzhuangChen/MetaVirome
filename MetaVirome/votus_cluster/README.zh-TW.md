# votus-cluster 子指令

[简体中文](README.md) · **繁體中文** · [專案首頁](../../README.zh-TW.md)

輸出目錄：`-o` 預設指定結果根目錄，自動添加 `02_votus_cluster/`；已指定標準模組目錄則直接使用。
已有執行記錄的舊目錄保留原配置。詳見[輸出目錄與零結果說明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.zh-TW.md)。

`MetaVirome run votus-cluster` 接收 `virus-identification` 產生的病毒序列，依次完成：

1. CheckV 初次品質評估；
2. 基於 CheckV 結果過濾序列；
3. 使用 MMseqs2 進行核苷酸分群；
4. 驗證並行布標準 vOTU 代表序列和分群成員表；
5. 對最終 vOTUs 再次執行 CheckV。

最終標準結果為 `vOTUs.fasta`，供宿主預測、分類、reads 回比等後續模組使用。

## 輸入和輸出路徑

完整主流程約定的前兩個模組目錄為：

```text
/使用者自定義輸出根目錄/
├── 01_virus_identification/
└── 02_votus_cluster/
```

推薦輸入檔案為：

```text
/使用者自定義輸出根目錄/01_virus_identification/consensus/final_virus_contigs.fasta
```

獨立執行時，`-o` 預設是結果根目錄，自動追加 `02_votus_cluster`；
若已寫到標準模組目錄則直接使用，不會重複嵌套。推薦寫法：

```bash
MetaVirome run votus-cluster \
    -i /path/to/01_virus_identification/consensus/final_virus_contigs.fasta \
    -o /path/to/02_votus_cluster \
    -t 20 \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

## 預設處理邏輯

第一次品質評估近似執行：

```bash
checkv end_to_end INPUT checkv_initial \
    --remove_tmp -d MetaVirome_db/checkv_db -t THREADS
```

預設 CheckV 後置過濾規則為：

```text
checkv_quality == "Not-determined"
OR (viral_genes == 0 AND (host_genes > 0 OR provirus == Yes))
```

分群前排除 Not-determined，即使關閉宿主證據過濾也不保留。預設不設定完整度或污染度閾值。分群後代表序列的 CheckV 評估不受影響。

**預設過濾不是宿主側翼切除。** `--checkv-provirus-policy retain` 沿用原始流程，
保留通過篩選的完整 contig。若用於 AMG 或宿主相關分析，可顯式選擇 `trim`，按
CheckV `contamination.tsv` 的 `region_types` 和 `region_coords_bp` 提取病毒區域；
`exclude` 則排除所有被 CheckV 標記為 provirus 的保留序列。不會根據名稱猜測區域。
這些操作發生在預設證據過濾之後，不會重新納入已被過濾掉的序列。

`trim` 為各病毒區域建立 `原始ID__provirus_編號`，並將原始 ID、1-based 閉區間座標、
原始長度及保留/排除原因寫入 `checkv_filter/sequence_regions.tsv`。
`--checkv-region-min-length` 預設 1000 bp；主流程選擇 trim 時自動使用主流程 `--len`。
`filtered_quality_summary.tsv` 仍描述提取前的原始 contig，不應解釋為提取後區域的 QC；
最終 `vOTUs_quality_summary.tsv` 會對實際代表序列重新評估。

預設分群近似執行：

```bash
mmseqs easy-cluster FILTERED_FASTA OUTPUT_PREFIX TMP_DIR \
    --min-seq-id 0.95 -c 0.85 --cov-mode 1 \
    --cluster-mode 2 -e 1e-5 --cluster-reassign \
    --threads THREADS -v 2
```

分群完成後，MetaVirome 會驗證：

- 每條過濾後序列必須且只能屬於一個分群；
- 每個代表序列必須存在於分群成員表；
- 代表序列 FASTA 與分群表中的代表 ID 必須完全一致。

驗證通過後發布 `vOTUs.fasta`，隨後再次執行 CheckV：

```bash
checkv end_to_end vOTUs.fasta checkv_votus \
    --remove_tmp -d MetaVirome_db/checkv_db -t THREADS
```

## 參數

| 參數 | 必須 | 預設值 | 說明 |
|---|---:|---|---|
| `--input_viruses`, `--input-viruses`, `--input`, `-i` | 是 | — | 輸入病毒 FASTA，支援 `.fa`、`.fna`、`.fasta`。 |
| `--output_dir`, `--out`, `-o` | 是 | — | 結果根目錄；自動追加 `02_votus_cluster/`，已指定標準模組目錄則直接使用。 |
| `--threads`, `-t` | 否 | `8` | CheckV 和 MMseqs2 使用的執行緒數。 |
| `--db_dir`, `--db`, `-d` | 是 | — | MetaVirome 資料庫根目錄；自動使用其中的 `checkv_db`。 |
| `--conda_env_dir`, `-c` | 是 | — | Conda 環境根目錄；自動使用 `Virome-CheckV` 和 `Virome-MMseqs2`。 |
| `--checkv-remove-tmp` / `--checkv-keep-tmp` | 否 | 刪除 | 刪除或保留兩次 CheckV 的臨時檔案。 |
| `--checkv-filter-host-evidence` / `--no-checkv-filter-host-evidence` | 否 | 開啟 | 開啟或關閉預設宿主/前噬菌體證據過濾規則。 |
| `--checkv-require-viral-genes` | 否 | 關閉 | 刪除 CheckV 報告 `viral_genes=0` 的全部序列。 |
| `--checkv-provirus-policy` | 否 | `retain` | `retain` 保留完整 contig；`trim` 提取病毒區域；`exclude` 排除前噬菌體。 |
| `--checkv-region-min-length` | 否 | `1000` | trim 模式下病毒區域最短長度，最低 1000 bp。 |
| `--checkv-min-completeness` | 否 | 不過濾 | 刪除 completeness 低於指定百分比的序列，範圍 `0–100`。 |
| `--checkv-remove-missing-completeness` | 否 | 關閉 | 同時刪除 completeness 為 `NA` 的序列；要求設定最低完整度。 |
| `--checkv-max-contamination` | 否 | 不過濾 | 刪除 contamination 高於指定百分比的序列，範圍 `0–100`。 |
| `--checkv-allowed-qualities` | 否 | 保留四個已判定等級 | 逗號分隔的保留等級。 |
| `--mmseqs-min-seq-id` | 否 | `0.95` | MMseqs2 最低核苷酸序列一致性。 |
| `--mmseqs-coverage` | 否 | `0.85` | MMseqs2 最低比對覆蓋度，即 `-c`。 |
| `--mmseqs-cov-mode` | 否 | `1` | 覆蓋度模式，允許 `0–5`；模式 1 對 target 應用閾值。 |
| `--mmseqs-cluster-mode` | 否 | `2` | 分群模式，允許 `0–3`；模式 2 為按序列長度進行 greedy clustering。 |
| `--mmseqs-evalue` | 否 | `1e-5` | 最大比對 E-value，必須大於 0。 |
| `--mmseqs-cluster-reassign` / `--no-mmseqs-cluster-reassign` | 否 | 開啟 | 開啟或關閉級聯分群成員重新分配。 |
| `--mmseqs-sensitivity` | 否 | MMseqs2 預設 | 預過濾靈敏度 `-s`，範圍 `1.0–7.5`。 |
| `--mmseqs-kmer-size` | 否 | MMseqs2 預設 | k-mer 長度 `-k`；`0` 表示自動選擇。 |
| `--mmseqs-max-seqs` | 否 | MMseqs2 預設 | 每條 query 的最大預過濾結果數。 |
| `--mmseqs-seq-id-mode` | 否 | MMseqs2 預設 | 一致性分母：`0`=比對長度，`1`=較短序列，`2`=較長序列。 |
| `--mmseqs-min-aln-len` | 否 | MMseqs2 預設 | 最短比對長度。 |
| `--mmseqs-cluster-steps` | 否 | MMseqs2 預設 | 級聯分群步數，範圍 `1–9`。 |
| `--mmseqs-single-step-clustering` | 否 | 關閉 | 使用單步分群；必須同時關閉 cluster reassign。 |
| `--mmseqs-split-memory-limit` | 否 | MMseqs2 預設 | 每個資料庫分塊的最大記憶體，例如 `32G`。 |
| `--mmseqs-db-load-mode` | 否 | MMseqs2 預設 | 載入模式：`0`=auto、`1`=fread、`2`=mmap、`3`=mmap+touch。 |
| `--mmseqs-mask-mode` | 否 | MMseqs2 預設 | 低復雜度屏蔽：`0`=關閉、`1`=開啟。 |
| `--mmseqs-mask-lower-case` / `--no-mmseqs-mask-lower-case` | 否 | MMseqs2 預設 | 明確設定小寫殘基是否參與 k-mer 搜尋。 |
| `--mmseqs-verbosity` | 否 | `2` | MMseqs2 日誌等級，允許 `0–3`。 |
| `--keep-mmseqs-tmp` | 否 | 關閉 | 保留 MMseqs2 臨時目錄以便排錯。 |
| `--dry-run` | 否 | 關閉 | 只顯示執行計畫，不建立輸出或執行軟體。 |
| `--resume` | 否 | 關閉 | 在輸入和設定完全一致時續跑，並跳過已驗證步驟。 |
| `--force` | 否 | 關閉 | 清理本模組管理的舊結果後重新執行。 |
| `--help`, `-h` | 否 | — | 顯示英文參數和詳細說明。 |

## CheckV 高級過濾條件

高級過濾條件採用“任意一個條件命中即刪除”的組合方式：

- `--checkv-require-viral-genes`：`viral_genes == 0` 時刪除；
- `--checkv-min-completeness X`：數值型 completeness 小於 `X` 時刪除；
- `--checkv-remove-missing-completeness`：同時刪除 completeness 為 `NA` 的序列；
- `--checkv-max-contamination X`：數值型 contamination 大於 `X` 時刪除；
- `--checkv-allowed-qualities`：僅保留列出的 CheckV 等級。

允許的品質等級為：`Complete`、`High-quality`、`Medium-quality`、
`Low-quality`。

這些選項是 MetaVirome 對 CheckV `quality_summary.tsv` 的後置篩選，不是
`checkv end_to_end` 的原生指令參數。

範例：

```bash
MetaVirome run votus-cluster \
    -i /path/to/01_virus_identification/consensus/final_virus_contigs.fasta \
    -o /path/to/02_votus_cluster \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments \
    --checkv-min-completeness 50 \
    --checkv-remove-missing-completeness \
    --checkv-max-contamination 10 \
    --checkv-allowed-qualities Complete,High-quality,Medium-quality
```

## ID 一致性和空結果處理

輸入 FASTA 標題中第一個空白字元前的內容作為序列 ID。輸入 FASTA ID、CheckV
`contig_id` 以及 MMseqs2 成員 ID 必須保持一致且唯一。

- FASTA 或 CheckV 表中存在重複 ID 時立即失敗；
- CheckV ID 和 FASTA ID 集合必須完全一致；
- FASTA 序列缺少 CheckV 記錄時，該序列不會進入過濾後 FASTA；
- CheckV 表含有 FASTA 中不存在的 ID 時，同樣視為結果完整性錯誤；
- ID 不一致時，程式先寫出審計檔案，再在 MMseqs2 啟動前終止；
- 日誌列出前 10 個異常 ID，`filter_summary.tsv` 記錄兩類異常的完整數量；
- 對最終 `vOTUs.fasta` 執行 CheckV 時，`quality_summary.tsv` 也必須恰好包含
  每一個 vOTU ID，不允許缺失或出現額外 ID。

如果全部序列被過濾，流程也會在 MMseqs2 啟動前終止，但以下診斷檔案會先完整寫出：

- `filtered_quality_summary.tsv`
- `removed_by_checkv_filter.ids.txt`
- `filter_summary.tsv`

因此錯誤資訊中提到的過濾報告始終可供檢查，不會再出現“先回報錯誤、報告尚未產生”的情況。

## 環境和資料庫

```text
MetaVirome_conda_environments/
├── Virome-CheckV/
└── Virome-MMseqs2/

MetaVirome_db/
└── checkv_db/
```

程式會在第一個耗時步驟啟動前統一檢查資料庫和兩個 Conda 環境，然後透過
`conda run --prefix` 呼叫，無需使用者手動啟用環境。

## 輸出檔案

```text
02_votus_cluster/
├── checkv_initial/
│   └── quality_summary.tsv
├── checkv_filter/
│   ├── filtered_viruses.fasta
│   ├── filtered_quality_summary.tsv
│   ├── removed_by_checkv_filter.ids.txt
│   └── filter_summary.tsv
├── mmseqs/
│   ├── votus_rep_seq.fasta
│   └── votus_cluster.tsv
├── checkv_votus/
│   └── quality_summary.tsv
├── logs/
│   ├── votus_cluster.log
│   ├── checkv_initial.log
│   ├── checkv_filter.log
│   ├── mmseqs_votu_cluster.log
│   ├── publish_votu_outputs.log
│   └── checkv_votus.log
├── vOTUs.fasta
├── vOTU_clusters.tsv
├── vOTU_clustering_summary.tsv
├── vOTUs_quality_summary.tsv
└── votus_cluster_run.json
```

每個步驟日誌還會產生對應的 `.log.json` 狀態記錄。`filter_summary.tsv` 包含過濾
數量、刪除原因、品質等級以及 FASTA/CheckV ID 一致性統計。

## 輸出目錄重複使用

- 新任務：使用新目錄，不添加 `--resume` 或 `--force`；
- 輸入和全部參數完全相同：使用 `--resume`；
- 修改輸入、路徑或任一參數：使用 `--force`，或者改用新輸出目錄；
- `--resume` 和 `--force` 不能同時使用。

續跑會核對完整參數、輸入路徑、輸入檔案 SHA-256、CheckV 資料庫目錄清單、
CheckV/MMseqs2 Conda 包記錄、步驟狀態以及每個步驟輸出檔案
的 SHA-256。上游步驟需要重跑時，模組會重新產生其下游結果，防止舊 CheckV 或
MMseqs2 結果與新參數混用。

## 軟體官方文件

- [CheckV](https://pypi.org/project/checkv/)
- [MMseqs2](https://github.com/soedinglab/MMseqs2)
