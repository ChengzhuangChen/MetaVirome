# virus-binning 子指令

[简体中文](README.md) · **繁體中文** · [專案首頁](../../README.zh-TW.md)

輸出目錄：`-o` 預設指定結果根目錄，自動添加 `06_virus_binning/`；已指定標準模組目錄則直接使用。
已有執行記錄的舊目錄保留原配置。詳見[輸出目錄與零結果說明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.zh-TW.md)。

`MetaVirome run virus-binning` 使用 vRhyme 對病毒 contig 進行分箱，重構病毒宏基因組組裝基因體（vMAG）。預設採用最終 vOTU 分群前的 CheckV curated 病毒 contig。

主流程預設輸入為：

```text
02_votus_cluster/checkv_filter/filtered_viruses.fasta
06_virus_binning/viral_contig_mapping/bam/*.sorted.bam
```

主流程輸出固定為：

```text
06_virus_binning/
```

該模組不需要 MetaVirome 資料庫，只呼叫：

```text
/path/to/MetaVirome_conda_environments/Virome-vRhyme
/path/to/MetaVirome_conda_environments/Virome-mapping  # 僅在根據 reads 自動產生 BAM 時需要
```

`Virome-vRhyme` 環境中需要安裝 vRhyme 及其執行相依性；自動產生 BAM 時還需要 `Virome-mapping` 環境。MetaVirome 使用環境絕對路徑執行，無需使用者手動執行 `conda activate`。

## 預設邏輯

```text
CheckV curated viral contigs + matching BAM files
  -> vRhyme coverage processing
  -> sequence feature calculation
  -> preset binning iterations
  -> protein redundancy scoring
  -> best iteration selection
  -> canonical MetaVirome output names
  -> retain one multi-record FASTA per vMAG/unbinned genome
  -> short-link analysis catalog (10 Ns by default)
  -> long-link CheckV catalog (1500 Ns by default)
  -> final vOTU clustering
  -> select the matching long-link representatives for final CheckV
```

vRhyme 官方建議至少使用 2–3 個樣本的 BAM，以提高覆蓋協方差資訊；一個樣本也可以執行。用於分箱的序列最低長度不能低於 2000 bp。短於閾值的病毒 contig 保留為未分箱病毒，不進入 bin 建置。

如果所有病毒序列均短於分箱閾值，MetaVirome 不啟動 vRhyme，而是產生可審計的零分箱
結果，記錄 `skip_reason=no_eligible_scaffolds`。contigs 模式仍建置全部未分箱病毒目錄，
主流程繼續後續分群，不會因使用者選擇 `-l 1000` 而僅在分箱階段中斷。分箱下限仍為 2000 bp。

## BAM 輸入

推薦把 reads 對應到與 `-i` 完全相同的 curated contig FASTA，再提供 BAM 目錄：

```bash
MetaVirome run virus-binning \
    --input-mode contigs \
    -i /path/to/02_votus_cluster/checkv_filter/filtered_viruses.fasta \
    -b /path/to/06_virus_binning/viral_contig_mapping/bam \
    -o /path/to/06_virus_binning \
    -t 20 \
    -c /path/to/MetaVirome_conda_environments
```

`-b/--bam-input` 可以是單個 BAM 或目錄，並可重複使用。目錄只掃描頂層的 `*.bam`，不遞歸掃描子目錄。MetaVirome 會在執行 vRhyme 前同時檢查 BAM header 的 reference ID 與 reference length 是否和輸入 FASTA 完全一致，防止誤用針對舊 FASTA 建立的 BAM。

如果沒有提供 `-b` 和 `--coverage-table`，可以使用 `-r/--input-reads` 讓獨立子指令自動呼叫 `Virome-mapping` 環境中的 Bowtie2 和 SAMtools。reads 支援目錄自動配對或 `R1,R2;R1,R2` 表達式：

```bash
MetaVirome run virus-binning \
    --input-mode contigs \
    -i /path/to/02_votus_cluster/checkv_filter/filtered_viruses.fasta \
    -r /path/to/clean_reads \
    -o /path/to/06_virus_binning \
    -t 20 \
    -c /path/to/MetaVirome_conda_environments
```

自動 mapping 固定針對目前 `-i` FASTA 建立索引，並啟用 `--no-unal --no-discordant`。結果寫入 `06_virus_binning/viral_contig_mapping/bam/`，隨後自動傳遞給 vRhyme。

