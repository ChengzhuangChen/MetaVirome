<h1 align="center">
  <a name="metavirome"></a>
  <img src="docs/assets/metavirome-wordmark.svg" alt="MetaVirome" width="480">
</h1>

<p align="center">
  <a href="CHANGELOG.zh-TW.md"><img src="https://img.shields.io/badge/version-v0.1.2-147D77" alt="MetaVirome v0.1.2"></a>
  <a href="docs/INSTALL.zh-TW.md"><img src="https://img.shields.io/badge/Linux-x86__64-42668B" alt="Linux x86_64"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-696390" alt="MIT 授權"></a>
  <a href="https://github.com/ChengzhuangChen/MetaVirome/actions/workflows/ci.yml"><img src="https://github.com/ChengzhuangChen/MetaVirome/actions/workflows/ci.yml/badge.svg?branch=master" alt="打包與命令列檢查"></a>
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.zh-CN.md">简体中文</a> · <strong>繁體中文</strong>
</p>

<p align="center">
  <strong>Chengzhuang Chen</strong> · School of Engineering, Westlake University<br>
  <a href="mailto:chengzhuangchen@gmail.com">chengzhuangchen@gmail.com</a> · Dec 2026
</p>

MetaVirome 是適用於 Linux x86_64 的模組化病毒體分析工具。主流程以組裝序列和雙端 reads 為輸入，建置病毒操作分類單元（vOTU）目錄，彙整品質、豐度、分類、多樣性和功能預測結果。11 個模組也可獨立執行。

