# 專案邏輯、參數與部署核查

[简体中文](PROJECT_AUDIT.md) · **繁體中文** · [專案首頁](../README.zh-TW.md)

首次核查日期：2026-10-19；最近復核日期：2026-10-20。核查物件為目前原始碼、命令列、環境定義、資料庫安裝器及教程。
這是框架級程式碼核查與離線回歸驗證，不代表已經完成 Linux 全新部署或真實樣本分析。
安裝步驟仍統一見[完整安裝說明](INSTALL.zh-TW.md)，此處不重複建立另一套安裝教程。

## 主流程實際相依性

`main-run` 輸入已組裝 contigs 和雙端 reads，預設不執行 `qc-assembly`。

```text
Assembled contigs
  -> shared length filtering and virus identification
  -> initial CheckV and evidence/region curation
  -> reads mapped to curated viral contigs
  -> vRhyme binning and viral genome catalog
  -> MMseqs2 clustering and final CheckV
  -> final vOTUs.fasta
  -> taxonomy -> lifestyle -> vOTU mapping -> MetaPop
  -> DRAM-v -> host prediction -> anti-defense prediction
```

主流程按上述順序串行執行。分類、生活型態、最終 mapping、多樣性、AMG、宿主及抗防禦
均以最終 vOTU 為基礎。分箱預設使用去冗餘前的 curated contigs 及其專用 BAM；這些 BAM
不能替代最終 vOTU mapping 的 BAM。`02_votus_cluster/` 分別在分箱前執行 curate、分箱後
執行 cluster，因此輸出目錄編號不是時間順序。

## 各子指令參數與資源約定

完整英文選項、範圍和說明以 `MetaVirome run <子命令> --help` 為準；下面核對關鍵預設值，
不是全部參數清單。主流程的固定 profile 不會自動繼承使用者在獨立子指令中修改的參數。

| 子指令 | 核心預設邏輯或參數 | 環境與資料庫 |
|---|---|---|
| `qc-assembly` | fastp 品質控制，預設 MEGAHIT，可選 metaSPAdes，預設執行 MetaQUAST 組裝評估；獨立執行 | `Virome-qc_assembly`；無資料庫 |
| `virus-identification` | `-m all` 表示至少 2/3 支援；`int` 為 3/3、`un` 為 1/3；統一 `-l 5000`，最低 1000 | `Virome-VIBRANT`、`Virome-VirSorter2`、`Virome-geNomad` 按方法選擇；對應 `VIBRANT_db`、`VirSorter2_db`、`geNomad_db` |
| `votus-cluster` | CheckV 過濾後 MMseqs2；預設 identity 0.95、coverage 0.85；代表序列再次 CheckV | `Virome-CheckV`、`Virome-MMseqs2`；`checkv_db` |
| `votus-tax-classification` | 預設 integrated，可選 genomad；vConTACT3 採用 v230 參考庫 | integrated 使用 `Virome-Tax`、`Virome-vConTACT3`、`Virome-geNomad`；`Tax_db`、`vConTACT3_db`、`geNomad_db` |
| `votus-lifestyle-prediction` | 預設 DeePhage，可選 PhaTYP；四個 DeePhage 模型隨原始碼提供 | `Virome-DeePhage` 或 `Virome-PhaBOX2`；後者使用 `phabox2_db` |
| `votus-mapping` | Bowtie2、SAMtools、CoverM；豐度指標預設 `rpkm,tpm` | `Virome-mapping`；無資料庫 |
| `virus-binning` | 預設 contigs 模式；最短 scaffold 預設且最低 2000；未提供 BAM/coverage 時可由 reads 建 BAM | `Virome-vRhyme`；自動 mapping 另需 `Virome-mapping` |
| `votus-diversity` | MetaPop；重複使用與輸入 FASTA 一致的 BAM；full/macro 需要歸一化來源；`-r` 不負責產生 BAM | `Virome-MetaPop`；無資料庫 |
| `votus-AMG` | 針對最終 vOTU 準備 VirSorter2 DRAM-v 配套輸入，再 annotate/distill；可提供已準備輸入對 | `Virome-DRAM-v`、`dram_db`；自動準備另需 `Virome-VirSorter2`、`VirSorter2_db` |
| `votus-host-prediction` | 預設 iPHoP，可選 phabox2；提供 MAG 時自動進入增強模式 | iPHoP：`Virome-iPHoP`、`iPHoP_db`；PhaBOX：`Virome-CHERRY`、`cherry_db`；自動 MAG 處理另需 `Virome-GTDB-Tk`、`GTDB_R232_db` |
| `votus-anti-defense` | DefenseFinder 的 AntiDefenseFinder 模型；保留獨立 vOTU replicon | `Virome-AntiDefenseFinder`、`antidefense-finder_db` |

所有獨立子指令的 `-o` 預設指定結果根目錄，自動添加編號模組目錄；已經指定標準模組目錄
則不重複嵌套。舊版帶執行記錄的自定義模組目錄仍按原配置讀取，詳見[輸出與復原規則](OUTPUTS_AND_EMPTY_RESULTS.zh-TW.md)。
`-d/-c` 指定資料庫根目錄和所有環境的上級目錄，不是某一個工具的子目錄。

## 首輪修正

