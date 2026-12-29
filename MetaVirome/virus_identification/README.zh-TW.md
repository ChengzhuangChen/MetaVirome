# virus-identification

[简体中文](README.md) · **繁體中文** · [專案首頁](../../README.zh-TW.md)

輸出目錄：`-o` 預設指定結果根目錄，自動添加 `01_virus_identification/`；已指定標準模組目錄則直接使用。
已有執行記錄的舊目錄保留原配置。詳見[輸出目錄與零結果說明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.zh-TW.md)。

使用 VIBRANT、VirSorter2 和 geNomad 從組裝 contigs 中鑑定病毒序列。
命令列中的 `MetaVirome run virus-identification --help` 和 `-h` 提供完整英文
參數說明；本 README 保持中文，便於專案安裝和分析邏輯說明。

## 指令

```bash
MetaVirome run virus-identification \
    --input_contigs /path/to/contigs.fasta \
    --output_dir /path/to/01_virus_identification \
    --methods all \
    --len 5000 \
    --threads 20 \
    --db_dir /path/to/MetaVirome_db \
    --conda_env_dir /path/to/MetaVirome_conda_environments
```

| 參數 | 預設值 | 說明 |
|---|---|---|
| `--input_contigs`, `-i` | 必需 | 輸入 `.fa` 或 `.fasta` contigs |
| `--output_dir`, `-o` | 必需 | 模組輸出目錄 |
| `--methods`, `--method`, `-m` | `all` | `all`、`int`、`un`、`vb`、`vs2` 或 `gn` |
| `--len`, `-len`, `-l` | `5000` | 三個工具統一使用的最短 contig 長度；最低 `1000` bp |
| `--threads`, `-t` | `8` | 每個工具的執行緒數 |
| `--db_dir`, `-d` | 必需 | `MetaVirome_db` 根目錄 |
| `--conda_env_dir`, `-c` | 必需 | 獨立 Conda 環境上級目錄 |
| `--virsorter-min-score` | `0.5` | VirSorter2 最低評分 |
| `--resume` | 關閉 | 相同設定續跑，並跳過已經確認完成的步驟 |
| `--force` | 關閉 | 清理該模組管理的舊結果後從頭執行 |
| `--dry-run` | 關閉 | 只顯示所有 `conda run` 指令 |

## 輸出目錄與續跑策略

預設只允許使用新的輸出目錄或不含 MetaVirome 模組結果的目錄。如果目錄中已經
存在一次 `virus-identification` 的結果，使用者必須明確選擇一種策略：

- `--resume`：僅當分析參數、輸入路徑、輸入檔案 SHA-256、所選資料庫目錄清單和
  Conda `conda-meta` 包記錄均與上次記錄一致時允許續跑；步驟記錄必須為
  `completed`，且目前全部輸出檔案的大小和 SHA-256
  必須與步驟完成時一致，才會跳過該步驟；任一上游步驟需要重跑時，其步驟目錄和
  全部下游步驟目錄都會在重建前安全清理；
- `--force`：刪除 `input/`、`VIBRANT/`、`VirSorter2/`、`geNomad/`、
  `consensus/`、`logs/` 和舊執行記錄，然後從頭執行。輸出目錄中的其他使用者檔案
  不會被刪除；
- `--resume` 與 `--force` 不能同時使用。

每次執行的整體狀態和完整參數儲存在
`virus_identification_run.json`。如果修改了 `--len`、軟體閾值、鑑定方法或輸入
檔案，應使用新的輸出目錄或顯式使用 `--force`。

如果上一次執行中 VIBRANT 目錄不完整且缺少目標 FASTA，MetaVirome 不會向這個
目錄繼續追加內容，而是要求使用者使用 `--force` 安全地重新開始。

## 資料庫自動解析

使用者只需要把 `--db_dir` 指向統一資料庫根目錄：

```text
/path/to/MetaVirome_db/
├── VIBRANT_db/
│   ├── databases/
│   └── files/
├── VirSorter2_db/
└── geNomad_db/
```

MetaVirome 自動把三個工具分別連線到上述目錄。VirSorter2 會顯式執行
`--db-dir /path/to/MetaVirome_db/VirSorter2_db`，不依賴使用者主目錄中儲存的
VirSorter2 預設資料庫設定。資料庫下載、初始化和版本選擇由安裝教程負責，執行
流程只讀取這些已經準備好的目錄。

## 工具高級參數

這些參數只用於獨立指令 `MetaVirome run virus-identification`。未提供時不會改變
主流程的指令碼預設行為。
如果目前 `--methods/-m` 沒有執行某個軟體，卻顯式提供了該軟體的高級參數，
指令會直接回報錯誤，不會靜默忽略該參數。

### VIBRANT

| 參數 | 預設值 | 說明 |
|---|---|---|
| `--vibrant-min-orfs` | VIBRANT 預設值 4 | scaffold 最少 ORF 數，不能小於 4 |
| `--vibrant-virome` | 關閉 | 輸入資料大部分預期為病毒時啟用 virome 模式 |
| `--vibrant-no-plot` | 關閉 | 跳過結果圖形產生 |

