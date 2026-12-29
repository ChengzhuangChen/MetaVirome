# votus-lifestyle-prediction 子指令

[简体中文](README.md) · **繁體中文** · [專案首頁](../../README.zh-TW.md)

輸出目錄：`-o` 預設指定結果根目錄，自動添加 `04_lifestyle_prediction/`；已指定標準模組目錄則直接使用。
已有執行記錄的舊目錄保留原配置。詳見[輸出目錄與零結果說明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.zh-TW.md)。

`MetaVirome run votus-lifestyle-prediction` 對 `votus-cluster` 產生的
`vOTUs.fasta` 進行病毒生活型態預測。獨立執行時，`-o` 預設是結果根目錄，自動追加 `04_lifestyle_prediction/`；
主流程使用：

```text
/使用者自定義輸出根目錄/
├── 02_votus_cluster/vOTUs.fasta
└── 04_lifestyle_prediction/
```

## 兩種方法

### DeePhage

`-m deephage`（別名 `-m dp`）是預設方法，也是 `MetaVirome main-run` 的固定
預設方法。執行環境為：

```text
MetaVirome_conda_environments/Virome-DeePhage
```

MetaVirome 已集成純 Python DeePhage 推理邏輯，直接呼叫四個原始 Keras 模型，
不依賴 MATLAB 或 MATLAB Runtime。預設參數來自參考指令碼：

- cutoff：`0.4`
- batch size：`128`
- 每處理 `1000` 條序列報告一次進度
- 數學庫執行緒數使用 `--threads`

`cutoff=0.4` 對應：

| DeePhage score | 輸出類別 |
|---|---|
| `score <= 0.3` | `temperate` |
| `0.3 < score < 0.5` | `uncertain_temperate` |
| `0.5 <= score < 0.7` | `uncertain_virulent` |
| `score >= 0.7` | `virulent` |

四個模型檔案已經隨 MetaVirome 原始碼內建在：

```text
MetaVirome/lifestyle_prediction/deephage_models/
```

目錄中包含：

```text
100_400_all_train_model.h5
400_800_all_train_model.h5
800_1200_all_train_model.h5
1200_1800_all_train_model.h5
```

使用者無需另外下載、安裝、複製模型或指定模型目錄。MetaVirome 會自動解析上述
原始碼內目錄，並預設依據同目錄的 `SHA256SUMS` 驗證四個模型的 SHA-256。

### PhaTYP

`-m phatyp`（別名 `-m pt`）透過最新版 PhaBOX2 呼叫 PhaTYP：

```bash
phabox2 \
    --task phatyp \
    --contigs vOTUs.fasta \
    --outpth 01_phatyp/phabox2_output \
    --dbdir MetaVirome_db/phabox2_db \
    --threads 8 \
    --len 5000
```

對應資源：

```text
MetaVirome_conda_environments/Virome-PhaBOX2/
MetaVirome_db/phabox2_db/
```

PhaTYP 主要用於原核病毒。預設 `--phatyp-min-length 5000`。低於該閾值的輸入
vOTU 即使未由 PhaTYP 輸出，也會保留在 MetaVirome 規範結果中，並標記為
`below_minimum_length`；達到閾值卻缺少結果時，流程會失敗，防止靜默丟失序列。

PhaBOX2 官方說明 PhaTYP 沒有額外的任務專用參數，只使用通用參數。MetaVirome
因此只開放確實會作用於 PhaTYP 的通用設定：

- `--phatyp-proteins`：傳入已經預測好的蛋白 FASTA，對應 PhaBOX2 `--proteins`；
- `--phatyp-midfolder`：指定 PhaBOX2 intermediate 子目錄，對應 `--midfolder`；
- `--phatyp-protein-coverage`：設定 PhaTYP DIAMOND query/subject coverage，
  對應原始碼實際使用的 `--cov`；
- `--phatyp-min-length` 和 `--threads`：分別對應 `--len` 和 `--threads`。

官方 PhaBOX2 v2.2 的 `--len` 預設值是 `3000`，但 MetaVirome 按本專案參考指令碼
繼續使用 `5000`，從而保持獨立子指令和未來主流程行為一致。未設定
`--phatyp-protein-coverage` 時不顯式傳遞 `--cov`，由 PhaBOX2 使用其預設值 `50`。
預計算蛋白 ID 應遵循 PhaBOX2 使用的 `<contig_id>_<orf_id>` 形式，程式透過最後
一個底線把蛋白對應回 contig。蛋白 FASTA 可以包含來自其他 contig 的額外記錄，
但至少必須有一條蛋白能夠對應到本次輸入的 vOTU；否則 MetaVirome 會在啟動
PhaBOX2 前回報錯誤。`--phatyp-midfolder` 不能使用 `final_prediction`、
`filtered_contigs.fa` 或它們的子路徑，避免中間檔案覆蓋 PhaBOX2 的正式結果。

MetaVirome 會自動尋找包含序列 ID 和 lifestyle 列的 PhaTYP 結果表。如果某個
PhaBOX2 版本產生多份候選表，可透過 `--phatyp-result-file` 明確指定。

## 參數