1. 統一各模組 `--force` 的清理前保護：先檢查全部目標，再允許刪除，覆蓋原始輸入、
   可選輸入、reads/BAM、MAG、資料庫和環境。補齊 AMG 與 iPHoP 的缺失保護，並在
   PhaBOX 自動 GTDB 清理之前保護原始 MAG。遇到符號連結清理目標拒絕繼續。
2. 主流程重複執行先檢查舊記錄；拒絕執行、設定不一致的 `--resume` 或同目錄預覽時，
   不再先覆蓋舊計畫和執行記錄。獨立 QC 結果仍可與主流程共用結果根目錄。
3. 資料庫 `--check-only` 與安裝後的最終驗證會檢查已有安裝狀態；failed/running/損壞
   的記錄不會僅因關鍵檔案存在而透過。無狀態的外部匯入庫仍只能獲得結構級驗證。
4. 環境安裝器補充根目錄檢查、核心環境與其專用指令入口檢查，以及重複使用環境的 YAML
   基線驗證記錄。環境版本/build 約束保持不變，GTDB-Tk 仍使用使用者指定的 2.7.2。
5. 分類模組從 vConTACT3 的 `final_assignments.csv` 讀取查詢記錄的預測列，保留原始結果供復核。
6. 修正分群、分類和生活型態教程的舊 `-o` 說明，清除已接入模組仍“待實現”的描述；
   常用教程及 CLI 範例統一採用 `/path/to/`。程式碼註解、幫助與日誌保持英文，教程保持中文。
7. 修正過時的測試：reads 已支援 `.fq`、幫助自動換行、重複使用測試目錄的 fixture。
   新增清理保護、舊記錄保護、主流程續跑、安裝狀態與所有公開幫助的回歸用例。

## 2026-10-20 復核與新增修正

- PhaBOX2 宿主預測補齊資料庫/環境來源指紋、MAG 內容指紋和結果 TSV/JSON 指紋。
  多次接續執行不再重建並丟失原完成記錄；無舊指紋或結果變化時明確拒絕重複使用。
- 主流程在第一步前重複使用安裝器的資料庫結構和狀態檢查，選取整個預設流程需要的資源；
  空目錄、缺失索引、無效 DRAM 設定及 failed/running 安裝狀態不會當作已就緒。
- 核查 CRISPR 資料庫索引是否齊全且非空，不再以單個 `.n*` 檔案推斷完整 BLAST 資料庫。
- 工具環境啟動檢查從部分環境擴展到全部 18 個工具環境，共 27 個不同封裝指令碼。
  推薦 `set_up_env` 入口也會驗證核心包內四個 DeePhage 模型，而非只在一體化安裝入口驗證。
- AMG 接受現成 DRAM-v 輸入時拒絕同時顯式設定不再生效的 VirSorter2 準備參數。
- 重複 reads 檔案會回報錯誤，避免同一資料自動改名後重複計數；API 樣本 ID 也統一檢查大小寫唯一性。
- 通用步驟續跑拒絕非物件或缺少實際產物的完成記錄；執行後無法讀取或計算指紋的輸出記為失敗。
- 預設分析方法、科學閾值、19 個環境的版本約束及資料庫來源未變；未重新加入凍結資料庫匯入教程。

## 安裝核對結論與發布邊界

- 全功能範圍為 19 個環境（核心 1 個、工具 18 個）；預設 main-run 範圍為 15 個，
  加 MAG 為 16 個。環境和資料庫根目錄可獨立自定義；具體指令及容量預算見安裝說明。
- GTDB-Tk 2.7.2 與 R232 的版本範圍符合[GTDB-Tk 官方相容表](https://ecogenomics.github.io/GTDBTk/installing/index.html)。
  iPHoP 固定 June 2025 資料源及驗證值未變，不靜默切換為 latest。
- iPHoP June 2025 自身參考基於 R226；自定義 MAG 目前使用使用者指定的 R232 建樹。
  這不是同一參考版本，MAG 增強分支仍需在 Linux 上驗證參考葉節點、分類名稱和 add_to_db
  的實際相容情況。不能僅由兩種資料庫分別透過檔案檢查推斷端到端相容。
  參考[iPHoP 資料版本與 MAG 增強說明](https://github.com/simroux/iphop)。
- 目前 vOTU 是 MMseqs2 核苷酸相似分群的代表序列；對拼接 vMAG 應保留其 scaffold 成員表，
  不把本流程的序列 identity/coverage 閾值自動表述為經過全基因組 ANI 驗證的物種界限。
- 結構檢查不是資料庫全內容驗證，也不是外部工具功能測試。保留環境匯出、來源記錄和日誌；
  不應宣稱“所有工具最新版已相容”或“新伺服器保證一次安裝成功”。

最近一次完整離線回歸：383 項透過，2 項 Linux 專用集成測試跳過；27 個封裝指令碼的
`--help` 啟動檢查通過；105 個 Python 檔案和 4 個 Shell 指令碼透過語法檢查，21 份文件的本地
連結檢查通過。公開指令的 `-h/--help` 英文檢查包含在測試中。未建立真實 Conda 生信環境、
未下載大型資料庫、未執行真實生信分析。正式發布前仍需在乾淨 Linux 目錄完成安裝、
小型資料主流程、全部可選方法、零命中及斷點復原的實測。