### VirSorter2

| 參數 | 預設值 | 說明 |
|---|---|---|
| `--virsorter-include-groups` | 工具預設值 | 英文逗號分隔的病毒組或自定義分類器名稱 |
| `--virsorter-provirus-off` | 關閉 | 跳過前病毒步驟以縮短執行時間 |
| `--virsorter-max-orf-per-seq` | 不設定 | 長序列 ORF 抽樣上限；要求同時關閉前病毒步驟 |
| `--virsorter-prep-for-dramv` | 關閉 | 可選；啟用時產生並檢查 DRAM-v 相容檔案 |
| `--virsorter-keep-original-seq` / `--virsorter-trim-original-seq` | 保留 | 是否保留完整病毒預測的原始序列 |
| `--virsorter-remove-tmpdir` / `--virsorter-keep-tmpdir` | 刪除 | 是否刪除臨時目錄 |

VirSorter2 官方內建組包括 `dsDNAphage`、`NCLDV`、`RNA`、`ssDNA` 和
`lavidaviridae`。程式不限制這裡的名稱，以便使用使用者在 VirSorter2 中安裝的
自定義分類器。

### geNomad

| 參數 | 預設值 | 說明 |
|---|---|---|
| `--genomad-splits` | 不設定 | MMseqs2 搜尋拆分數；增大可降低記憶體占用 |
| `--genomad-taxonomy-mode` | `current-default` | `current-default` 或 `lenient` |
| `--genomad-filter-preset` | `tool-default` | 工具預設、嚴格或寬松的後分類過濾 |
| `--genomad-min-score` | 工具預設值 | 最低分類得分；不能與 conservative/relaxed 預設同時使用 |
| `--genomad-sensitivity` | 工具預設值 | MMseqs2 標記搜尋靈敏度 |
| `--genomad-restart` | 關閉 | 覆蓋已有中間結果 |
| `--genomad-disable-find-proviruses` | 關閉 | 跳過前病毒識別 |
| `--genomad-disable-nn-classification` | 關閉 | 跳過神經網路和聚合分類 |
| `--genomad-verbose` | 關閉 | 顯示 geNomad 日誌；原指令碼預設為 quiet |
| `--genomad-keep-intermediate` | 關閉 | 保留中間檔案；原指令碼預設為 cleanup |

MetaVirome 以最新版 geNomad 為目標。`current-default` 不傳遞額外 taxonomy
參數，使用 geNomad 目前預設行為；`lenient` 會添加 `--lenient-taxonomy`。
舊版本的 `--conservative-taxonomy` 已從 MetaVirome 中刪除。

`--genomad-filter-preset conservative` 控制的是結果過濾嚴格程度，並不是舊版
`--conservative-taxonomy` 的直接替代，因此主流程不會預設啟用它。

例如，在記憶體受限的伺服器上執行新版 geNomad：

```bash
MetaVirome run virus-identification \
    -i contigs.fasta -o virus_identification -m gn \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments \
    --genomad-filter-preset conservative \
    --genomad-splits 8
```

## main-run 預設值

`MetaVirome main-run` 使用 `main-run-defaults` profile：

- VIBRANT：不啟用 `-virome`、`-no_plot` 或自定義 ORF 閾值；
- VirSorter2：`--keep-original-seq --rm-tmpdir --min-score 0.5 ... all`；
- geNomad：最新版 `end-to-end` 預設 taxonomy，使用 `--quiet --cleanup`，後分類
  過濾採用工具預設值；
- `--len`、`--threads` 和鑑定方法仍以 main-run 使用者參數為準。

因此，新增高級參數不會隱式改變完整主流程。

## 方法邏輯

執行任一方法前，MetaVirome 都先在核心 `MetaVirome` 環境中按 `--len/-len/-l`
過濾原始 FASTA。VIBRANT、VirSorter2、geNomad 和最終集合計算使用同一個過濾後
的 FASTA，因此 `gn`、`un` 等模式也遵守相同的長度閾值。長度閾值最低為
`1000` bp，預設是 `5000` bp。

- `all`：執行 VIBRANT、VirSorter2 和 geNomad，至少兩種方法支援才保留；
- `int`：執行三個工具，僅保留 VIBRANT ∩ VirSorter2 ∩ geNomad 的嚴格交集；
- `un`：執行三個工具，保留 VIBRANT ∪ VirSorter2 ∪ geNomad 的聯集；
- `vb`：只執行 VIBRANT，所有 VIBRANT 預測進入最終集合；
- `vs2`：只執行 VirSorter2；
- `gn`：只執行 geNomad。

單工具模式分別產生 `vibrant_only.fasta`、`virsorter2_only.fasta` 或
`genomad_only.fasta`，同時仍產生供後續模組統一呼叫的
`consensus/final_virus_contigs.fasta`。

VirSorter2 不再使用 SIF/Apptainer，正式流程在
`Virome-VirSorter2` 環境中執行：

