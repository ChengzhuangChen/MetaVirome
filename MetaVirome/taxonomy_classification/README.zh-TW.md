# votus-tax-classification 子指令

[简体中文](README.md) · **繁體中文** · [專案首頁](../../README.zh-TW.md)

輸出目錄：`-o` 預設指定結果根目錄，自動添加 `03_taxonomy_classification/`；已指定標準模組目錄則直接使用。
已有執行記錄的舊目錄保留原配置。詳見[輸出目錄與零結果說明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.zh-TW.md)。

`MetaVirome run votus-tax-classification` 對 `votus-cluster` 產生的
`vOTUs.fasta` 進行病毒分類學註解。

推薦輸入和輸出路徑：

```text
/使用者自定義輸出根目錄/
├── 02_votus_cluster/vOTUs.fasta
└── 03_taxonomy_classification/
```

獨立執行時，`-o` 預設是結果根目錄，自動追加 `03_taxonomy_classification/`；
已經以該標準目錄名結尾的路徑不會重複嵌套。

## 兩種執行模式

### integrated：MetaVirome 多證據模式

這是預設模式，也是 `MetaVirome main-run` 使用的固定模式。處理步驟為：

1. 使用最新版 geNomad `annotate` 對 `vOTUs.fasta` 預測蛋白，同時產生 geNomad
   分類證據；
2. 使用 DIAMOND 將預測蛋白比對到 NCBI RefSeq viral protein 資料庫；
3. 使用 HMMER 搜尋 marker VOG；
4. vConTACT3 3.1.6 讀取原始 vOTU 核酸序列，使用 v230 參考庫的 prokaryotes 子集預測分類；
5. 由 MetaVirome 自己的證據引擎統一標準化和選擇分類結果。

本頁列出的高級參數供獨立子指令靈活調整；`main-run` 不會自動採用使用者曾在獨立
執行中使用的高級設定，而是繼續使用固定的預設參陣列合。

預設選擇規則：

- 優先選擇能夠註解到更低分類等級的證據；
- 只有最低註解等級相同時，才按
  `refseq,vog,vcontact3,genomad` 的預設順序決勝；
- 使用者可透過 `--evidence-priority` 修改平級證據順序；
- 所有輸入 vOTU 都會出現在最終表中，沒有可靠證據的序列明確標記為
  `Unclassified`。

### integrated 預設證據規則

| 證據來源 | 預設產生與篩選規則 | 產生分類證據的條件 |
|---|---|---|
| RefSeq | DIAMOND `E-value≤1e-5`、query coverage≥50%、subject coverage≥50%，每個蛋白只採用最高 bit score 命中。 | 至少 30% 的 vOTU 蛋白具有最佳命中，且出現頻率最高的完整譜系占有效命中的比例不低於 50%。最高頻譜系並列時不強行分類。 |
| marker VOG | HMMER 報告閾值 `0.01`；只保留 `E-value≤1e-5` 且 full-sequence bit score≥40 的命中；每個蛋白採用 bit score 最高、E-value 更低的 marker。 | 對一個 vOTU 的有效 marker 譜系執行 plurality；最高票並列時不強行分類。VOG 譜系預設最多到 family，genus 和 species 填寫為 `NA`。 |
| vConTACT3 | 讀取 `final_assignments.csv` 的 `Genome`、`Reference` 和各級 `*_prediction` 欄位。 | 僅採用與輸入 ID 匹配的查詢記錄。保留明確命名的等級，跳過亞科，未提供的等級填 `NA`。 |
| geNomad | 執行目前 `genomad annotate`，預設 sensitivity 4.2、E-value `1e-3`。 | geNomad 給出非空分類譜系。預設限制到 family；啟用 lenient taxonomy 後可提供更低等級。 |

最終整合不進行跨方法投票。每個 vOTU 先比較四類證據的最低非 `NA` 等級，選擇
能夠到達最深分類等級的證據；只有深度完全相同才使用 `--evidence-priority`。
預設平級順序為 `refseq,vog,vcontact3,genomad`。這種處理避免較淺的高優先級證據
覆蓋更具體的分類結果。

為了保證結果可重複，RefSeq/VOG 最高頻譜系並列或同一 cluster 的參考譜系不一致
時不發布該來源的證據；如果同一個輸入 vOTU 被多個 cluster 傳播出互相衝突的譜系，
工作流會明確回報錯誤而不是靜默選擇。原始證據仍儲存在步驟輸出和日誌中。

### genomad：geNomad 單方法模式

該模式只執行官方 `genomad annotate`：

```bash
genomad annotate INPUT OUTPUT MetaVirome_db/geNomad_db \
    --threads THREADS \
    --splits 0 \
    --sensitivity 4.2 \
    --evalue 1e-3
```

