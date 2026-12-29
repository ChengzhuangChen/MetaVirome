# MetaVirome — 病毒體分析工具

[简体中文](README.md) · **繁體中文** · [專案首頁](../README.zh-TW.md)

## 支援平台

MetaVirome 面向 64 位 Linux 伺服器和工作站開發。安裝說明、外部生物資訊學工具及指令範例均以 Linux 環境為準。

## 安裝

全部步驟統一見 [MetaVirome 完整安裝說明](../docs/INSTALL.zh-TW.md)。教程包含 Linux 安裝前準備、
自定義環境和資料庫路徑、四步安裝、完整清單、容量與耗時、安裝檢查、Slurm 和故障復原。
首次安裝按 Step 1–4 順序執行即可；其他方式和排錯內容也在同一份文件中。

安裝後可透過以下任一方式呼叫：

```bash
# 方式 1: 使用 console_scripts 入口 (pip install 後自動可用)
MetaVirome --help

# 方式 2: python -m (無需 pip install, 只需 PYTHONPATH)
PYTHONPATH=. python -m MetaVirome.cli --help

# 方式 3: 透過工作區根目錄指令碼
python run_meta.py --help
```

## 指令結構

所有獨立子指令的 `-o` 預設是結果根目錄，自動添加各自的編號模組目錄；已指定標準模組目錄則直接使用。
已有執行記錄的舊版目錄保留原配置。有效的零病毒結果會正常結束並記錄跳過步驟，
詳見[輸出目錄、零結果與舊結果復原](../docs/OUTPUTS_AND_EMPTY_RESULTS.zh-TW.md)。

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

`main-run` 是預設完整分析流程入口，輸入已經組裝好的 contigs，因此預設不執行
`qc-assembly`。目前主流程串聯十個預設分析模組，`run` 下的十一個模組可單獨呼叫。
模組按相依順序串聯執行，編號輸出目錄不代表執行順序。`virus-identification` 已實現
三工具呼叫、1-of-3 聯集、2-of-3 共識與 3-of-3 交集；`votus-cluster` 已實現
CheckV 過濾、MMseqs2 分群和 vOTU 代表序列 CheckV 品質評估；
`votus-tax-classification` 已實現 MetaVirome 多證據整合模式和 geNomad 獨立模式。
`votus-lifestyle-prediction` 已實現 DeePhage 和 PhaTYP 雙方法，主流程預設 DeePhage。
`votus-mapping` 已實現 Bowtie2/SAMtools 回比、並行樣本調度及 CoverM 豐度計算。
`virus-binning` 已實現 curated contig/vOTU 雙模式、BAM reference 一致性檢查、vRhyme
分箱，以及 vMAG 與未分箱病毒基因組目錄發布。獨立分箱未提供 BAM/coverage 時可從
reads 自動產生專用 BAM；`votus` 模式可安全重複使用 `05_votu_mapping/bam`。
`votus-diversity` 會核對 mapping 執行記錄、vOTU FASTA 與 BAM reference；full/macro
模式自動從 `samples.tsv` 復原 reads 並產生 MetaPop 歸一化表，micro/preprocess 模式
無需歸一化。輸入 FASTA 會在專用 reference 目錄中規範化為大寫且每條完整序列占一行，
並驗證規範化前後的 ID 和長度。模組還會捕獲 MetaPop 內部外部工具失敗，並按分析模式
檢查關鍵結果後再發布完成狀態。
`votus-AMG` 會針對最終 vOTU 產生匹配的 VirSorter2 DRAM-v FASTA 和 affi 表，隨後執行
DRAM-v annotate/distill，並行布統一的 `vOTUs_AMGs.tsv`。
`votus-anti-defense` 使用 DefenseFinder 內集成的 AntiDefenseFinder 模型分析最終 vOTU，
保持各 vOTU 為獨立 replicon，並將系統、基因和 HMM 命中對應回原始 vOTU ID。該模組既可
獨立呼叫，也在 `main-run` 中預設讀取最終 vOTU 並寫入 `10_votus_anti_defense/`。
`qc-assembly` 使用 fastp 品質控制，並提供預設 MEGAHIT 與可選 metaSPAdes 兩條逐樣本組裝路線。組裝完成後預設執行 MetaQUAST，加上 `--no-metaquast` 可略過評估，也可用 `-i` 直接評估已有 FASTA。
`votus-host-prediction` 已加入主流程預設步驟並呼叫 iPHoP；提供 MAG 時自動完成 GTDB-Tk de novo 建樹、
自定義 iPHoP 資料庫建置和預測。PhaBOX2/CHERRY 作為 `--method phabox2` 可選方法。
各模組的完整英文參數說明可透過 `MetaVirome run <子命令> --help` 查看。