```bash
virsorter run \
    --keep-original-seq \
    --rm-tmpdir \
    -i contigs.fasta \
    -w output/pass \
    --min-length 5000 \
    --min-score 0.5 \
    -j 20 \
    --db-dir /path/to/MetaVirome_db/VirSorter2_db \
    all
```

## 共識對應

各工具結果先對應回原始 contig ID。支援以下常見標題變化：

- VirSorter2：`contig||full`、`contig||provirus...`；
- geNomad：`contig|provirus_...`、`contig_provirus_1`；
- VIBRANT：`contig_fragment_1`；
- 座標後綴：`contig|123-456`。

標題無法匹配時，使用完整序列 SHA-256 匹配作為兜底。無法對應的預測不會
靜默丟棄，而是記錄到 `unmatched_prediction_headers.tsv`。如果某個非空預測
FASTA 中沒有任何記錄能夠對應回過濾後的輸入，流程會直接回報錯誤，提示檢查標題
格式。VIBRANT 啟動前，MetaVirome 會驗證輸入為非空的 IUPAC 核酸 FASTA，並
拒絕 VIBRANT 不相容的、包含 `fragment` 的輸入序列標題。只有輸入驗證通過、
執行日誌不含明確錯誤且 VIBRANT 明確報告 `No phages found` 時，MetaVirome 才會
產生合法的空結果 FASTA，讓其他工具和集合計算繼續執行。非法核酸字元、空序列、
不相容標題或 VIBRANT 錯誤日誌都會使該步驟失敗，不會再被誤判成零命中。

## 日誌和錯誤診斷

執行日誌統一使用英文，便於使用者搜尋軟體官方回報錯誤和在 GitHub issue 中提供資訊。

- `logs/virus_identification.log`：總流程日誌。記錄完整設定和輸入 SHA-256、執行
  計畫、資料庫與 Conda 環境預檢、步驟開始/完成/跳過、失敗類型、Python traceback、
  復原執行建議和最終結果路徑；
- `logs/length_filter.log`、`VIBRANT.log`、`VirSorter2.log`、`geNomad.log` 和
  `consensus.log`：各步驟詳細日誌。記錄 UTC 開始與結束時間、主機平台、Conda
  環境、工作目錄、完整指令、外部軟體原始輸出、執行耗時、返回碼和預期輸出檢查；
- 每個步驟日誌旁邊的 `*.log.json`：機器可讀執行記錄，包含狀態、指令、返回碼、
  耗時、缺失輸出以及已產生檔案的大小和修改時間；
- `virus_identification_run.json`：整個模組的執行狀態和設定記錄。

指令失敗時，終端機會顯示簡短英文錯誤並指向總流程日誌。應先查看
`virus_identification.log` 最後的 `ERROR` 區域，再開啟其中指出的最近步驟日誌。
使用 `--resume` 時，總流程日誌會追加本次續跑記錄；使用 `--force` 時，模組管理的
舊日誌會和舊結果一起清理。

## 輸出

```text
01_virus_identification/
├── virus_identification_run.json
├── input/
│   ├── contigs_min_5000bp.fasta
│   └── length_filter_summary.tsv
├── VIBRANT/
├── VirSorter2/
│   └── pass/
│       ├── final-viral-combined.fa
│       └── for-dramv/                    # 僅啟用 --virsorter-prep-for-dramv
│           ├── final-viral-combined-for-dramv.fa
│           └── viral-affi-contigs-for-dramv.tab
├── geNomad/
├── consensus/
│   ├── final_virus_contigs.fasta
│   ├── consensus_2of3.fasta             # -m all
│   ├── consensus_2of3.ids.txt            # -m all
│   ├── intersection_3of3.fasta           # -m int
│   ├── intersection_3of3.ids.txt          # -m int
│   ├── union_1of3.fasta                    # -m un
│   ├── union_1of3.ids.txt                  # -m un
│   ├── vibrant_only.fasta                   # -m vb
│   ├── virsorter2_only.fasta                # -m vs2
│   ├── genomad_only.fasta                   # -m gn
│   ├── virus_method_support.tsv
│   ├── set_relationship_summary.tsv
│   └── unmatched_prediction_headers.tsv
└── logs/
    ├── virus_identification.log
    ├── length_filter.log
    ├── length_filter.log.json
    ├── VIBRANT.log
    ├── VIBRANT.log.json
    ├── VirSorter2.log
    ├── VirSorter2.log.json
    ├── geNomad.log
    ├── geNomad.log.json
    ├── consensus.log
    └── consensus.log.json
```

後續流程統一使用 `consensus/final_virus_contigs.fasta`。
每次只產生目前模式對應的一套篩選 FASTA；`final_virus_contigs.fasta` 始終
指向目前模式的最終結果。

## 官方參數參考

- [AnantharamanLab/VIBRANT](https://github.com/AnantharamanLab/VIBRANT)
- [jiarong/VirSorter2](https://github.com/jiarong/VirSorter2)
- [apcamargo/genomad](https://github.com/apcamargo/genomad)