隨後由 MetaVirome 將 geNomad 的 `*_taxonomy.tsv` 轉換為相同的標準結果表。
該模式不會執行 DIAMOND、HMMER 或 vConTACT3，因此只要求
`Virome-geNomad` 環境和 `geNomad_db`。
在 `-m genomad` 下顯式提供 RefSeq、marker VOG 或
`--evidence-priority` 參數會立即回報錯誤，避免參數被靜默忽略。

## 基本參數

| 參數 | 必須 | 預設值 | 說明 |
|---|---:|---|---|
| `--input_votus`, `--input-votus`, `--input`, `-i` | 是 | — | 輸入 `vOTUs.fasta`。 |
| `--output_dir`, `--out`, `-o` | 是 | — | 結果根目錄；自動追加 `03_taxonomy_classification/`，已指定標準模組目錄則直接使用。 |
| `--method`, `--methods`, `-m` | 否 | `integrated` | `integrated` 或 `genomad`。 |
| `--threads`, `-t` | 否 | `8` | 並行執行緒數。 |
| `--db_dir`, `--db`, `-d` | 是 | — | `MetaVirome_db` 根目錄。 |
| `--conda_env_dir`, `-c` | 是 | — | MetaVirome Conda 環境根目錄。 |
| `--dry-run` | 否 | 關閉 | 顯示完整指令計畫，不執行外部軟體。 |
| `--resume` | 否 | 關閉 | 輸入和全部參數一致時續跑。 |
| `--force` | 否 | 關閉 | 清理本模組管理的舊結果並重新執行。 |
| `--help`, `-h` | 否 | — | 顯示英文詳細幫助。 |

## geNomad 參數

以下參數同時服務於兩種模式，因為 integrated 模式也使用 geNomad 產生統一蛋白
輸入和一類分類證據。

| 參數 | 預設值 | 說明 |
|---|---|---|
| `--genomad-splits` | `0` | marker 資料庫分塊數；增大可降低記憶體占用，但執行更慢。 |
| `--genomad-sensitivity` | `4.2` | geNomad 內部 MMseqs2 marker 搜尋靈敏度。 |
| `--genomad-evalue` | `1e-3` | geNomad marker 搜尋最大 E-value。 |
| `--genomad-lenient-taxonomy` | 關閉 | 允許 geNomad 註解到 family 以下等級。 |
| `--genomad-full-ictv-lineage` | 關閉 | 請求包含 subrealm、subfamily 等隱藏等級的完整 ICTV 譜系。MetaVirome 會提取八個主等級寫入標準表。 |
| `--genomad-use-minimal-db` | 關閉 | 使用更小的 marker 資料庫；速度更快但靈敏度降低。 |
| `--genomad-cleanup` | 關閉 | 完成後刪除 geNomad 中間檔案。 |
| `--genomad-verbose`, `--genomad-quiet` | `verbose` | 開啟或關閉 geNomad 自身的執行資訊；MetaVirome 步驟日誌始終保留。 |

這些參數對應最新版 geNomad `annotate` 的目前官方參數。啟用完整 ICTV 譜系時，
原始 geNomad 表仍會完整保留；MetaVirome 根據 geNomad 官方等級順序提取 realm、
kingdom、phylum、class、order、family、genus 和 species，避免 subrank 發生列錯位。

## integrated 模式參數

下表參數僅在 `-m integrated` 時影響 RefSeq、VOG 或證據整合。
`-m genomad` 不會啟動這些工具。

| 參數 | 預設值 | 說明 |
|---|---|---|
| `--refseq-evalue` | `1e-5` | DIAMOND 最大 E-value。 |
| `--refseq-query-cover` | `50` | DIAMOND 最低 query 覆蓋百分比。 |
| `--refseq-subject-cover` | `50` | DIAMOND 最低 subject 覆蓋百分比。 |
| `--refseq-max-targets` | `10000` | 每條蛋白最多報告的目標數。 |
| `--refseq-sensitivity` | `default` | DIAMOND 靈敏度預設：`default`、`faster`、`fast`、`mid-sensitive`、`sensitive`、`more-sensitive`、`very-sensitive` 或 `ultra-sensitive`。 |
| `--refseq-min-identity` | 未設定 | DIAMOND 最低氨基酸一致性百分比。 |
| `--refseq-top` | 未設定 | 保留與最佳 bit score 相差指定百分比以內的命中；設定後替代 `--refseq-max-targets`。 |
| `--refseq-block-size` | DIAMOND 預設 | DIAMOND block size；減小通常可降低記憶體需求。 |
| `--refseq-index-chunks` | DIAMOND 預設 | DIAMOND seed index 分塊數；較少分塊通常更快但更耗記憶體。 |
| `--refseq-matrix` | `BLOSUM62` | DIAMOND 氨基酸評分矩陣。 |
| `--refseq-min-protein-fraction` | `0.30` | 一個 vOTU 中至少有多少比例的蛋白具有 RefSeq 最佳命中。 |
| `--refseq-min-consensus` | `0.50` | RefSeq 命中結果中主導譜系的最低支援比例。 |
| `--vog-report-evalue` | `0.01` | HMMER 報告閾值。 |
| `--vog-hit-evalue` | `1e-5` | MetaVirome 保留 marker VOG 命中的最大 E-value。 |
| `--vog-min-bitscore` | `40` | marker VOG 命中的最低 full-sequence bit score。 |
| `--vog-max-sensitivity` | 關閉 | 使用 HMMER `--max`，提高靈敏度但會顯著降低速度。 |
| `--vog-disable-bias-filter` | 關閉 | 使用 HMMER `--nobias` 關閉 composition-bias filter。 |
| `--evidence-priority` | `refseq,vog,vcontact3,genomad` | 最低註解等級相同時的證據優先順序。 |