```bash
MetaVirome --help
MetaVirome main-run --help
MetaVirome run --help
MetaVirome run votus-host-prediction --help
MetaVirome run votus-AMG --help
MetaVirome run votus-anti-defense --help
```

品質控制與組裝模組範例：

```bash
MetaVirome run qc-assembly \
    -r /path/to/raw_reads \
    -o /path/to/00_qc_assembly \
    -c /path/to/MetaVirome_conda_environments \
    -t 20
```

預設使用 MEGAHIT；資源充足並希望使用 metaSPAdes 時增加 `--assembler metaspades`。
兩種組裝器的差異、目錄輸入規則、完整參數和輸出結構見
[qc-assembly README](qc_assembly/README.zh-TW.md)。

病毒鑑定模組範例：

```bash
MetaVirome run virus-identification \
    -i /path/to/contigs.fasta \
    -o /path/to/01_virus_identification \
    -m all \
    -l 5000 \
    -t 20 \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

詳細說明見 [virus-identification README](virus_identification/README.zh-TW.md)。

vOTU 分群模組範例：

```bash
MetaVirome run votus-cluster \
    -i /path/to/01_virus_identification/consensus/final_virus_contigs.fasta \
    -o /path/to/02_votus_cluster \
    -t 20 \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

詳細說明見 [votus-cluster README](votus_cluster/README.zh-TW.md)。

vOTU 分類學註解模組範例：

```bash
MetaVirome run votus-tax-classification \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/03_taxonomy_classification \
    -m integrated \
    -t 20 \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

`integrated` 是主流程預設模式，綜合 RefSeq、marker VOG、vConTACT3 和 geNomad
證據；使用 `-m genomad` 可僅執行 geNomad 分類。詳細說明見
[votus-tax-classification README](taxonomy_classification/README.zh-TW.md)。

病毒生活型態預測模組範例：

```bash
MetaVirome run votus-lifestyle-prediction \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/04_lifestyle_prediction \
    -m deephage \
    -t 8 \
    -c /path/to/MetaVirome_conda_environments
```

DeePhage 的四個模型已經內建在原始碼中，無需另外安裝或指定模型目錄。主流程預設
使用 DeePhage；使用 `-m phatyp` 可切換到 PhaBOX2/PhaTYP，並自動
呼叫 `MetaVirome_db/phabox2_db`。詳細說明見
[votus-lifestyle-prediction README](lifestyle_prediction/README.zh-TW.md)。

獨立 PhaTYP 模式還支援官方通用參數的 MetaVirome 封裝：
`--phatyp-proteins`、`--phatyp-midfolder` 和
`--phatyp-protein-coverage`。這些高級選項不會改變 `main-run` 固定使用的
DeePhage 參考指令碼預設值。預計算蛋白 ID 必須採用 `<vOTU_ID>_<ORF_ID>`
形式並至少匹配一個輸入 vOTU；中間目錄不能占用 PhaBOX2 的正式結果路徑。

vOTU 回比與豐度模組範例：

```bash
MetaVirome run votus-mapping \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -r /path/to/clean_reads \
    -o /path/to/05_votu_mapping \
    -t 20 \
    -c /path/to/MetaVirome_conda_environments
