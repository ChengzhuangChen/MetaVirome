# 專案流程圖與圖示

[简体中文](VISUALS.md) · **繁體中文** · [專案首頁](../README.zh-TW.md)

## MetaVirome 主流程

![MetaVirome workflow](assets/metavirome-workflow.svg)

[可編輯 SVG](assets/metavirome-workflow.svg) · [高清 PNG](assets/metavirome-workflow.png)

主圖展示預設流程。中央展示病毒識別、CheckV 過濾、分箱、分群和 vOTU 目錄。右側展示可選組裝、MetaQUAST 評估和雙端 reads 的用途。首次 CheckV 過濾排除 `Not-determined`，分群後的 CheckV 評估代表序列品質。

底部按分析主題歸類。分箱前的 contig 比對和最終 vOTU 比對分別產生 BAM 檔案。箭頭表示資料相依關係，`main-run` 按順序執行。圖中的 AMG 和宿主關聯均為計算預測。

## 圖示與文字標識

![MetaVirome wordmark](assets/metavirome-wordmark.svg)

圖示採用噬菌體與雙鏈序列的組合，配色以青綠、藍色和少量紫色為主。
背景透明，SVG 可無損縮放。

- [獨立圖示 SVG](assets/metavirome-icon.svg) / [PNG](assets/metavirome-icon.png)
- [橫向標識 SVG](assets/metavirome-wordmark.svg) / [PNG](assets/metavirome-wordmark.png)

## 程式碼依據與核對範圍

MetaVirome v0.1.2 的分類節點展示 vConTACT3 和 RefSeq v230。SVG 為可編輯源圖，PNG 按兩倍分辨率匯出。

| 圖中內容 | 本地原始碼 |
|---|---|
| 主流程順序、過濾/分箱/最終分群銜接、兩次 mapping 輸入 | [mainrun.py](../MetaVirome/commands/mainrun.py) |
| 輸出目錄編號和主流程計畫 | [main_run.py](../MetaVirome/workflows/main_run.py) |
| 獨立環境、資料庫目錄約定 | [config.py](../MetaVirome/config.py) |
| 鑑定方法、共識/交集/聯集規則 | [virus_identification/workflow.py](../MetaVirome/virus_identification/workflow.py) |
| CheckV 策略及 MMseqs2 預設閾值 | [votus_cluster/workflow.py](../MetaVirome/votus_cluster/workflow.py) |
| 宿主預設後端與 MAG 增強分支 | [host_branch.py](../MetaVirome/workflows/host_branch.py) |

抗防禦環境統一為 `Virome-AntiDefenseFinder`，資料庫仍是 `antidefense-finder_db`。
此圖不表示資料庫已下載、軟體已部署，或真實生物學資料已經完成執行。