在 `--input-mode votus` 下，如果沒有提供 BAM、coverage table 或 reads，MetaVirome 會自動查找標準專案目錄中的 `05_votu_mapping/bam/*.bam`。非標準位置可以使用 `--votu-mapping-dir /path/to/05_votu_mapping` 指定。自動重複使用要求存在狀態為 completed 的 `votus_mapping_run.json`、對應的 `.bam.bai`，並核對原始 vOTU FASTA 內容指紋；隨後還會檢查 BAM reference ID 和長度。舊 FASTA 產生的 BAM 不會被靜默重複使用。獨立管理、沒有 MetaVirome manifest 的 BAM 應透過 `-b` 顯式提供。

## coverage table 輸入

也可以提供 vRhyme 原生 `-c` 格式的 coverage table：

```bash
MetaVirome run virus-binning \
    --input-mode contigs \
    -i /path/to/02_votus_cluster/checkv_filter/filtered_viruses.fasta \
    --coverage-table /path/to/vRhyme_coverage_values.tsv \
    -o /path/to/06_virus_binning \
    -c /path/to/MetaVirome_conda_environments
```

BAM 和 coverage table 必須二選一。使用 coverage table 時，MetaVirome 會預檢列數、數值、重複 scaffold、未知 scaffold及達到分箱長度閾值的 scaffold 是否齊全；read identity、末端 mask 和 coverage outlier 參數不適用。

## 參數

| 參數 | 必須 | 預設值 | 說明 |
|---|---:|---|---|
| `--input_votus`, `--input-votus`, `--input-contigs`, `--input-viruses`, `--input`, `-i` | 是 | — | 輸入 curated 病毒 contig 或 vOTU FASTA |
| `--input-mode` | 否 | `contigs` | `contigs`：推薦且產生完整病毒基因組目錄；`votus`：已去冗餘輸入的快速相容模式 |
| `--bam-input`, `--bam`, `--bam-dir`, `-b` | 否 | 自動解析 | 顯式 BAM 檔案或 BAM 目錄；可重複；與 `--coverage-table` 二選一 |
| `--coverage-table` | 否 | 自動解析 | vRhyme 原生 coverage table；與 BAM 輸入二選一 |
| `--input_reads`, `--input-reads`, `--reads`, `-r` | 條件必須 | — | 未提供 BAM/coverage 時，用雙端 reads 自動產生 BAM；支援 reads 目錄或 `R1,R2;R1,R2` |
| `--votu-mapping-dir`, `--mapping-dir` | 否 | 自動查找 `05_votu_mapping` | `votus` 模式下指定已有 votus-mapping 輸出目錄或其 `bam/` 子目錄 |
| `--output_dir`, `--out`, `-o` | 是 | — | 輸出目錄；主流程固定為 `06_virus_binning` |
| `--threads`, `-t` | 否 | `8` | vRhyme 並行程式數 |
| `--conda_env_dir`, `-c` | 是 | — | 包含 `Virome-vRhyme` 環境的上級目錄 |
| `--proteins` | 否 | vRhyme 自動預測 | Prodigal 格式蛋白 FASTA；必須與 `--genes` 同時提供 |
| `--genes` | 否 | vRhyme 自動預測 | Prodigal 格式核酸基因 FASTA；必須與 `--proteins` 同時提供 |
| `--min-scaffold-length`, `-l` | 否 | `2000` | 用於分箱的最短序列；最低只能設定為 2000 bp |
| `--vrhyme-read-identity` | 否 | `0.97` | BAM 覆蓋計算的 read 最低一致性 |
| `--vrhyme-mask` | 否 | `150` | vOTU 兩端各屏蔽的覆蓋堿基數 |
| `--vrhyme-outliers` | 否 | `4.0` | 去除超過平均值多少個標準差的覆蓋異常值；`0` 關閉 |
| `--vrhyme-bin-size` | 否 | `2` | 每個 bin 的最少 scaffold 數 |
| `--vrhyme-iterations` | 否 | `20` | 分箱預設迭代數，範圍 `10–20` |
| `--vrhyme-max-redundant-proteins`, `--vrhyme-red` | 否 | `50` | 報告 bin 時允許的最大冗餘蛋白數 |
| `--vrhyme-coverage-threshold` | 否 | `0.80` | 判定 scaffold 在樣本中存在的平均覆蓋閾值 |
| `--vrhyme-model` | 否 | `hybrid` | `hybrid`、`ET` 或 `NN` |
| `--vrhyme-max-gc` | 否 | `0.20` | scaffold 兩兩比較前的最大 GC 距離 |
| `--vrhyme-min-kmer` | 否 | `0.60` | 最低四核苷酸頻率相似度預篩選閾值 |
| `--vrhyme-max-edges` | 否 | 動態 `3–6` | 每個網路節點的最大邊數；不指定時保留 vRhyme 動態預設值 |
| `--vrhyme-penalty-weight` | 否 | `0.20` | Cohen's d 覆蓋距離懲罰權重 |
| `--vrhyme-penalty-number` | 否 | `10` | 最大覆蓋距離懲罰數；vRhyme 還會結合樣本數限制 |
| `--vrhyme-refine-members` | 否 | `4` | 成員數達到該值的候選 bin 執行細化 |
| `--vrhyme-keep-circular` | 否 | 關閉 | 保留環狀/完整序列參與分箱 |
| `--vrhyme-prefix` | 否 | `vRhyme_#__` | 分箱序欄名前綴；必須包含 `#` 作為 bin 編號占位符 |
| `--vrhyme-speed` | 否 | 關閉 | 允許數值庫使用額外 CPU 執行緒，可能超過 `--threads` |
| `--catalog-linker-length` | 否 | `10` | 單記錄分析目錄中連線同一 vMAG contig 的短 N 間隔；用於 MMseqs2 及常規下游 |
| `--checkv-linker-length` | 否 | `1500` | CheckV 專用目錄中連線同一 vMAG contig 的長 N 間隔 |
| `--dry-run` | 否 | 關閉 | 輸出執行計畫，不建立結果 |
| `--resume` | 否 | 關閉 | 相同輸入、環境和參數下續跑 |
| `--force` | 否 | 關閉 | 清理該模組管理的舊結果後重新執行 |
| `--help`, `-h` | 否 | — | 顯示完整英文幫助 |