```

該模組不需要資料庫，統一呼叫 `Virome-mapping` 環境中的 Bowtie2、SAMtools 和 CoverM；
預設直接把 Bowtie2 輸出交給 samtools sort，不產生中間 SAM，並在總執行緒預算內並行
處理多個樣本，輸出 `vOTU_abundance_rpkm_tpm.tsv`。詳細說明見
[votus-mapping README](votus_mapping/README.zh-TW.md)。

病毒分箱模組範例：

```bash
MetaVirome run virus-binning \
    --input-mode contigs \
    -i /path/to/02_votus_cluster/checkv_filter/filtered_viruses.fasta \
    -r /path/to/clean_reads \
    -o /path/to/06_virus_binning \
    -t 20 \
    -c /path/to/MetaVirome_conda_environments
```

該模組不需要資料庫，呼叫 `Virome-vRhyme` 環境；根據 reads 自動產生 BAM 時同時呼叫
`Virome-mapping` 環境。主流程先將 reads 對應到 CheckV curated
病毒 contig，再分箱並合併 vMAG 與未分箱病毒，最後才執行物種水平 vOTU 分群。
獨立子指令的 `--input-mode votus` 保留為已去冗餘輸入的快速相容模式。
詳細說明見 [virus-binning README](virus_binning/README.zh-TW.md)。

vOTU 多樣性模組範例：

```bash
MetaVirome run votus-diversity \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/07_votu_diversity \
    -t 20 \
    -c /path/to/MetaVirome_conda_environments
```

標準專案配置下會自動重複使用 `05_votu_mapping/bam` 和 `samples.tsv`；也可使用
`--mapping-dir`、顯式 `-b`，以及 `--norm-file` 或 `-r`。該模組不需要資料庫，
呼叫 `Virome-MetaPop` 環境。詳細說明見
[votus-diversity README](votus_diversity/README.zh-TW.md)。

vOTU 輔助代謝基因模組範例：

```bash
MetaVirome run votus-AMG \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/08_votus_amg \
    -t 20 \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

預設模式先在 `Virome-VirSorter2` 環境執行 `--prep-for-dramv`，再在 `Virome-DRAM-v` 環境執行
annotate 和 distill；如已提供匹配的 DRAM-v FASTA 與 affi 表，則只呼叫 `Virome-DRAM-v` 環境。
資料庫從 `MetaVirome_db/VirSorter2_db` 和 `MetaVirome_db/dram_db` 自動解析。詳細說明見
[votus-AMG README](votus_amg/README.zh-TW.md)。

vOTU 抗防禦系統預測範例：

