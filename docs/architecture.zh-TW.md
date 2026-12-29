# MetaVirome 架構設計

[简体中文](architecture.md) · **繁體中文** · [專案首頁](../README.zh-TW.md)

## 設計目標

MetaVirome 是一個面向 Linux 的模組化病毒體分析平台。完整流程負責組織步驟，
獨立模組負責呼叫具體工具，二者共享環境、資料庫、日誌和輸出目錄約定。

本框架遵循以下設計：

- 頂層主流程與工具指令碼分離；
- 每類工具使用獨立 Conda 環境；
- 所有資料庫從一個統一根目錄解析；
- 每個分析階段使用固定輸出目錄；
- 執行前集中驗證輸入和相依性。

MetaVirome 不使用拼接後的 `os.system` 指令。所有外部工具透過參數列表和
`conda run --prefix` 執行，並檢查返回碼、預期輸出和步驟日誌。

## 分層結構

```text
CLI
 ├── MetaVirome main-run
 └── MetaVirome run <module>
          │
          ▼
Workflow plan
 ├── 步驟拓撲和相依性
 ├── 編號輸出目錄
 └── MetaVirome_plan.json
          │
          ▼
Module adapter
 ├── 構造工具參數
 ├── 解析模組資料庫
 └── 聲明預期輸出
          │
          ▼
CondaExecutor
 ├── conda run --prefix <env>
 ├── 統一日誌
 ├── 指令 manifest
 └── 返回碼和輸出檢查
          │
          ▼
External bioinformatics tool
```

## 預設主流程

```text
01 virus_identification -> 06 virus_binning -> 02 votus_cluster
                                                   │
                 ┌────────────┬────────────┬────────┼──────────┬──────────┐
                 ▼            ▼            ▼        ▼          ▼          ▼
              03 tax     04 lifestyle  05 mapping 08 AMG   09 host   10 anti-defense
                                             │
                                             ▼
                                        07 diversity
```

宿主預測屬於預設主流程。未提供 MAG 時不執行 GTDB-Tk，iPHoP 直接使用基礎模式並寫入
`09_votus_host_prediction/`。提供 `--provide_MAGs` 時，執行分支固定為：

```text
02_votus_cluster/vOTUs.fasta
             +
      --provide_MAGs
             |
             v
GTDB-Tk de_novo_wf decorated trees
             |
             v
iphop add_to_db
             |
             v
09_votus_host_prediction  (mode=mag)
```

GTDB-Tk 指令在 `Virome-GTDB-Tk` 環境中執行；iPHoP 資料庫建置和預測在
`Virome-iPHoP` 環境中執行。主流程在第一步前檢查兩個環境、`GTDB_R232_db`、
`iPHoP_db` 和 MAG 輸入目錄。任一步失敗時後續宿主預測不會繼續。

獨立子指令採用同樣的自動分支：`MetaVirome run votus-host-prediction` 未提供
`--mag_dir` 時執行 basic；提供 `--mag_dir` 時自動建置自定義 iPHoP 資料庫；使用者
提供現成 `--iphop-gtdb-dir` 時跳過 GTDB-Tk。`--method phabox2` 則呼叫保留的
PhaBOX2/CHERRY 邏輯，環境和資料庫分別為 `Virome-CHERRY` 與 `cherry_db`。只有顯式
傳入 `--no-host-predictions` 才會從主流程中跳過宿主預測。

可選 PhaBOX2 MAG 宿主預測內部證據順序為
`crispr_mag > prophage > trna_mag > kmer_mag`。
其中 k-mer 使用 CHERRY 的 5 個長度分層模型選擇候選 MAG，再用病毒-MAG
蛋白比對及 GTDB species/genus/family 一致性復核；模型原始分數不作為最終
置信度。
預設主流程不執行組裝；組裝由
`MetaVirome run qc-assembly` 單獨提供。該模組先使用 fastp 品質控制，再按使用者選擇呼叫
MEGAHIT（預設）或 metaSPAdes，並為每個樣本發布獨立 contig FASTA。所有樣本完成組裝後預設由 MetaQUAST 產生聯合報告，可用 `--no-metaquast` 略過。傳入 `-i` 只評估已有 FASTA。

