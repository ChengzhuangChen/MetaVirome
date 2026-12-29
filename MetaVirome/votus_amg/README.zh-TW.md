# vOTU 輔助代謝基因鑑定

[简体中文](README.md) · **繁體中文** · [專案首頁](../../README.zh-TW.md)

輸出目錄：`-o` 預設指定結果根目錄，自動添加 `08_votus_amg/`；已指定標準模組目錄則直接使用。
已有執行記錄的舊目錄保留原配置。詳見[輸出目錄與零結果說明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.zh-TW.md)。

`MetaVirome run votus-AMG` 使用 VirSorter2 與 DRAM-v 對 `votus-cluster` 產生的
`vOTUs.fasta` 進行輔助代謝基因（AMG）鑑定。

## 預設邏輯

```text
vOTUs.fasta
  └── VirSorter2 --prep-for-dramv
        ├── final-viral-combined-for-dramv.fa
        └── viral-affi-contigs-for-dramv.tab
              └── DRAM-v.py annotate
                    └── annotations.tsv
                          └── DRAM-v.py distill
                                └── vOTUs_AMGs.tsv
```

DRAM-v 的 `-v` 參數需要與輸入 FASTA 配套的 VirSorter2 affi-contigs 表。因此，預設模式
會針對最終 `vOTUs.fasta` 重新執行一次 `--prep-for-dramv`，不會自動重複使用分群前病毒序列
產生的 affi 表。

## 環境和資料庫

核心 DRAM-v 環境：

```text
/path/to/MetaVirome_conda_environments/Virome-DRAM-v
```

資料庫：

```text
/path/to/MetaVirome_db/dram_db
```

使用者在指令中只需提供環境根目錄和資料庫根目錄。程式會自動尋找
`dram_db/DRAM_CONFIG.json`、`dram_db/CONFIG` 或唯一的嵌套設定檔。
該設定必須指向已經完成 DRAM setup 的註解資料庫；實際可用的 KEGG、KOfam、
dbCAN、MEROPS 或 UniRef 等資料庫會直接影響 `annotations.tsv` 和 AMG 結果內容。

預設自動準備模式還需要：

```text
/path/to/MetaVirome_conda_environments/Virome-VirSorter2
/path/to/MetaVirome_db/VirSorter2_db
```

如果使用者已經提供配套的 DRAM-v FASTA 與 affi 表，則只呼叫 `Virome-DRAM-v` 環境。

## 基礎用法

```bash
MetaVirome run votus-AMG \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/08_votus_amg \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments \
    -t 20
```

使用已有 VirSorter2 DRAM-v 輸入：