| 🚀 快速上手 | 🧬 分析流程 | 📚 文件與支援 |
| :--- | :--- | :--- |
| [快速安裝](#安裝) | [工作流程圖](#分析流程) | [更新說明](#更新說明) |
| [完整安裝指南](docs/INSTALL.zh-TW.md) | [指令與功能](#指令與功能) | [常見問題](#常見問題) |
| [首次執行](#首次執行) | [參數與檢查](#參數與檢查) | [引用與授權](#引用與授權) |
| [獨立模組範例](#獨立模組範例) | [結果速查](#結果速查) | [致謝](#致謝) · [聯絡作者](#聯絡作者) · [專案資訊](#專案資訊) |

> [!NOTE]
> **開發預覽版。** 全新 Linux 部署和端到端分析仍待驗證。安裝前請先核對[儲存空間需求](docs/INSTALL.zh-TW.md#空間和時間估算)。

<a name="更新說明"></a>

## 🏷️ 更新說明

| 版本 | 日期 | 更新內容 |
|---|---|---|
| **v0.1.2** | 2026-12-29 | `qc-assembly` 新增 **MetaQUAST**，預設在組裝完成後自動評估，也可直接讀取已有 contigs。新增繁體中文說明文件。 |
| **v0.1.1** | 2026-12-28 | 整合分類現採用 **vConTACT3 3.1.6** 和 **v230** 參考資料庫，預設安裝流程已包含兩者。 |
| **v0.1.0** | 2026-12-25 | 初始開發階段，提供主流程、獨立分析模組和中英文安裝指南。 |

[完整更新日誌](CHANGELOG.zh-TW.md)

<a name="分析流程"></a>

## 🧬 分析流程

![MetaVirome workflow](docs/assets/metavirome-workflow.svg)

圖中分支表示資料相依關係，`main-run` 按順序執行。品質控制與組裝為獨立可選步驟。

🖼️ [高清 PNG](docs/assets/metavirome-workflow.png) ·
[可編輯 SVG](docs/assets/metavirome-workflow.svg) ·
[圖形檔案說明](docs/VISUALS.zh-TW.md)

<a name="安裝"></a>

## 📦 安裝

[![繁體中文安裝指南](https://img.shields.io/badge/INSTALL.zh--TW.md-147D77)](docs/INSTALL.zh-TW.md)
[![英文安裝指南](https://img.shields.io/badge/INSTALL.md-42668B)](docs/INSTALL.md)

先選擇功能範圍。預設主流程使用已組裝的 contigs 和雙端 reads，共 15 個環境。需要額外的 MAG 支援時，安裝時加 `--with-mags`。需要獨立執行品質控制與組裝或全部可選方法時，安裝時加 `--profile all`，共 19 個環境。完整安裝建議預留 100–150 GB 軟體空間和至少 1 TB 資料庫空間，實際用量待 Linux 實測。

[空間和時間估算](docs/INSTALL.zh-TW.md#空間和時間估算) · [故障復原](docs/INSTALL.zh-TW.md#故障復原)

### 1. 檢查安裝位置

在 Linux x86_64 伺服器上載入 Conda，進入空間足夠且可寫入的目錄。已有原始碼時，進入 MetaVirome 專案根目錄並略過前兩行。請在同一個 Bash 終端機完成以下步驟。

預設將 `MetaVirome-install/` 放在原始碼目錄旁。若要改用其他磁碟，請在預檢前將 `PREFIX` 改成目標目錄的絕對路徑。預檢不會建立安裝目錄或下載檔案。

```bash
git clone https://github.com/ChengzhuangChen/MetaVirome.git
cd MetaVirome
PREFIX="$(dirname "$PWD")/MetaVirome-install"
bash install.sh --prefix "$PREFIX" --stage preflight
```

看到 `DEPLOYMENT_STATUS=PREFLIGHT_OK` 後，請再確認個人配額。預設安裝包含約 **299 GB** 的 iPHoP 下載。

**只想先試用指令？** [僅安裝核心環境](docs/INSTALL.zh-TW.md#try-core)，即可預覽下載清單。軟體和資料庫分開存放時，請改用[分步安裝](docs/INSTALL.zh-TW.md#step-1取得原始碼並設定路徑)。

### 2. 依需求安裝

使用預設主流程時，直接執行下方指令。若需要包含 `qc-assembly` 的所有模組，在指令末尾加上 `--profile all`。若只需在預設主流程增加自訂 MAG 支援，加上 `--with-mags`。

```bash
bash install.sh --prefix "$PREFIX"
```

### 3. 啟用並確認版本

安裝成功並顯示 `DEPLOYMENT_STATUS=VALIDATED` 後，再執行以下指令。

```bash
source "$PREFIX/activate_metavirome.sh" && MetaVirome --version
```

應顯示 `0.1.2`。請儲存安裝結束時顯示的完整 `source` 指令。下次登入只需載入 Conda，再執行該指令，無須重新安裝。

<a name="首次執行"></a>

## 🚀 首次執行

🧪 [試用範例資料](examples/README.zh-TW.md)。5 個雙端定序樣本和 3 條模擬 contigs 共約 433 KiB，適合檢查檔案配對和預覽執行計畫。隨機序列不能作為病毒檢出的陽性對照。

主流程需要一個已組裝的 `.fa` 或 `.fasta` 檔案，以及一個包含雙端 reads 的目錄。若只有原始 reads，先閱讀[獨立品質控制和組裝說明](MetaVirome/qc_assembly/README.zh-TW.md)。若已有 vOTU 代表序列，可直接選擇獨立模組。

程式只掃描 reads 目錄第一層，支援 `.fastq`、`.fq` 和對應的 gzip 壓縮檔案。[examples/reads](examples/reads) 目錄包含 `Demo01` 至 `Demo05` 共 5 個樣本。每個樣本應有唯一的一對非空檔案，例如 `Demo01_R1.fastq.gz` 和 `Demo01_R2.fastq.gz`。程式也支援 `_R1_001` 與 `_R2_001`、`.1` 與 `.2`。

```bash
ASSEMBLY="/path/to/contigs.fasta"
READS="/path/to/clean_reads"
OUT="/path/to/results"
MetaVirome main-run -i "$ASSEMBLY" -r "$READS" -o "$OUT" --plan-only
MetaVirome main-run -i "$ASSEMBLY" -r "$READS" -o "$OUT" --check-only
```

先核對 `$OUT/MetaVirome_plan.json` 中的模組和目錄，再查看資源檢查結果。以上兩個指令都不啟動分析。確認無誤後，按作業實際分配的 CPU 數量設定執行緒。

```bash
MetaVirome main-run -i "$ASSEMBLY" -r "$READS" -o "$OUT" -t 8
```

### 獨立模組範例

若只想對已有 vOTU 目錄重新計算豐度，可先預覽獨立任務。範例使用新的輸出根目錄，以保留原結果。

```bash
MetaVirome run votus-mapping --help
MetaVirome run votus-mapping -i "$OUT/02_votus_cluster/vOTUs.fasta" -r "$READS" -o "${OUT}_mapping" --dry-run
```

去掉 `--dry-run` 後才會執行。程式會在新目錄下自動建立 `05_votu_mapping/`。

### 用 MetaQUAST 評估組裝結果

`qc-assembly` 是獨立指令。已安裝 `--profile all` 的使用者可以直接執行。若只安裝了預設環境，請在啟用 MetaVirome 並設定環境路徑後，從專案根目錄補裝這個環境。

```bash
bash environments/install_environments.sh "$METAVIROME_CONDA_ENV_DIR" Virome-qc_assembly --skip-existing
```

已有 FASTA 時用 `-i` 跳過品質控制和組裝。用 `-r` 從雙端 reads 開始時，所有樣本組裝完成後會自動執行 MetaQUAST。若只需要品質控制與組裝，加上 `--no-metaquast`。以下指令二選一。

```bash
MetaVirome run qc-assembly -i examples/contigs.fasta -o assessment
MetaVirome run qc-assembly -r examples/reads -o assembly
```

在輸出根目錄下開啟 `00_qc_assembly/metaquast/report.html`，或用 `report.tsv` 比較每個組裝檔案的總長度、N50 和 contig 數量。評估不搜尋或下載參考基因組。`--metaquast-min-contig` 預設值為 500 bp，只影響統計，不修改原始 FASTA。

<a name="參數與檢查"></a>

## 🎛️ 參數與檢查

| 參數或指令 | 用途 |
|---|---|
| `-i`、`-r`、`-o` | 依次指定組裝檔案、配對 reads 和本次結果根目錄 |
| `-c`、`-d` | 指定環境上級目錄和資料庫根目錄，可由環境變數提供 |
| `-t`、`-l` | 預設 8 執行緒，鑑定輸入長度下限預設 5,000 bp。下游模組各有閾值 |
| `--methods all` | 預設至少兩種鑑定工具支援。`int` 要求三者一致，`un` 取聯集。與安裝選項 `--profile all` 含義不同 |
| `--checkv-provirus-policy` | 預設 `retain`，其他選項為 `trim`、`exclude` |
| `--host-method`、`-p` | 預設 iPHoP。可透過 `-p` 指定同批樣本 MAG 目錄的絕對路徑。可選 PhaBOX2 需要完整安裝 |
| `--no-host-predictions` | 跳過宿主預測，不能同時指定 MAG 或替代宿主預測方法 |
| `--plan-only`、`--check-only` | 主指令前者寫計畫，後者核查資源且不寫執行記錄。兩者均不能替代真實樣本測試 |
| `set_up_env --check-only`、`download --check-only` | 分別檢查工具環境和資料庫。已安裝完整範圍時兩個指令都加 `--profile all` |

<a name="結果速查"></a>

## 📊 結果速查

先開啟結果根目錄的 `MetaVirome_execution.json`，檢查 `status` 和 `completed_modules`。目錄編號不代表執行順序。

| 關注內容 | 主要結果檔案或目錄 |
|---|---|
| 病毒鑑定 | `01_virus_identification/consensus/final_virus_contigs.fasta` |
| vOTU 代表序列、分群歸屬和品質 | `02_votus_cluster/` 下的 `vOTUs.fasta`、`vOTU_clusters.tsv` 和 `vOTUs_quality_summary.tsv` |
| 分類與生活型態 | `03_taxonomy_classification/vOTU_taxonomy.tsv` 和 `04_lifestyle_prediction/vOTU_lifestyle.tsv` |
| 樣本豐度 | `05_votu_mapping/vOTU_abundance_rpkm_tpm.tsv` |
| 分箱與多樣性 | `06_virus_binning/vRhyme_binning_summary.tsv` 和 `07_votu_diversity/` |
| 候選 AMG | `08_votus_amg/vOTUs_AMGs.tsv` |
| 預設宿主預測 | `09_votus_host_prediction/vOTU_host_predictions.tsv` |
| 抗防禦系統彙整 | `10_votus_anti_defense/02_summary/vOTU_antidefense_summary.tsv` |

分群前的 CheckV 過濾會排除 `Not-determined`，分群後則重新評估代表序列品質。分箱前的比對使用病毒 contig，最終豐度和多樣性分析使用 vOTU 代表序列。兩批 BAM 的參考序列不同，不能直接混用。

<a name="常見問題"></a>

## 🔧 常見問題

- **找不到指令**。檢查核心環境是否已啟用，並用 `command -v MetaVirome` 核對實際路徑。
- **安裝中斷**。保留日誌和下載快取，查看首個回報錯誤，修正原因後按原安裝範圍重試。
- **已有執行記錄**。同一設定下使用 `--resume`。更換輸入或參數時使用新目錄。`--force` 會清理受管理的結果。
- **手動中斷**。執行中按 Ctrl+C 後，執行記錄會標記為 `failed`，錯誤類型為 `KeyboardInterrupt`。重新執行前，先查看 `MetaVirome_execution.json` 中的 `completed_modules` 和 `pending_modules`。
- **沒有下游表格**。若狀態為 `completed-no-viruses`，查看 `stop_stage`、`reason` 和 `skipped_modules`。若狀態為 `failed`，先檢查 `error` 和模組日誌，不能據此認定沒有病毒。

<a name="指令與功能"></a>

## 💻 指令與功能

📖 [各模組詳細使用說明](MetaVirome/README.zh-TW.md)

```text
MetaVirome
├── set_up_env
├── download
├── main-run
└── run
    ├── qc-assembly
    ├── virus-identification
    ├── votus-cluster
    ├── votus-tax-classification
    ├── votus-lifestyle-prediction
    ├── votus-mapping
    ├── virus-binning
    ├── votus-diversity
    ├── votus-AMG
    ├── votus-anti-defense
    └── votus-host-prediction
```

目前已經建立指令層、主流程計畫和十個預設模組串行執行、獨立 Conda 環境執行器、統一資料庫目錄
規則、GTDB-Tk MAG 分類指令碼，以及 VIBRANT、VirSorter2、geNomad 三工具病毒
鑑定、1-of-3 聯集、2-of-3 共識和 3-of-3 交集模組。病毒鑑定支援安全的
`--resume`/`--force` 輸出目錄策略。vOTU 分群模組已實現 CheckV 過濾、MMseqs2
分群、標準 `vOTUs.fasta` 發布和代表序列 CheckV 品質評估。分類學模組支援
MetaVirome 多證據整合和 geNomad 獨立模式；生活型態模組支援純 Python DeePhage
和 PhaBOX2/PhaTYP，主流程預設使用 DeePhage。`votus-host-prediction` 預設使用
iPHoP，並自動解析 `Virome-iPHoP` 環境和 `iPHoP_db`；提供 MAG 後依次執行
GTDB-Tk `de_novo_wf`、`iphop add_to_db` 和 `iphop predict`。使用者也可選擇
`--method phabox2`，此時自動呼叫 `Virome-CHERRY` 環境和 `cherry_db`。
vOTU mapping 模組已實現 Bowtie2/SAMtools BAM 產生、flagstat 統計、並行樣本調度及
CoverM RPKM/TPM 豐度表，並統一使用 `Virome-mapping` 環境。主流程先將 CheckV curated 病毒
contig 專門回比並交給 `Virome-vRhyme`，再將 vMAG 與未分箱病毒合併後建置最終 vOTU。
vOTU 多樣性模組會安全重複使用 mapping BAM，呼叫 MetaPop 完成微多樣性、宏多樣性和
視覺化；vOTU AMG 模組透過 VirSorter2 `--prep-for-dramv` 和 DRAM-v annotate/distill
產生標準 AMG 結果。主流程預設執行 iPHoP 宿主預測，並在最後執行 AntiDefenseFinder
vOTU 抗防禦系統鑑定。獨立 `qc-assembly` 模組已實現 fastp 品質控制以及 MEGAHIT（預設）或
metaSPAdes 逐樣本組裝，預設使用 MetaQUAST 評估組裝結果。所有已完成模組的
安全續跑會同時核對輸入、參數、資料庫目錄清單、Conda 包記錄、內建模型和步驟輸出指紋；
有效的零病毒結果會明確記錄為 `completed-no-viruses` 並跳過後續分析，不會再以
下游“輸入為空”的方式回報錯誤。

`votus-anti-defense` 模組以核酸 `vOTUs.fasta` 呼叫 AntiDefenseFinder，保持不同
vOTU 為獨立 replicon，並將系統、基因與 HMM 命中重新對應到原始 vOTU ID。該模組既可
獨立執行，也作為 `main-run` 的預設最終步驟寫入 `10_votus_anti_defense/`。

- [輸出目錄、零結果與舊結果復原](docs/OUTPUTS_AND_EMPTY_RESULTS.zh-TW.md)
- [完整安裝說明](docs/INSTALL.zh-TW.md) · [Conda 環境](environments/README.zh-TW.md) · [資料庫](databases/README.zh-TW.md)
- [指令總覽](MetaVirome/README.zh-TW.md) · [範例資料](examples/README.zh-TW.md) · [更新紀錄](CHANGELOG.zh-TW.md)
- [參與開發](CONTRIBUTING.zh-TW.md) · [第三方元件](THIRD_PARTY_NOTICES.zh-TW.md)
- [架構設計](docs/architecture.zh-TW.md)
- [專案邏輯、參數與部署核查](docs/PROJECT_AUDIT.zh-TW.md)
- [品質控制與組裝模組](MetaVirome/qc_assembly/README.zh-TW.md)
- [宿主預測模組](MetaVirome/host_prediction/README.zh-TW.md)
- [病毒鑑定模組](MetaVirome/virus_identification/README.zh-TW.md)
- [vOTU 分群模組](MetaVirome/votus_cluster/README.zh-TW.md)
- [vOTU 分類學模組](MetaVirome/taxonomy_classification/README.zh-TW.md)
- [生活型態預測模組](MetaVirome/lifestyle_prediction/README.zh-TW.md)
- [vOTU 回比與豐度模組](MetaVirome/votus_mapping/README.zh-TW.md)
- [病毒分箱模組](MetaVirome/virus_binning/README.zh-TW.md)
- [vOTU 多樣性模組](MetaVirome/votus_diversity/README.zh-TW.md)
- [vOTU AMG 模組](MetaVirome/votus_amg/README.zh-TW.md)
- [vOTU 抗防禦系統模組](MetaVirome/votus_anti_defense/README.zh-TW.md)

<a name="致謝"></a>

## 🤝 致謝

感謝 MetaVirome 所呼叫的軟體開發者和資料庫維護者。

[![軟體原始論文](https://img.shields.io/badge/Software_papers-147D77)](#讀段品質控制與組裝)
[![資料庫來源](https://img.shields.io/badge/Reference_databases-42668B)](docs/INSTALL.zh-TW.md#官方來源與引用)

以下列出主要軟體、可選模組及其底層方法的論文。請按實際使用的工具和版本引用，並記錄資料庫版本與下載日期。使用 PhaBOX2 時，請同時引用所用模組的論文，生活型態預測對應 PhaTYP，宿主預測對應 CHERRY。

### 讀段品質控制與組裝

- **fastp** — Chen S et al. (2018). fastp: an ultra-fast all-in-one FASTQ preprocessor. *Bioinformatics* **34**, i884–i890. [DOI](https://doi.org/10.1093/bioinformatics/bty560)
- **MEGAHIT** — Li D et al. (2015). MEGAHIT: an ultra-fast single-node solution for large and complex metagenomics assembly via succinct de Bruijn graph. *Bioinformatics* **31**, 1674–1676. [DOI](https://doi.org/10.1093/bioinformatics/btv033)
- **SPAdes** — Bankevich A et al. (2012). SPAdes: a new genome assembly algorithm and its applications to single-cell sequencing. *Journal of Computational Biology* **19**, 455–477. [DOI](https://doi.org/10.1089/cmb.2012.0021)
- **metaSPAdes** — Nurk S et al. (2017). metaSPAdes: a new versatile metagenomic assembler. *Genome Research* **27**, 824–834. [DOI](https://doi.org/10.1101/gr.213959.116)
- **MetaQUAST** — Mikheenko A, Saveliev V, Gurevich A. (2016). MetaQUAST: evaluation of metagenome assemblies. *Bioinformatics* **32**, 1088–1090. [DOI](https://doi.org/10.1093/bioinformatics/btv697)

### 病毒識別、品質評估與分群

- **VIBRANT** — Kieft K, Zhou Z, Anantharaman K (2020). VIBRANT: automated recovery, annotation and curation of microbial viruses, and evaluation of viral community function from genomic sequences. *Microbiome* **8**, 90. [DOI](https://doi.org/10.1186/s40168-020-00867-0)
- **VirSorter2** — Guo J et al. (2021). VirSorter2: a multi-classifier, expert-guided approach to detect diverse DNA and RNA viruses. *Microbiome* **9**, 37. [DOI](https://doi.org/10.1186/s40168-020-00990-y)
- **geNomad** — Camargo AP et al. (2024). Identification of mobile genetic elements with geNomad. *Nature Biotechnology* **42**, 1303–1312. [DOI](https://doi.org/10.1038/s41587-023-01953-y)
- **CheckV** — Nayfach S et al. (2021). CheckV assesses the quality and completeness of metagenome-assembled viral genomes. *Nature Biotechnology* **39**, 578–585. [DOI](https://doi.org/10.1038/s41587-020-00774-7)
- **vRhyme** — Kieft K et al. (2022). vRhyme enables binning of viral genomes from metagenomes. *Nucleic Acids Research* **50**, e83. [DOI](https://doi.org/10.1093/nar/gkac341)
- **MMseqs2** — Steinegger M, Söding J (2017). MMseqs2 enables sensitive protein sequence searching for the analysis of massive data sets. *Nature Biotechnology* **35**, 1026–1028. [DOI](https://doi.org/10.1038/nbt.3988)

### 讀段比對與豐度

- **Bowtie 2** — Langmead B, Salzberg SL (2012). Fast gapped-read alignment with Bowtie 2. *Nature Methods* **9**, 357–359. [DOI](https://doi.org/10.1038/nmeth.1923)
- **SAMtools** — Li H et al. (2009). The Sequence Alignment/Map format and SAMtools. *Bioinformatics* **25**, 2078–2079. [DOI](https://doi.org/10.1093/bioinformatics/btp352)
- **SAMtools update** — Danecek P et al. (2021). Twelve years of SAMtools and BCFtools. *GigaScience* **10**, giab008. [DOI](https://doi.org/10.1093/gigascience/giab008)
- **CoverM** — Aroney STN et al. (2025). CoverM: read alignment statistics for metagenomics. *Bioinformatics* **41**, btaf147. [DOI](https://doi.org/10.1093/bioinformatics/btaf147)

### 序列檢索與分類

- **DIAMOND** — Buchfink B, Xie C, Huson DH (2015). Fast and sensitive protein alignment using DIAMOND. *Nature Methods* **12**, 59–60. [DOI](https://doi.org/10.1038/nmeth.3176)
- **DIAMOND v2** — Buchfink B, Reuter K, Drost HG (2021). Sensitive protein alignments at tree-of-life scale using DIAMOND. *Nature Methods* **18**, 366–368. [DOI](https://doi.org/10.1038/s41592-021-01101-x)
- **BLAST+** — Camacho C et al. (2009). BLAST+: architecture and applications. *BMC Bioinformatics* **10**, 421. [DOI](https://doi.org/10.1186/1471-2105-10-421)
- **HMMER3** — Eddy SR (2011). Accelerated Profile HMM Searches. *PLOS Computational Biology* **7**, e1002195. [DOI](https://doi.org/10.1371/journal.pcbi.1002195)
- **vConTACT3** — Bolduc B et al. (2025). Machine learning enables scalable and systematic hierarchical virus taxonomy. *Nature Biotechnology*. [DOI](https://doi.org/10.1038/s41587-025-02946-9) · [Database v230](https://doi.org/10.5281/zenodo.15598380)

### 生活型態與宿主預測

- **DeePhage** — Wu S et al. (2021). DeePhage: distinguishing virulent and temperate phage-derived sequences in metavirome data with a deep learning approach. *GigaScience* **10**, giab056. [DOI](https://doi.org/10.1093/gigascience/giab056)
- **PhaBOX2** — Shang J et al. (2026). PhaBOX2: an enhanced web server for discovering and analyzing viral contigs in metagenomic data. *Nucleic Acids Research* **54**, W169–W176. [DOI](https://doi.org/10.1093/nar/gkag382)
- **PhaTYP** — Shang J, Tang X, Sun Y (2023). PhaTYP: predicting the lifestyle for bacteriophages using BERT. *Briefings in Bioinformatics* **24**, bbac487. [DOI](https://doi.org/10.1093/bib/bbac487)
- **CHERRY** — Shang J, Sun Y (2022). CHERRY: a Computational metHod for accuratE pRediction of virus–pRokarYotic interactions using a graph encoder–decoder model. *Briefings in Bioinformatics* **23**, bbac182. [DOI](https://doi.org/10.1093/bib/bbac182)
- **iPHoP** — Roux S et al. (2023). iPHoP: An integrated machine learning framework to maximize host prediction for metagenome-derived viruses of archaea and bacteria. *PLOS Biology* **21**, e3002083. [DOI](https://doi.org/10.1371/journal.pbio.3002083)
- **GTDB-Tk** — Chaumeil PA et al. (2020). GTDB-Tk: a toolkit to classify genomes with the Genome Taxonomy Database. *Bioinformatics* **36**, 1925–1927. [DOI](https://doi.org/10.1093/bioinformatics/btz848)
- **GTDB-Tk v2** — Chaumeil PA et al. (2022). GTDB-Tk v2: memory friendly classification with the genome taxonomy database. *Bioinformatics* **38**, 5315–5316. [DOI](https://doi.org/10.1093/bioinformatics/btac672)

### 群體多樣性與功能註解

- **MetaPop** — Gregory AC et al. (2022). MetaPop: a pipeline for macro- and microdiversity analyses and visualization of microbial and viral metagenome-derived populations. *Microbiome* **10**, 49. [DOI](https://doi.org/10.1186/s40168-022-01231-0)
- **DRAM-v** — Shaffer M et al. (2020). DRAM for distilling microbial metabolism to automate the curation of microbiome function. *Nucleic Acids Research* **48**, 8883–8900. [DOI](https://doi.org/10.1093/nar/gkaa621)
- **DefenseFinder** — Tesson F et al. (2022). Systematic and quantitative view of the antiviral arsenal of prokaryotes. *Nature Communications* **13**, 2561. [DOI](https://doi.org/10.1038/s41467-022-30269-9)
- **AntiDefenseFinder** — Tesson F et al. (2025). Exploring the diversity of anti-defense systems across prokaryotes, phages and mobile genetic elements. *Nucleic Acids Research* **53**, gkae1171. [DOI](https://doi.org/10.1093/nar/gkae1171)

<a name="引用與授權"></a>

## 📑 引用與授權

> Chen, C. (2026). *MetaVirome* (version 0.1.2) [Computer software]. Westlake University. [GitHub](https://github.com/ChengzhuangChen/MetaVirome).

[![引用檔案](https://img.shields.io/badge/CITATION.cff-696390)](CITATION.cff)

原創程式碼使用 [MIT](LICENSE)，第三方程式碼與權重見[第三方聲明](THIRD_PARTY_NOTICES.zh-TW.md)。

<a name="聯絡作者"></a>

## 📬 聯絡作者

**Chengzhuang Chen** · 西湖大學工學院 · [chengzhuangchen@gmail.com](mailto:chengzhuangchen@gmail.com)

[![提交 GitHub 問題](https://img.shields.io/badge/Open_a_GitHub_issue-42668B)](https://github.com/ChengzhuangChen/MetaVirome/issues/new/choose)

回饋安裝問題或異常結果時，請附上軟體版本、作業系統、安裝方案、脫敏後的指令和首條回報錯誤。請勿上傳私有樣本或登入憑據。

<a name="專案資訊"></a>

## 📋 專案資訊

[![更新日誌](https://img.shields.io/badge/Changelog-147D77)](CHANGELOG.zh-TW.md)
[![貢獻指南](https://img.shields.io/badge/Contributing-42668B)](CONTRIBUTING.zh-TW.md)
[![MIT 授權](https://img.shields.io/badge/MIT_license-696390)](LICENSE)

<p align="right"><a href="#metavirome">↑ 返回頂部</a></p>