## 輸出目錄契約

```text
MetaVirome_output/
├── MetaVirome_plan.json
├── 01_virus_identification/
├── 02_votus_cluster/
├── 03_taxonomy_classification/
├── 04_lifestyle_prediction/
├── 05_votu_mapping/
├── 06_virus_binning/
│   ├── viral_contig_mapping/
│   ├── vrhyme_results/
│   ├── vRhyme_best_bins.membership.tsv
│   ├── vRhyme_best_bins.summary.tsv
│   ├── vRhyme_best_bins_fasta/
│   ├── viral_genome_catalog.fasta
│   ├── viral_genome_catalog_checkv.fasta
│   ├── viral_genome_catalog_genomes/
│   ├── viral_genome_catalog.membership.tsv
│   └── viral_genome_catalog.summary.tsv
├── 07_votu_diversity/
├── 08_votus_amg/
├── 09_votus_host_prediction/
│   ├── 01_custom_iphop_database/ # 僅 iPHoP MAG 增強模式
│   ├── 02_iphop_prediction/
│   └── logs/
├── 10_votus_anti_defense/
└── logs/
```

每個工具步驟至少應聲明：輸入、輸出目錄、環境、資料庫、指令參數、相依步驟、
日誌檔和用於判斷成功的預期輸出。

## 統一資料庫根目錄

命令列只接收一個 `--db_dir /path/to/MetaVirome_db`。virus-identification 的
資料庫路徑由 `MetaVirome/config.py` 集中對應：

```text
MetaVirome_db/
├── VIBRANT_db/
├── VirSorter2_db/
├── geNomad_db/
├── checkv_db/
└── Tax_db/
```

VIBRANT 進一步使用 `VIBRANT_db/databases` 和 `VIBRANT_db/files`。VirSorter2
透過執行參數 `--db-dir` 顯式讀取 `VirSorter2_db`；geNomad 使用
`geNomad_db` 作為 end-to-end/annotate 的資料庫位置。votus-tax-classification
預設同時使用 `Tax_db`、`vConTACT3_db` 和 `geNomad_db`。工具適配器不儲存使用者伺服器的
絕對路徑。

## virus-identification 內部步驟

`MetaVirome run virus-identification` 根據 `--methods` 選擇工具，並依次在各自的
Conda 環境中執行：

```text
input contigs
        │
        ▼
統一長度過濾，最低 1000 bp (MetaVirome)
        │
        ├── VIBRANT       (Virome-VIBRANT)
        ├── VirSorter2    (Virome-VirSorter2)
        └── geNomad       (Virome-geNomad)
        │
        ▼
ID/序列對應與支援度統計 (MetaVirome)
        │
        ▼
final_virus_contigs.fasta
```

選擇 `all` 時，原始 contig 至少得到 2 個工具支援才進入最終病毒集合；選擇
`int` 時固定要求 3/3 支援，即取 VIBRANT、VirSorter2 和 geNomad 的嚴格交集；
選擇 `un` 時要求至少 1/3 支援，即取三種結果的聯集；選擇單一工具時，支援
閾值也為 1。篩選階段會識別三種工具
常見的標題後綴，並使用完整序列散列作為兜底對應。工具輸出、支援矩陣、未匹配
標題和最終 FASTA 都儲存在該模組自己的輸出目錄中。

`--virsorter-prep-for-dramv` 是預設關閉的可選開關。啟用後，VirSorter2 額外
產生 DRAM-v FASTA 和 `viral-affi-contigs-for-dramv.tab`，MetaVirome 會把這兩個
檔案一並納入步驟完成驗證；未啟用時不要求這些檔案存在。

VirSorter2 直接從 `Virome-VirSorter2` Conda 環境呼叫 `virsorter run`，不使用
Singularity、Apptainer 或 SIF 鏡像。