獨立子指令保留 vRhyme 官方預設的 `--vrhyme-max-redundant-proteins 50`，並開放高級調節項。主流程採用更保守的 `5`，用於降低高蛋白冗餘 vMAG 進入最終目錄的風險；NCLDV 等特殊資料可使用獨立子指令調高該閾值。

## 輸出目錄

```text
06_virus_binning/
├── virus_binning_run.json
├── vrhyme_results/                    # 完整原始 vRhyme 輸出
├── vRhyme_best_bins.membership.tsv    # 固定名稱的最佳 bin 成員表
├── vRhyme_best_bins.summary.tsv       # 固定名稱的最佳 bin 彙整表
├── vRhyme_best_bins_fasta/            # 固定名稱的最佳 bin FASTA 目錄
├── vRhyme_binning_summary.tsv         # MetaVirome 輸出核驗摘要
├── viral_genome_catalog.fasta         # 短連線的單記錄分析目錄
├── viral_genome_catalog_checkv.fasta  # 1500-N 的 CheckV 專用目錄
├── viral_genome_catalog_genomes/      # 每個病毒基因組一個 FASTA；vMAG 保留多 contig
├── viral_genome_catalog.membership.tsv
├── viral_genome_catalog.summary.tsv
├── viral_contig_mapping/              # main-run 的分箱專用 BAM
└── logs/
    ├── virus_binning.log
    ├── vrhyme.log
    ├── publish_vrhyme.log
    └── 每一步對應的 .log.json
```

`contigs` 模式以 `viral_genome_catalog_genomes/` 作為不人為連線 contig 的標準基因組目錄，同時發布兩個明確分工的單記錄表示：10-N 短連線目錄用於 MMseqs2 分群及常規下游，1500-N 長連線目錄只用於 CheckV。最終 vOTU 代表確定後，MetaVirome 會按 ID 從長連線目錄中抽取同一批代表，再進行最終 CheckV。所有未進入 bin 的病毒 contig 均保留為單序列病毒。`votus` 快速模式只發布 vRhyme 結果，不重複建置病毒基因組目錄。

如果 vRhyme 正常退出但沒有形成多-contig bin，MetaVirome 只有在官方 `log_vRhyme_*.log` 中找到明確的零分箱證據後，才會記錄 zero-bin 結果並保留全部輸入病毒；“退出碼為 0 但沒有結果和明確日誌證據”會按錯誤處理，避免掩蓋中斷或異常。
