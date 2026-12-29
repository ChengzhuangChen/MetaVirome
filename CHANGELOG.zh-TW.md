# MetaVirome 更新紀錄

[English](CHANGELOG.md) · **繁體中文** · [專案首頁](README.zh-TW.md)

## v0.1.2 — MetaQUAST 組裝評估（2026 年 12 月 29 日）

- 使用 `MetaVirome run qc-assembly -r` 時，所有樣本組裝完成後會自動執行 MetaQUAST。加上 `--no-metaquast` 可略過評估。若已有 FASTA 檔案，可直接用 `-i` 評估。
- 在 `00_qc_assembly/metaquast/` 查看無參考基因組的 HTML 和 TSV 報告。既有的 `Virome-qc_assembly` 環境已包含 MetaQUAST。
- 新增[繁體中文說明文件](README.zh-TW.md)。

## v0.1.1 — 更新 vConTACT3（2026 年 12 月 28 日）

整合分類改用 [vConTACT3 3.1.6](environments/Virome-vConTACT3.yml) 和 [v230 參考資料庫](https://doi.org/10.5281/zenodo.15598380)，兩者均納入預設安裝範圍。

MetaVirome 會保留原始的 `final_assignments.csv` 供查閱。整合分類僅採用名稱明確且對應關係唯一的輸入 vOTU 預測結果。

### 重新分析 v0.1.0 的結果

可沿用原有的 `vOTUs.fasta`。若缺少環境或資料庫，請參閱 [vConTACT3 安裝指南](docs/INSTALL.zh-TW.md#vcontact3)。請將分類結果寫入新目錄，以保留原始結果。`--resume` 要求設定與原本相同，而 v0.1.1 已變更整合分類設定。

## v0.1.0 — 初期開發預覽版（2026 年 12 月 25 日）

MetaVirome 開始公開開發，提供命令列工作流程及可獨立執行的分析模組。

- 初始安裝包含預設流程所需的 Conda 環境、資料庫準備及資源檢查。
- 中英文指南說明安裝方式、指令用法與預期輸出。