模組輸出目錄預設不可直接重複使用。`--resume` 要求執行記錄中的設定、輸入檔案、
資料庫目錄清單、Conda `conda-meta` 包記錄及內建模型狀態與目前執行一致，並依據
步驟 JSON 狀態跳過已完成步驟；`--force` 只清理
virus-identification 管理的固定子目錄後重新執行。所有所需 Conda 環境會在第一
個耗時步驟啟動前一次性檢查。

完整主流程固定採用 `main-run-defaults` 參數 profile。獨立
`virus-identification` 子指令可以覆蓋 VIBRANT、VirSorter2 和 geNomad 的常用
高級參數，但這些覆蓋項不會自動進入 `main-run`，從而保證預設分析流程穩定且
可復現。

目前 `main-run` 的實際分析順序為：病毒鑑定、CheckV 初篩、病毒 contig 專用
mapping、vRhyme 分箱、vMAG 與未分箱病毒目錄建置、最終 vOTU 分群、分類學註解、
生活型態註解、最終 vOTU mapping、MetaPop vOTU 多樣性分析、DRAM-v AMG 註解、預設
iPHoP 宿主預測，以及 AntiDefenseFinder 抗防禦系統鑑定。啟動第一步前會一次性檢查這些
步驟的全部資料庫、Conda 環境、DeePhage 模型和 AntiDefenseFinder
ADF 模型。十個預設分析模組均已接入；`MetaVirome_plan.json` 儲存計畫，
`MetaVirome_execution.json` 儲存實際執行狀態。`--plan-only` 只產生計畫，不執行分析。

## votus-cluster 內部步驟

獨立 `MetaVirome run votus-cluster` 仍接收病毒 FASTA 並完整執行 CheckV、過濾和
MMseqs2。主流程內部把它拆成兩個可復原階段：先對 virus-identification 結果執行
CheckV curate，待 vRhyme 完成後再對病毒基因組目錄執行最終 vOTU 分群：

```text
identified viral FASTA
  -> CheckV initial assessment (Virome-CheckV)
  -> CheckV evidence filter (Virome-CheckV)
  -> curated viral contigs
  -> dedicated mapping and vRhyme binning
  -> binned + unbinned viral genome catalog
  -> MMseqs2 easy-cluster (Virome-MMseqs2)
  -> canonical vOTUs.fasta and cluster table
  -> CheckV vOTU assessment (Virome-CheckV)
```

CheckV 資料庫由統一根目錄自動解析為 `MetaVirome_db/checkv_db`。分群前排除 `Not-determined`，並預設刪除
`viral_genes == 0` 且具有宿主基因或被標記為 provirus 的序列，預設不設定完整度閾值。預設 MMseqs2 參數為 95% 一致性、85% target
覆蓋度、cluster mode 2、E-value `1e-5` 並啟用 cluster reassignment。

獨立子指令允許基於 CheckV `quality_summary.tsv` 設定 completeness、contamination、
quality tier 和 viral-gene 過濾，也允許覆蓋 MMseqs2 sensitivity、k-mer、identity
denominator、alignment length、cascaded clustering、memory split、database load 和
masking 參數。未顯式設定的高級 MMseqs2 參數不會傳給工具。`main-run` 的計畫中繼資料
始終儲存原指令碼預設 profile，不繼承獨立子指令的高級覆蓋值。

模組在首個耗時步驟前檢查全部環境和資料庫。執行清單儲存輸入 SHA-256、完整參數、
步驟狀態和結果路徑；`--resume` 只接受相同輸入與設定，任何上游重跑都會觸發下游
模組所屬舊結果的定向清理。標準下游檔案固定為輸出根目錄中的 `vOTUs.fasta`。

## votus-mapping 內部步驟

`MetaVirome run votus-mapping` 接收 `vOTUs.fasta` 和一個或多個雙端 reads 樣本，
全部工具統一在 `Virome-mapping` 環境中執行：

`--input_reads/-r` 推薦指向一個 reads 目錄。程式僅掃描目錄頂層，嚴格配對
`*_R1.fastq[.gz]` 與 `*_R2.fastq[.gz]`，並在首個工具啟動前報告孤立、重複、空檔案
或無法識別的 FASTQ。