```bash
MetaVirome run votus-anti-defense \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/10_votus_anti_defense \
    -t 20 \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

該模組自動呼叫 `Virome-AntiDefenseFinder` 環境，並解析
`MetaVirome_db/antidefense-finder_db`。預設採用官方 `--coverage 0.4`、
`--db-type gembase` 和模型 GA cutoff；高級使用者可以調整 coverage、資料庫組織方式、原始結果
保留和日誌級別。詳細說明見
[votus-anti-defense README](votus_anti_defense/README.zh-TW.md)。

## main-run 參數

可透過 `METAVIROME_CONDA_ENV_DIR` 和 `METAVIROME_DB_DIR` 提供路徑。顯式參數優先。舊指令繼續有效，相容別名有 `setup-env` 和 `run votus-amg`。


| 參數 | 必需 | 預設值 | 說明 |
|---|---:|---|---|
| `--input_contigs`, `-i` | 是 | — | 宏基因組或病毒組組裝 contigs，僅支援 `.fa`、`.fasta` |
| `--input_reads`, `-r` | 是 | — | 雙端 reads 目錄；自動配對 `*_R1.fastq.gz` 和 `*_R2.fastq.gz` |
| `--output_dir`, `-o` | 是 | — | 主流程輸出目錄 |
| `--methods`, `--method`, `-m` | 否 | `all` | `all`、`int`、`un`、`vb`、`vs2` 或 `gn` |
| `--len`, `-len`, `-l` | 否 | `5000` | 統一輸入長度閾值（bp），最低 `1000` |
| `--checkv-provirus-policy` | 否 | `retain` | 保留原始 contig；可選 `trim` 提取病毒區域或 `exclude` 排除前噬菌體，輸出 ID/座標對應；提取區域還需滿足 `--len` |
| `--threads`, `-t` | 否 | `8` | 並行執行緒數 |
| `--db_dir`, `-d` | 是 | — | `MetaVirome_db` 資料庫根目錄 |
| `--provide_MAGs`, `-p` | 否 | — | 同一宏基因組重構的 MAG 資料夾，必須為絕對路徑 |
| `--conda_env_dir`, `-c` | 是 | — | 存放全部獨立 Conda 環境的上級目錄 |
| `--host_predictions`, `--host-predictions`, `-hp` | 否 | 啟用 | 相容舊指令；宿主預測現在預設執行 |
| `--no-host-predictions` | 否 | 關閉 | 顯式跳過預設宿主預測 |
| `--host-method` | 否 | `iphop` | 主流程宿主預測使用 `iphop` 或 `phabox2` |
| `--plan-only`、`--dry-run` | 否 | 關閉 | 只寫計畫，不驗證工具或資料庫 |
| `--check-only` | 否 | 關閉 | 核查資源，不執行分析或寫工作流記錄 |
| `--resume` | 否 | 關閉 | 輸入、參數、資料庫和環境指紋一致時安全續跑 |
| `--force` | 否 | 關閉 | 清理目前啟用模組管理的結果並重新執行 |
| `--help`, `-h` | 否 | — | 顯示主流程參數和說明 |

`--methods all` 同時使用 VIBRANT、VirSorter2 和 geNomad，序列至少被其中
兩種方法識別才進入最終病毒集合。`vb`、`vs2` 和 `gn` 分別表示只使用
VIBRANT、VirSorter2 或 geNomad。`--methods int` 同樣執行三個工具，但只
保留同時被三種方法識別的嚴格交集；`--methods un` 保留任意一個工具識別的
聯集。

reads 推薦寫法：

```bash
-r /path/to/clean_reads
```

目錄頂層可同時存放多個樣本，例如：

```text
clean_reads/
├── Sample1_R1.fastq.gz
├── Sample1_R2.fastq.gz
├── Sample2_R1.fastq.gz
└── Sample2_R2.fastq.gz
```

程式要求目錄中的所有 FASTQ 都能形成唯一的 R1/R2 配對。孤立、重複、空檔案或
命名無法識別時，會在流程啟動前回報錯誤。也相容顯式寫法：

```bash
-r '/path/to/Sample1_R1.fastq.gz,/path/to/Sample1_R2.fastq.gz;/path/to/Sample2_R1.fastq.gz,/path/to/Sample2_R2.fastq.gz'
```

顯式寫法中逗號和分號兩側不能添加空格。reads 僅支援 `.fastq`、`.fastq.gz`。

目前可執行主流程範例：

```bash
MetaVirome main-run \
    -i /path/to/contigs.fasta \
    -r /path/to/clean_reads \
    -o /path/to/MetaVirome_output \
    -m all \
    -l 5000 \
    -t 32 \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