```bash
MetaVirome run votus-AMG \
    -i /path/to/vOTUs.fasta \
    --virsorter-dramv-dir /path/to/virsorter/for-dramv \
    -o /path/to/votus_AMG \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

也可以分別提供：

```bash
--dramv-fasta final-viral-combined-for-dramv.fa \
--virsorter-affi viral-affi-contigs-for-dramv.tab
```

這兩個參數必須同時使用。

## 參數

### 基礎參數

| 參數 | 必須 | 預設值 | 說明 |
|---|---|---|---|
| `--input_votus`, `--input-votus`, `--input`, `-i` | 是 | — | `votus-cluster` 產生的最終 `vOTUs.fasta` |
| `--output_dir`, `--out`, `-o` | 是 | — | 輸出目錄；主流程使用 `08_votus_amg` |
| `--db_dir`, `--db-dir`, `-d` | 是 | — | `MetaVirome_db` 根目錄 |
| `--conda_env_dir`, `--conda-env-dir`, `-c` | 是 | — | Conda 環境根目錄 |
| `--threads`, `-t` | 否 | `8` | VirSorter2 和 DRAM-v annotate 執行緒數 |
| `--dram-config` | 否 | 自動發現 | 顯式指定 DRAM `CONFIG` 或 `DRAM_CONFIG.json` |

### 已準備輸入

| 參數 | 必須 | 預設值 | 說明 |
|---|---|---|---|
| `--virsorter-dramv-dir` | 否 | 自動重新執行 VirSorter2 | 包含配套 FASTA 和 affi 表的目錄 |
| `--dramv-fasta` | 條件必須 | — | 已準備的 `final-viral-combined-for-dramv.fa` |
| `--virsorter-affi` | 條件必須 | — | 已準備的 `viral-affi-contigs-for-dramv.tab` |

### VirSorter2 參數

以下參數僅用於自動執行 VirSorter2 的準備階段。若已透過 `--virsorter-dramv-dir` 或
`--dramv-fasta`/`--virsorter-affi` 提供配套輸入，則不能再顯式設定這些準備參數，
因為此時不會執行 VirSorter2；程式會提前回報錯誤而不是靜默忽略參數。

| 參數 | 預設值 | 說明 |
|---|---|---|
| `--virsorter-min-length` | `1000` | DRAM-v 準備階段的最短序列長度，最低 1000 bp |
| `--virsorter-min-score` | `0.5` | 最低病毒評分 |
| `--virsorter-include-groups` | 工具預設值 | 逗號分隔的病毒組 |
| `--virsorter-keep-original-seq` / `--virsorter-trim-original-seq` | 保留 | 是否保留完整病毒預測的原始序列 |
| `--virsorter-remove-tmpdir` / `--virsorter-keep-tmpdir` | 刪除 | 是否刪除 VirSorter2 臨時目錄 |
| `--virsorter-viral-gene-enrich-off` | 關閉 | 輸入已確認為病毒序列時，關閉“病毒基因多於細胞基因”的富集要求，以提高 vOTU 保留率 |

`--virsorter-viral-gene-enrich-off` 適合僅借助 VirSorter2 產生 DRAM-v 配套檔案的場景；
預設保持關閉，以延續原流程的篩選行為，使用者可按資料來源主動開啟。

### DRAM-v annotate 參數

| 參數 | 預設值 | 說明 |
|---|---|---|
| `--dramv-min-contig-size` | `2500` | 進入 DRAM-v 基因預測的最短 contig |
| `--dramv-split-contigs` | 關閉 | 在註解前讓 DRAM-v 拆分輸入 contig |
| `--dramv-prodigal-mode` | `meta` | `train`、`meta` 或 `single` |
| `--dramv-translation-table` | `11` | Prodigal 翻譯表，範圍 1–25 |
| `--dramv-bit-score-threshold` | `60` | 正向搜尋最低 bit score |
| `--dramv-rbh-bit-score-threshold` | `350` | reciprocal best hit 最低 bit score |
| `--dramv-kofam-use-dbcan2-thresholds` | 關閉 | 對 KOfam 使用 dbCAN2 風格閾值 |
| `--dramv-use-uniref` | 關閉 | 啟用 UniRef；顯著增加時間和記憶體需求 |
| `--dramv-low-mem-mode` | 關閉 | 跳過 UniRef，並優先使用 KOfam |
| `--dramv-skip-trnascan` | 關閉 | 跳過 tRNAscan |
| `--dramv-keep-tmp-dir` | 關閉 | 保留 DRAM-v 臨時檔案 |
| `--dramv-verbose` | 關閉 | 輸出更詳細的 DRAM-v 日誌 |

`--dramv-use-uniref` 和 `--dramv-low-mem-mode` 互斥。

### DRAM-v distill 參數

| 參數 | 預設值 | 說明 |
|---|---|---|
| `--dramv-groupby-column` | `scaffold` | 用作病毒基因組片段單位的註解列 |
| `--dramv-max-auxiliary-score` | `3` | 作為潛在 AMG 保留的最大 auxiliary score |
| `--dramv-remove-transposons` | 關閉 | 排除具有轉座子證據的 scaffold 上的基因 |
| `--dramv-remove-fs` | 關閉 | 排除靠近 scaffold 末端的基因 |
| `--dramv-custom-distillate` | 無 | 自定義 distillate 表 |

### 執行控制

| 參數 | 預設值 | 說明 |
|---|---|---|
| `--dry-run` | 關閉 | 只顯示執行計畫 |
| `--resume` | 關閉 | 輸入、參數、資料庫和環境一致時安全續跑 |
| `--force` | 關閉 | 刪除模組管理的舊結果後重新執行 |

## 輸出目錄

```text
08_votus_amg/
├── 01_virsorter2_prep_for_dramv/     # 自動準備模式
│   └── pass/for-dramv/
│       ├── final-viral-combined-for-dramv.fa
│       └── viral-affi-contigs-for-dramv.tab
├── 02_dramv_annotate/
│   └── annotations.tsv
├── 03_dramv_distill/
│   ├── amg_summary.tsv
│   ├── vMAG_stats.tsv                 # DRAM-v 版本支援時產生
│   └── product.html                   # DRAM-v 版本支援時產生
├── vOTUs_AMGs.tsv                     # 規範化發布的 AMG 主結果
├── votus_AMG_summary.tsv              # 輸入、註解和 AMG 數量統計
├── votus_amg_run.json
└── logs/
    ├── votus_AMG.log
    ├── 01_virsorter2_prep_for_dramv.log
    ├── 02_dramv_annotate.log
    └── 03_dramv_distill.log
```

只有 DRAM-v annotate 結果包含 `auxiliary_score`、distill 成功產生非空
`amg_summary.tsv`，並且所有外部指令返回成功後，執行記錄才會標記為 completed。
