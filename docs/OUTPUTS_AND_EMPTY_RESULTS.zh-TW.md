# 輸出目錄、零結果與舊結果復原

[简体中文](OUTPUTS_AND_EMPTY_RESULTS.md) · **繁體中文** · [專案首頁](../README.zh-TW.md)

## 主指令與獨立子指令統一的目錄規則

`MetaVirome main-run -o /path/to/results` 在結果根目錄下建立各編號模組目錄。
獨立子指令現在也遵循同一規則：`-o` 預設指定結果根目錄，由程式添加模組目錄名。

| 子指令 | 自動添加的模組目錄 |
|---|---|
| `qc-assembly` | `00_qc_assembly` |
| `virus-identification` | `01_virus_identification` |
| `votus-cluster` | `02_votus_cluster` |
| `votus-tax-classification` | `03_taxonomy_classification` |
| `votus-lifestyle-prediction` | `04_lifestyle_prediction` |
| `votus-mapping` | `05_votu_mapping` |
| `virus-binning` | `06_virus_binning` |
| `votus-diversity` | `07_votu_diversity` |
| `votus-AMG` | `08_votus_amg` |
| `votus-host-prediction` | `09_votus_host_prediction` |
| `votus-anti-defense` | `10_votus_anti_defense` |

例如：

```bash
MetaVirome run virus-identification \
  -i /path/to/contigs.fasta \
  -o /path/to/results \
  -d /path/to/MetaVirome_db \
  -c /path/to/MetaVirome_conda_environments
```

結果寫入 `/path/to/results/01_virus_identification/`。
如果 `-o` 已經寫成 `/path/to/results/01_virus_identification`，程式直接使用該目錄，
不會再添加一層同名目錄。幫助中的 `OUTPUT_DIR` 指解析後的模組結果目錄。

已經存在對應模組執行記錄的舊版自定義目錄保留原配置，並顯示英文提示；原有的
`--resume` / `--force` 驗證繼續生效。若同時發現舊版記錄和同名編號子目錄，會拒絕
自動猜測，要求顯式指定編號模組目錄。自動添加的模組目錄若是符號連結，也會拒絕猜測目標。

`qc-assembly` 獨立於 `main-run`。啟用 MetaQUAST 後，`00_qc_assembly/metaquast/` 下的 `report.tsv` 和 `report.html` 應覆蓋所有輸入檔案。缺失報告或遺漏樣本時，評估失敗。
Python 設定物件及內部流程呼叫仍使用明確的模組路徑，不會自動重複添加編號。

## 什么情況下會正常結束為“零病毒結果”

以下情況屬於有效的無結果，而不是軟體執行失敗：

- 鑑定軟體正常結束，但沒有序列滿足選定的共識、交集或聯集規則。
- CheckV 正常結束且輸入 ID 一致，但所有序列被目前過濾條件排除。
- 前噬菌體排除或區域長度篩選後沒有剩餘序列。

主流程將 `MetaVirome_execution.json` 的狀態寫為 `completed-no-viruses`，
記錄停止階段、原因、已完成模組、跳過模組和舊結果歸檔位置，然後正常退出。
不會繼續執行分箱、MMseqs2、豐度及其他註解。

獨立 `votus-cluster` 在完整模式下保留空的 `vOTUs.fasta`、表頭形式的結果表、
`no_viruses.json` 以及已有過濾報告和英文日誌。空品質表不表示真正執行過最終 CheckV；
執行記錄會明確列出未執行步驟。主流程中的 CheckV 過濾階段不會偽造已完成的最終 vOTUs。
獨立鑑定也會在自己的執行記錄中明確標記 `completed-no-viruses`。

以下情況仍然回報錯誤，不會被包裝成零病毒結果：工具非零退出、預期檔案缺失、輸入檔案損壞、
CheckV 與 FASTA ID 不匹配、座標非法、資料庫或環境缺失。
原始輸入為空或沒有任何序列達到鑑定長度門檻，仍屬於需要使用者檢查的輸入問題。

## 如何避免舊結果混入空結果執行

若目前流程正常結束為零病毒結果，但結果目錄中還有先前的下游產物，程式只移動明確列入
模組管理範圍的過期產物，儲存在結果根目錄的 `previous_results/no-viruses-*/` 中。
獨立分群或 CheckV 階段也可能在自己的模組目錄下建立同名歸檔目錄。
每份歸檔帶有 `archive_manifest.json`，記錄原路徑、新路徑及移動狀態，便於追溯復原。

歸檔不是刪除；未納入程式管理範圍的筆記等檔案會留在原處。原始 contigs、reads、MAG、
資料庫和環境不能被歸檔。已明確關閉的宿主模組不會因空結果而被移動。
有效的目前鑑定與過濾診斷仍然保留。歸檔不會被當作目前結果自動讀取，也不會由常規
`--force` 自動清除。

需要復原時，先查看歸檔清單並確認原路徑沒有本次新檔案，再將所需檔案複製到獨立的復原目錄；
不要直接覆蓋正在使用的結果。若歸檔移動失敗，執行記錄會標記失敗，不會宣稱空結果處理已完成。

## 重複執行與輸入保護

主流程已有分析記錄時，不帶 `--resume`/`--force` 的重複執行會在修改舊計畫和執行記錄前拒絕。
`--plan-only` 請寫到另一個目錄，避免預覽覆蓋真實執行的計畫。`--resume` 還會在寫入前核對
原主流程計畫中的設定；修改輸入路徑、方法、閾值或啟用模組時請使用新目錄或明確 `--force`。
單獨的 `00_qc_assembly/` 結果不會阻止在同一結果根目錄啟動主流程。

所有模組的 `--force` 會先檢查全部待清理目標，拒絕與原始輸入、可選輸入、資料庫或環境
重疊的路徑及符號連結目標，再執行清理。AMG 的預處理 FASTA/affi 表、設定、自定義註解表，
宿主預測的 MAG 與已有 GTDB 輸出等也受保護。拒絕後不會先刪除一部分舊結果。

`--force` 會刪除模組擁有的舊結果，不是自動備份指令；保留舊分析時優先使用新的結果根目錄。

## 分析閾值保持獨立

降低鑑定 `-l` 不會自動改變下游科學閾值。例如，預設 DRAM-v 最短序列仍為 `2500 bp`，
PhaTYP 可選分支最短序列仍為 `5000 bp`，MetaPop 預設覆蓋堿基檢出閾值仍為 `5000`。
主流程在 `-l < 5000` 時會顯示相關英文提醒；短序列不一定在所有下游模組都有有效結果。

獨立 vRhyme 的最大冗餘蛋白數預設 `50`，主流程仍採用更保守的 `5`。
這些明確的預設值沒有因本次目錄與邊界修復而改變。