主流程預設在最終 vOTU 產生後執行 `09_votus_host_prediction/`。預設
`--host-method iphop`；未提供 MAG 時直接執行
`iphop predict`，提供 `--provide_MAGs` 時自動執行 GTDB-Tk `de_novo_wf`、
`iphop add_to_db` 和 `iphop predict`。使用 `--host-method phabox2` 可切換到
PhaBOX2/CHERRY 流程。`--provide_MAGs` 會自動啟用 MAG 增強模式。只有顯式指定
`--no-host-predictions` 才會跳過宿主預測；該選項不能與 `--provide_MAGs` 或非預設
`--host-method` 同時使用。所有宿主預測環境和資料庫都會在主流程第一步前檢查。
無論是否顯式跳過宿主預測，主流程都會在最後執行 AntiDefenseFinder，並將結果寫入
`10_votus_anti_defense/`；其 `Virome-AntiDefenseFinder` 環境、模型目錄和 ADF XML 也會在第一步前檢查。

每次真實執行都會產生 `MetaVirome_execution.json`。十個預設模組（包括宿主預測和抗防禦
系統鑑定）必須全部成功，狀態才會寫為 `completed-implemented-stage`；使用
`--no-host-predictions` 時，僅宿主預測從執行要求中移除。

## Conda 環境對應

所有環境都位於 `--conda_env_dir` 指定的上級目錄中。

| 指令 | 環境目錄 |
|---|---|
| `MetaVirome main-run` | `MetaVirome`，並按主流程呼叫下列模組環境 |
| `run qc-assembly` | `Virome-qc_assembly`（fastp、MEGAHIT、metaSPAdes、MetaQUAST） |
| `run virus-identification` | `Virome-VIBRANT`、`Virome-VirSorter2`、`Virome-geNomad` |
| `run votus-cluster` | `Virome-CheckV`、`Virome-MMseqs2` |
| `run votus-tax-classification` | `Virome-Tax`、`Virome-vConTACT3`、`Virome-geNomad`（`genomad` 單方法只使用最後一個） |
| `run votus-lifestyle-prediction` | `Virome-DeePhage` 或 `Virome-PhaBOX2`（按方法選擇） |
| `run votus-mapping` | `Virome-mapping`（包含 Bowtie2、SAMtools、CoverM） |
| `run virus-binning` | `Virome-vRhyme`；從 reads 自動產生 BAM 時還需要 `Virome-mapping` |
| `run votus-diversity` | `Virome-MetaPop` |
| `run votus-host-prediction --method iphop` | `Virome-iPHoP`；MAG 模式還使用 `Virome-GTDB-Tk` |
| `run votus-host-prediction --method phabox2` | `Virome-CHERRY`；自動 MAG 模式還使用 `Virome-GTDB-Tk` |
| `run votus-AMG` | `Virome-DRAM-v`；自動準備輸入時還呼叫 `Virome-VirSorter2` |
| `run votus-anti-defense` | `Virome-AntiDefenseFinder`（DefenseFinder/AntiDefenseFinder） |

程式後續透過這些環境的絕對路徑呼叫工具，不要求使用者在各步驟之間手動切換環境。

## 資料庫目錄

`--db_dir` 指向統一的 `MetaVirome_db` 根目錄，各工具資料庫位於其子目錄中：

```text
MetaVirome_db/
├── VIBRANT_db/
│   ├── databases/
│   └── files/
├── VirSorter2_db/
├── geNomad_db/
├── checkv_db/
├── Tax_db/
├── vConTACT3_db/
├── GTDB_R232_db/
├── iPHoP_db/
├── cherry_db/
├── phabox2_db/
├── dram_db/
├── antidefense-finder_db/
└── <其他模組>_db/
```