RefSeq 證據要求“蛋白命中比例”和“主導譜系比例”同時達到閾值。發生主導譜系
並列時不強行分類。marker VOG 同票並列時同樣不產生該類證據。vConTACT3 返回多個候選（以 `|` 分隔）、未分類或 `novel_*` 臨時標簽時，只保留該等級以上已解析的分類。原始表保留所有預測，供後續核對。

## 環境和資料庫

```text
MetaVirome_conda_environments/
├── Virome-Tax/
├── Virome-vConTACT3/
└── Virome-geNomad/

MetaVirome_db/
├── Tax_db/
│   ├── NCBI_RefSeq_viral.dmnd
│   ├── pro2ictv_8_rank_tax.txt
│   ├── marker_VOG.hmm
│   └── VOG_marker_table.txt
├── vConTACT3_db/
│   ├── 230.json
│   └── v230/
└── geNomad_db/
```

環境安裝和資料庫準備見[安裝說明](../../docs/INSTALL.zh-TW.md#vcontact3)。單獨使用 geNomad 時無需安裝 vConTACT3。

## 使用範例

預設 integrated 模式：

```bash
MetaVirome run votus-tax-classification \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/03_taxonomy_classification \
    -t 20 \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

高靈敏度 integrated 範例：

```bash
MetaVirome run votus-tax-classification \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/03_taxonomy_classification \
    -m integrated \
    --refseq-sensitivity very-sensitive \
    --refseq-min-identity 30 \
    --vog-max-sensitivity \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

geNomad 單方法：

```bash
MetaVirome run votus-tax-classification \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/03_taxonomy_classification \
    -m genomad \
    --genomad-splits 8 \
    --genomad-lenient-taxonomy \
    --genomad-full-ictv-lineage \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments
```

## 主要輸出

```text
03_taxonomy_classification/
├── 01_genomad_annotation/
│   ├── genomad_output/
│   ├── vOTU.Taxonomy.raw.tsv
│   ├── vOTUs.proteins.faa
│   └── vOTUs.protein_to_votu.csv
├── 02_protein_evidence/               # 僅 integrated
│   ├── refseq/viral_refseq.diamond.tsv
│   └── vog/marker_vog.hmmsearch.tblout
├── 03_gene_sharing_network/           # 僅 integrated
│   ├── vcontact3_output/              # 上游原始輸出
│   └── final_assignments.csv          # 整合步驟讀取的副本
├── logs/
├── vOTU_taxonomy.tsv
├── vOTU_taxonomy_evidence.tsv
├── taxonomy_summary.tsv
└── taxonomy_classification_run.json
```

`vOTU_taxonomy.tsv` 包含：

- vOTU ID；
- realm、kingdom、phylum、class、order、family、genus、species 八個欄位；
- 標準化 taxonomy 字串；
- 最低已註解等級；
- 最終採用的證據來源及支援資訊；
- `Classified` 或 `Unclassified` 狀態。

`vOTU_taxonomy_evidence.tsv` 保留每個 vOTU 的全部可用證據，而不僅是最終被選擇的
證據，方便審計方法間差異。`taxonomy_summary.tsv` 彙整輸入數量、分類率、證據
覆蓋量、最終證據來源和最低註解等級。

## 輸出目錄重複使用和日誌

- 新分析使用空的新目錄；
- 完全相同的輸入和參數使用 `--resume`；
- 修改任何閾值、方法、資料庫或輸入後使用 `--force` 或新目錄；
- `--resume` 和 `--force` 不能同時使用。

續跑會驗證完整設定、輸入 FASTA SHA-256、所選資料庫目錄清單、Conda
`conda-meta` 包記錄、步驟狀態和全部步驟輸出檔案的 SHA-256。
每一步均有英文 `.log` 和 `.log.json` 記錄；工作流總日誌為
`logs/taxonomy_classification.log`。某一步失敗或輸出發生變化時不會重複使用為已完成結果。

## 呼叫軟體

- [geNomad](https://github.com/apcamargo/genomad)
- [DIAMOND](https://github.com/bbuchfink/diamond)
- [HMMER](https://github.com/EddyRivasLab/hmmer)
- [vConTACT3](https://vcontact3.readthedocs.io/) · [參考庫 v230](https://doi.org/10.5281/zenodo.15598380)