```text
vOTUs.fasta -> bowtie2-build
paired reads -> Bowtie2 -> SAMtools coordinate sort -> BAM/BAI/flagstat
all verified BAMs -> CoverM contig -> vOTU_abundance_rpkm_tpm.tsv
```

每個樣本是一個獨立步驟，因此相同設定下可按樣本安全續跑；索引有效時，只重跑
失效的樣本 BAM，之後重新產生 CoverM 彙整表。多個樣本可在總執行緒預算內並行處理，
Bowtie2 輸出透過管道直接交給 samtools sort，不落盤中間 SAM。Bowtie2 索引同時相容 `.bt2` 和
`.bt2l`，索引清單驗證 6 個組成檔案。大體積 FASTQ 和 BAM 使用檔案大小與修改時間
指紋，避免續跑檢查再次完整讀取；vOTU FASTA、豐度表和常規小檔案使用 SHA-256。
該模組不解析 `MetaVirome_db`，主流程第 5 步輸出目錄固定為 `05_votu_mapping/`。
主流程保持參考指令碼的分析參數：Bowtie2 `--very-sensitive`、samtools sort 每執行緒
記憶體 `4G`、CoverM `--methods rpkm tpm`；樣本調度和無中間 SAM 管道只優化執行方式，
不改變分析閾值。獨立子指令可覆蓋 Bowtie2 配對、得分、裁剪、索引和 CoverM
read/pair 過濾參數。

## votus-diversity 內部步驟

`MetaVirome run votus-diversity` 呼叫 `Virome-MetaPop` 環境，不解析資料庫。主流程直接重複使用
`05_votu_mapping` 的 BAM、執行記錄和 `samples.tsv`：

```text
02_votus_cluster/vOTUs.fasta
  + 05_votu_mapping/bam/*.sorted.bam
  + paired FASTQ library counts
        -> verify mapping provenance and BAM reference IDs/lengths
        -> stage MetaPop BAM and reference directories
        -> MetaPop preprocessing
        -> microdiversity + macrodiversity + visualization
        -> 07_votu_diversity/metapop_results/MetaPop/
```

MetaPop 目前原始碼將 `--reference` 作為 FASTA 目錄處理，因此 MetaVirome 自動建立單檔案
reference 目錄，並把輸入規範化為大寫、每條完整序列占一行的暫存 FASTA。規範化前後
的序列 ID 和長度必須完全一致，原始檔案不會被修改。full/macro 模式預設分別統計 R1/R2
FASTQ records，並以兩端之和作為 library count；也允許使用者提供無表頭兩列
`--norm-file`。micro/preprocess 模式不要求歸一化。執行前檢查全部外部程式、官方要求
的 Python/R packages、SAMtools/bcftools 版本、BAM quickcheck 和 BAM/FASTA reference
完全一致性。受控工具
包裝器會為內部 mpileup 補建 FASTA index，並記錄 SAMtools、BCFtools、Prodigal 和
Rscript 的任何非零退出。只有目前分析模式對應的關鍵結果表和請求的視覺化通過檢查後，
執行才會標記為完成。

獨立子指令支援顯式 BAM、mapping 目錄、樣本清單/正則篩選，以及 MetaPop 的 read
過濾、SNP、微多樣性、宏多樣性和視覺化參數。主流程固定使用完整分析和 MetaPop
目前原始碼預設閾值。輸出與其他模組一樣採用設定及資源指紋約束的 `--resume/--force`
策略。

## virus-binning 內部步驟

`MetaVirome run virus-binning` 使用 `Virome-vRhyme` 環境，不需要 MetaVirome 資料庫。主流程
使用 CheckV curated、尚未執行物種分群的病毒 contig，並在分箱目錄內產生專用 BAM：