virus-identification 會從該根目錄自動解析三個資料庫，不需要分別提供資料庫參數。
VirSorter2 的執行指令會顯式傳入 `MetaVirome_db/VirSorter2_db`，避免依賴某個
Linux 使用者主目錄中的 VirSorter2 設定。
votus-cluster 同樣只接收資料庫根目錄，並自動解析 `MetaVirome_db/checkv_db`。
votus-tax-classification 會自動解析 `MetaVirome_db/Tax_db`、`MetaVirome_db/vConTACT3_db` 和
`MetaVirome_db/geNomad_db`；預設 integrated 模式使用三個分類環境，`genomad`
單方法只使用 `Virome-geNomad`。
votus-lifestyle-prediction 的 DeePhage 方法不使用資料庫；PhaTYP 方法自動解析
`MetaVirome_db/phabox2_db`。
votus-host-prediction 的預設 iPHoP 方法自動解析 `MetaVirome_db/iPHoP_db`；
可選 PhaBOX2 方法自動解析 `MetaVirome_db/cherry_db`。MAG 自動增強模式另外使用
`MetaVirome_db/GTDB_R232_db`。
votus-AMG 自動解析 `MetaVirome_db/dram_db` 中的 DRAM 設定；預設自動準備模式還會
重複使用 `MetaVirome_db/VirSorter2_db`，但不會把分群前的 affi 表錯誤應用到最終 vOTU。
votus-anti-defense 自動解析 `MetaVirome_db/antidefense-finder_db`，其中包含
`defense-finder-models` 和 `CasFinder`，並檢查 ADF XML definitions 是否完整。

## 工作流實現

主流程現在會產生 `MetaVirome_plan.json`，記錄步驟順序、相依性、環境和編號輸出
目錄。框架設計詳見 [docs/architecture.md](../docs/architecture.zh-TW.md)。

宿主預測內部工具指令碼包括 MAG 準備、GTDB-Tk `de_novo_wf`、iPHoP
`add_to_db` 和 `predict` 包裝；使用者通常無需直接呼叫這些指令碼。

PhaBOX2 相容 Python API 使用 `cherry_db`；命令列預設的 iPHoP 方法請透過
`MetaVirome run votus-host-prediction` 呼叫。

## Python API

```python
from MetaVirome.host_prediction import predict

df = predict(
    contigs_fa="vOTUs.fasta",
    db_dir="./MetaVirome_db/cherry_db/",
    out_dir="./output/",
    mag_dir="./my_mags/",           # 可選
    gtdb_file="./gtdbtk.tsv",       # 可選
    threads=32,
)
```

輸出列: `accession | length | host | host_ncbi_lineage | host_gtdb_lineage | score | method | mag_id | alt_hosts`

## 工程結構

```
MetaVirome/
├── setup.py
├── pyproject.toml
├── run_meta.py
├── docs/
│   └── architecture.md
└── MetaVirome/
    ├── cli.py                 # Click CLI 入口
    ├── config.py              # 模組、Conda 環境和資料庫目錄對應
    ├── core/
    │   ├── executor.py        # 獨立 Conda 環境指令執行器
    │   └── workflow.py        # 步驟狀態、相依性和流程計畫
    ├── commands/
    │   ├── mainrun.py         # 完整分析主流程編排
    │   ├── module_command.py  # 統一子指令輸出目錄與幫助
    │   └── run.py             # 十個獨立功能模組注冊中心
    ├── workflows/
    │   ├── main_run.py        # 預設完整流程拓撲
    │   └── gtdb.py            # GTDB-Tk 步驟適配器
    ├── scripts/
    │   ├── run_gtdbtk.py      # GTDB-Tk 內部指令碼
    │   ├── run_vibrant.py     # VIBRANT 工具指令碼
    │   ├── run_virsorter2.py  # VirSorter2 工具指令碼
    │   ├── run_genomad.py     # geNomad 工具指令碼
    │   ├── build_virus_consensus.py
    │   ├── build_virus_intersection.py
    │   └── build_virus_union.py
    ├── virus_identification/
    │   ├── cli.py             # 子指令參數
    │   ├── workflow.py        # 三工具環境與指令編排
    │   └── consensus.py       # 1/3 聯集、2/3 共識與 3/3 交集算法
    ├── lifestyle_prediction/
    │   ├── cli.py             # DeePhage/PhaTYP 參數
    │   ├── workflow.py        # 雙方法環境、結果和續跑編排
    │   └── deephage.py        # 無 MATLAB 的 DeePhage 推理實現
    └── host_prediction/       # 宿主預測模組
```
