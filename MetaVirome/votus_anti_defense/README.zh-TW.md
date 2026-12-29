# votus-anti-defense 子指令

[简体中文](README.md) · **繁體中文** · [專案首頁](../../README.zh-TW.md)

輸出目錄：`-o` 預設指定結果根目錄，自動添加 `10_votus_anti_defense/`；已指定標準模組目錄則直接使用。
已有執行記錄的舊目錄保留原配置。詳見[輸出目錄與零結果說明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.zh-TW.md)。

`MetaVirome run votus-anti-defense` 使用 AntiDefenseFinder 檢測分群後 vOTU 中已知的
抗防禦系統。推薦輸入 `MetaVirome run votus-cluster` 產生的 `vOTUs.fasta`。
該模組也已加入 `MetaVirome main-run` 預設流程，固定讀取
`02_votus_cluster/vOTUs.fasta` 並輸出到 `10_votus_anti_defense/`。

## 執行邏輯

1. 檢查輸入 FASTA、Conda 環境、模型資料庫、軟體版本和所需命令列選項。
2. 將每條 vOTU 規範化為唯一臨時 ID，同時儲存原始 ID、完整 header 和序列長度對應。
3. 以核酸 FASTA 呼叫 DefenseFinder；Pyrodigal 在軟體內部預測蛋白。
4. 使用 `--antidefensefinder-only`，只執行抗防禦系統模型。
5. 預設採用 `gembase`，因此不同 vOTU 被視為不同的有序 replicon，系統不會跨 vOTU
   錯誤拼接。
6. 將系統、系統基因和 HMM 命中座標對應回原始 vOTU ID，並產生統一彙整表。

## 環境和資料庫

```text
/path/to/MetaVirome_conda_environments/Virome-AntiDefenseFinder
/path/to/MetaVirome_db/antidefense-finder_db
```

模型目錄必須包含：

```text
antidefense-finder_db/
├── defense-finder-models/
│   ├── definitions/
│   ├── profiles/
│   └── metadata.yml
└── CasFinder/
    ├── definitions/
    ├── profiles/
    └── metadata.yml
```

ADF 模型位於 `defense-finder-models` 內部，無需再下載單獨的序列資料庫。資料庫安裝器使用
該環境中的 `defense-finder update --models-dir` 取得官方模型快照。

## 參數

| 參數 | 必需 | 預設值 | 說明 |
|---|---:|---|---|
| `--input_votus`, `--input-votus`, `--input`, `-i` | 是 | — | 分群後的核酸 `vOTUs.fasta` |
| `--output_dir`, `--out`, `-o` | 是 | — | 輸出目錄 |
| `--db_dir`, `--db-dir`, `-d` | 是 | — | `MetaVirome_db` 根目錄 |
| `--conda_env_dir`, `--conda-env-dir`, `-c` | 是 | — | Conda 環境上級目錄 |
| `--threads`, `-t` | 否 | `8` | DefenseFinder workers 數量 |
| `--coverage` | 否 | `0.4` | HMM profile 最低覆蓋比例，範圍 `(0, 1]` |
| `--db-type` | 否 | `gembase` | `ordered_replicon`、`gembase` 或 `unordered` |
| `--preserve-raw` / `--no-preserve-raw` | 否 | 保留 | 是否保留 MacSyFinder 原始結果 |
| `--skip-model-version-check` / `--check-model-version` | 否 | 跳過 | 是否聯網檢查模型版本 |
| `--no-cut-ga` | 否 | 關閉 | 關閉模型 GA cutoff；高級選項，可能降低可靠性 |
| `--log-level` | 否 | `INFO` | DefenseFinder 日誌級別 |
| `--index-dir` | 否 | 輸出目錄內 | MacSyFinder index 儲存目錄 |
| `--dry-run` | 否 | 關閉 | 僅顯示執行計畫 |
| `--resume` | 否 | 關閉 | 參數和資源指紋一致時安全續跑 |
| `--force` | 否 | 關閉 | 刪除本模組管理的結果後重新執行 |
| `--help`, `-h` | 否 | — | 顯示英文幫助 |

預設不啟用 `--no-cut-ga`，因此保留模型自己的 gathering thresholds。普通分析建議繼續使用
預設 `--coverage 0.4 --db-type gembase`。

## 範例

```bash
MetaVirome run votus-anti-defense \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/10_votus_anti_defense \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments \
    -t 20
```

需要提高 profile 覆蓋閾值時：

```bash
MetaVirome run votus-anti-defense \
    -i /path/to/vOTUs.fasta \
    -o /path/to/votus_anti_defense \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments \
    --coverage 0.6 \
    --log-level DEBUG
```

## 輸出

```text
OUTPUT_DIR/
├── 00_preflight/
│   └── runtime.json
├── 00_input/
│   ├── vOTUs.fasta
│   └── vOTU_id_map.tsv
├── 01_antidefensefinder/
│   ├── vOTUs.prt
│   ├── vOTUs_defense_finder_systems.tsv
│   ├── vOTUs_defense_finder_genes.tsv
│   └── vOTUs_defense_finder_hmmer.tsv
├── 02_summary/
│   ├── protein_to_vOTU.tsv
│   ├── antidefense_systems.with_vOTU.tsv
│   ├── antidefense_genes.with_vOTU.tsv
│   ├── antidefense_hmmer.with_vOTU.tsv
│   ├── vOTU_antidefense_summary.tsv
│   ├── antidefense_type_summary.tsv
│   └── run_summary.tsv
├── logs/
└── votus_anti_defense_run.json
```

`vOTU_antidefense_summary.tsv` 每條輸入 vOTU 保留一行。`status` 包括：

- `system_detected`：檢測到完整抗防禦系統。
- `hmm_hits_only`：存在 HMM 命中，但未滿足完整系統規則。
- `no_hit`：預測到蛋白，但沒有抗防禦命中。
- `no_predicted_proteins`：沒有預測到蛋白。

HMM-only 命中與完整系統分開儲存，避免把單個 profile 命中直接解釋為完整抗防禦系統。

## 續跑與日誌

重複使用非空輸出目錄時必須明確選擇 `--resume` 或 `--force`。`--resume` 會比較輸入、參數、
Conda 環境和模型資料庫指紋，並只跳過輸出指紋完整的步驟。所有流程日誌、外部程式輸出和失敗
診斷均為英文，便於在 Linux 集群上定位問題。