```text
02_votus_cluster/checkv_filter/filtered_viruses.fasta
        -> 06_virus_binning/viral_contig_mapping/bam/*.sorted.bam
        -> vRhyme coverage and sequence-feature binning
        -> best iteration and protein-redundancy filtering
        -> retain one multi-record FASTA per vMAG/unbinned genome
        -> short-link analysis catalog (10 Ns)
        -> long-link CheckV catalog (1500 Ns)
        -> final representative selection
        -> final CheckV on matching long-link representatives
        -> 02_votus_cluster/vOTUs.fasta
```

BAM header 的 reference ID 和 reference length 必須與 vRhyme 輸入 FASTA 完全一致。獨立子指令
保留 vRhyme 官方冗餘蛋白閾值 50，主流程採用較保守的 5；獨立子指令還可改用原生
coverage table，並開放
coverage、模型、網路分群和 bin 過濾參數。原始動態編號結果儲存在
`vrhyme_results/`，同時發布固定名稱的 membership、summary 和 bin FASTA 目錄。
預設 `contigs` 模式另發布逐基因組目錄、短連線分析目錄和長連線 CheckV 目錄；`votus`
模式作為快速相容模式。主流程的分箱專用 Bowtie2 回比固定啟用
`--no-unal --no-discordant`，但不會改變最終 `05_votu_mapping` 的豐度回比參數。

獨立 `virus-binning` 未顯式提供 BAM 或 coverage table 時按以下規則解析：提供
`--input-reads` 則在 `Virome-mapping` 環境中針對目前輸入 FASTA 產生專用 BAM；`votus`
模式未提供 reads 時，自動查找專案同級 `05_votu_mapping/bam`。非標準目錄透過
`--votu-mapping-dir` 指定。所有 BAM 在 vRhyme 啟動前仍需透過 reference ID 和長度驗證。
每次成功執行都會寫入原始結果完成清單；續跑時同時核對步驟指紋、動態結果表、
bin FASTA 清單和固定結果摘要，目錄存在但內容缺失不會被誤判為完成。

## votus-tax-classification 內部步驟

預設 `integrated` 模式由 MetaVirome 自行組織四類證據：

```text
02_votus_cluster/vOTUs.fasta
        │
        ▼
geNomad annotate：統一蛋白預測 + geNomad taxonomy
        │
        ├── RefSeq viral protein similarity (Virome-Tax)
        ├── marker VOG HMM evidence       (Virome-Tax)
        ├── vConTACT3 v230 predictions    (Virome-vConTACT3)
        └── geNomad lineage               (Virome-geNomad)
        │
        ▼
MetaVirome evidence normalization and deterministic selection
        │
        ▼
03_taxonomy_classification/vOTU_taxonomy.tsv
```

`genomad` 單方法模式只保留 geNomad annotate 和 MetaVirome 標準結果發布兩個步驟。

## votus-lifestyle-prediction 內部步驟

輸入固定為 `02_votus_cluster/vOTUs.fasta`，主流程預設採用 DeePhage：

```text
02_votus_cluster/vOTUs.fasta
        │
        ├── deephage：純 Python DeePhage + 四個原始 Keras 模型
        │              (Virome-DeePhage)
        │
        └── phatyp：phabox2 --task phatyp
                       (Virome-PhaBOX2 + phabox2_db)
        │
        ▼
MetaVirome ID/標簽/數量完整性檢查
        │
        ▼
04_lifestyle_prediction/vOTU_lifestyle.tsv
```

兩種方法均先保留原始結果，然後發布相同欄位的規範表。PhaTYP 對低於 `--len`
閾值的記錄標記為 `below_minimum_length`；達到閾值卻沒有預測結果時視為錯誤。
主流程 profile 固定儲存 DeePhage `cutoff=0.4`、batch size `128` 和模型驗證策略。

## votus-AMG 內部步驟

`MetaVirome run votus-AMG` 的預設輸入是最終 `02_votus_cluster/vOTUs.fasta`。由於
DRAM-v 的 FASTA 和 `viral-affi-contigs-for-dramv.tab` 必須來自同一套 VirSorter2
處理結果，主流程不會自動重複使用分群前的 affi 表：