| 參數 | 必須 | 預設值 | 說明 |
|---|---:|---:|---|
| `--input_votus`, `--input-votus`, `--input`, `-i` | 是 | — | `votus-cluster` 產生的 `vOTUs.fasta`。 |
| `--output_dir`, `--out`, `-o` | 是 | — | 結果根目錄；自動追加 `04_lifestyle_prediction/`，已指定標準模組目錄則直接使用。 |
| `--method`, `--methods`, `-m` | 否 | `deephage` | `deephage/dp` 或 `phatyp/pt`。 |
| `--threads`, `-t` | 否 | `8` | DeePhage 數學庫執行緒或 PhaTYP 執行緒。 |
| `--db_dir`, `--db`, `-d` | 僅 PhaTYP | — | MetaVirome 資料庫根目錄；PhaTYP 自動使用 `phabox2_db`，DeePhage 不需要該參數。 |
| `--conda_env_dir`, `-c` | 是 | — | MetaVirome Conda 環境根目錄。 |
| `--deephage-cutoff` | 否 | `0.4` | 以 0.5 為中心的不確定區間寬度，範圍 `[0,1)`。 |
| `--deephage-batch-size` | 否 | `128` | Keras 推理 batch size。 |
| `--deephage-strict-bases` | 否 | 關閉 | 遇到未識別堿基時失敗；預設按原邏輯編碼為全零行。 |
| `--deephage-progress-every` | 否 | `1000` | 每 N 條序列記錄進度；`0` 關閉。 |
| `--deephage-verify-checksums` | 否 | 開啟 | 存在 `SHA256SUMS` 時驗證模型。 |
| `--deephage-skip-checksums` | 否 | — | 關閉模型驗證。 |
| `--phatyp-min-length` | 否 | `5000` | 傳給 PhaBOX2 `--len` 的最短長度，最低 `1000`。 |
| `--phatyp-proteins` | 否 | — | 可選的預計算蛋白 FASTA；ID 使用 `<vOTU_ID>_<ORF_ID>`，且至少一條須匹配輸入 vOTU。 |
| `--phatyp-midfolder` | 否 | PhaBOX2 預設值 | PhaBOX2 輸出目錄下的安全相對 intermediate 路徑；不能占用正式結果路徑。 |
| `--phatyp-protein-coverage` | 否 | PhaBOX2 預設 `50` | PhaTYP DIAMOND query 和 subject coverage 百分比，範圍 `0–100`。 |
| `--phatyp-result-file` | 否 | 自動識別 | 指定 PhaTYP 結果表。 |
| `--phatyp-runtime-check` | 否 | 開啟 | 執行前檢查 torch/transformers 相容性。 |
| `--phatyp-skip-runtime-check` | 否 | — | 跳過相容性檢查。 |
| `--dry-run` | 否 | 關閉 | 只顯示執行計畫。 |
| `--resume` | 否 | 關閉 | 對完全相同的設定續跑。 |
| `--force` | 否 | 關閉 | 刪除本模組管理的結果並重跑。 |

方法專用參數只能與對應方法一起使用。例如，`-m phatyp` 不能同時提供
`--deephage-cutoff`。

## 使用範例

主流程預設等價的 DeePhage 方法：

```bash
MetaVirome run votus-lifestyle-prediction \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/04_lifestyle_prediction \
    -m deephage \
    -t 8 \
    -c /path/to/MetaVirome_conda_environments
```

PhaTYP 方法：

```bash
MetaVirome run votus-lifestyle-prediction \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/04_lifestyle_prediction \
    -m phatyp \
    -t 20 \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments \
    --phatyp-min-length 5000
```

使用預計算蛋白並調整 PhaTYP 蛋白比對覆蓋率：

```bash
MetaVirome run votus-lifestyle-prediction \
    -i /path/to/02_votus_cluster/vOTUs.fasta \
    -o /path/to/04_lifestyle_prediction \
    -m phatyp \
    -t 20 \
    -d /path/to/MetaVirome_db \
    -c /path/to/MetaVirome_conda_environments \
    --phatyp-proteins /path/to/vOTUs_proteins.faa \
    --phatyp-midfolder phatyp_intermediate \
    --phatyp-protein-coverage 65
```

## 輸出

```text
04_lifestyle_prediction/
├── lifestyle_prediction_run.json
├── 01_deephage/                       # DeePhage 方法
│   └── deephage_prediction.csv
├── 01_phatyp/                         # PhaTYP 方法
│   ├── phabox2_output/
│   └── phatyp_prediction.raw.tsv
├── vOTU_lifestyle.tsv
├── lifestyle_summary.tsv
└── logs/
    ├── lifestyle_prediction.log
    ├── deephage.log 或 phatyp.log
    ├── deephage.log.json 或 phatyp.log.json
    ├── publish_lifestyle.log
    └── publish_lifestyle.log.json
```

`vOTU_lifestyle.tsv` 包含：`votu_id`、`length`、`lifestyle`、`score`、
`method`、`status` 和 `raw_label`。所有輸入 vOTU 都會保留。

## 輸出目錄重複使用

- 新任務不添加 `--resume` 或 `--force`；
- 輸入、資源指紋和全部參數一致時使用 `--resume`；
- 修改任何設定後使用 `--force` 或新的輸出目錄；
- 續跑會比較步驟記錄、Conda 包記錄、PhaBOX2 資料庫清單、內建模型 SHA-256
  和輸出檔案 SHA-256；
- 上游步驟需要重跑時，其全部下游結果會自動重建。

## 專案與授權

- [DeePhage](https://github.com/shufangwu/DeePhage)
- [PhaBOX2](https://github.com/KennthShang/PhaBOX)

DeePhage 衍生程式碼和模型繼續遵循其原始 LGPL-3.0 授權，詳情見
`DEEPPHAGE_NOTICE.md`。