```text
02_votus_cluster/vOTUs.fasta
        -> VirSorter2 --prep-for-dramv
        -> final-viral-combined-for-dramv.fa + viral-affi-contigs-for-dramv.tab
        -> DRAM-v.py annotate
        -> DRAM-v.py distill
        -> 08_votus_amg/vOTUs_AMGs.tsv
```

DRAM-v 步驟使用 `Virome-DRAM-v` 環境和 `MetaVirome_db/dram_db`；自動準備輸入時額外呼叫
`Virome-VirSorter2` 環境和 `MetaVirome_db/VirSorter2_db`。獨立子指令允許顯式提供
已經匹配的 VirSorter2 DRAM-v 輸入，從而跳過準備步驟。執行狀態只有在 annotations
包含 `auxiliary_score` 且非空 `amg_summary.tsv` 通過檢查後才會標記為完成。

## votus-anti-defense 內部步驟

該模組接收最終核酸 `vOTUs.fasta`，不重複使用其他步驟預測的蛋白，避免蛋白 ID、座標或
replicon 邊界不一致：

```text
vOTUs.fasta
    -> 執行時與模型預檢
    -> 安全臨時 replicon ID + vOTU_id_map.tsv
    -> DefenseFinder --antidefensefinder-only --db-type gembase
    -> Pyrodigal 蛋白、systems、genes、HMM hits
    -> 原始 vOTU ID 與核酸座標回填
    -> vOTU_antidefense_summary.tsv
```

環境固定解析為 `Virome-AntiDefenseFinder`，模型固定解析為
`MetaVirome_db/antidefense-finder_db`。預設 `coverage=0.4` 並保留模型 GA cutoff；
HMM-only 命中與滿足 MacSyFinder 完整系統規則的結果分開發布。該模組採用與其他獨立模組
相同的執行清單、資源指紋、`--resume`、`--force` 和逐步驟英文日誌策略。它既可獨立執行，
也作為 `main-run` 預設最終步驟讀取 `02_votus_cluster/vOTUs.fasta`，並寫入
`10_votus_anti_defense/`。

## Conda 環境呼叫

程式不在父程式中執行 `conda activate`，而是使用：

```bash
conda run --no-capture-output \
    --prefix /path/to/MetaVirome_conda_environments/Virome-GTDB-Tk \
    <command> <arguments>
```

這樣每個步驟的環境是顯式、可記錄且不會污染其他步驟。具體實現位於
`MetaVirome/core/executor.py`。

## GTDB-Tk 內部步驟

iPHoP MAG 模式使用 `MetaVirome/scripts/run_gtdbtk_denovo.py`，分別執行細菌和
古菌 `de_novo_wf`，將 decorated tree 交給 `iphop add_to_db`。資料庫固定解析為
`MetaVirome_db/GTDB_R232_db`，環境固定解析為 `Virome-GTDB-Tk`。使用者透過
`--iphop-gtdb-dir` 提供已有 de novo 輸出時跳過該步驟。

下述 `run_gtdbtk.py` 的 `classify_wf` 邏輯服務於可選 PhaBOX2 MAG 模式：

`MetaVirome/scripts/run_gtdbtk.py` 完成以下工作：

1. 掃描 `.fa`、`.fasta`、`.fna` MAG 檔案；
2. 產生 GTDB-Tk batch file，避免輸入目錄只能指定一種副檔名的問題；
3. 設定 `GTDBTK_DATA_PATH=<MetaVirome_db>/GTDB_R232_db`；
4. 執行 `gtdbtk classify_wf`；
5. 合併 `bac120` 和 `ar53` summary；
6. 輸出日誌和 JSON 執行記錄。

預設不使用 `--full_tree`。GTDB-Tk 官方文件說明完整細菌樹需要超過 320 GB
記憶體；僅在伺服器資源滿足要求且使用者明確選擇時啟用。

官方參數說明：
[GTDB-Tk classify_wf](https://ecogenomics.github.io/GTDBTk/commands/classify_wf.html)
