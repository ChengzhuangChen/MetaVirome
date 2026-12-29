# votus-host-prediction：vOTU 宿主預測

[简体中文](README.md) · **繁體中文** · [專案首頁](../../README.zh-TW.md)

輸出目錄：`-o` 預設指定結果根目錄，自動添加 `09_votus_host_prediction/`；已指定標準模組目錄則直接使用。
已有執行記錄的舊目錄保留原配置。詳見[輸出目錄與零結果說明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.zh-TW.md)。

`MetaVirome run votus-host-prediction` 用於預測分群後 vOTU 的細菌或古菌宿主。推薦輸入 `MetaVirome run votus-cluster` 產生的 `vOTUs.fasta`，也支援使用者自行準備的 `.fa`、`.fna` 或 `.fasta` 檔案。

## 軟體選擇

- `--method iphop`：預設方法，也是 `MetaVirome main-run` 的預設宿主預測流程。
- `--method phabox2`：可選的 PhaBOX2/CHERRY 相容流程，保留原有的蛋白相似性、AAI、CRISPR、前噬菌體、tRNA 和 k-mer 參數。

MetaVirome 只接收資料庫根目錄和 Conda 環境根目錄，然後自動解析：

```text
<CONDA_ENV_DIR>/Virome-iPHoP    # iPHoP
<DB_DIR>/iPHoP_db                  # iPHoP 資料庫

<CONDA_ENV_DIR>/Virome-CHERRY             # PhaBOX2/CHERRY
<DB_DIR>/cherry_db                 # PhaBOX2 資料庫

<CONDA_ENV_DIR>/Virome-GTDB-Tk            # 自動 MAG 增強模式
<DB_DIR>/GTDB_R232_db              # GTDB-Tk R232 資料庫
```

使用者在指令中只需提供 `<DB_DIR>` 和 `<CONDA_ENV_DIR>`，無需直接寫子資料庫或具體環境路徑。

## iPHoP 預設流程

### 基礎模式

不提供 `--mag_dir` 時直接執行：

```text
iphop predict → 宿主屬級、基因組級和逐工具詳細結果
```

### MAG 增強模式

提供 `--mag_dir` 後，MetaVirome 按照 iPHoP 自定義宿主資料庫的邏輯執行：

```text
規範化 MAG 檔名並準備 .fasta 目錄
  → GTDB-Tk marker identify，判定 MAG 所屬域
  → 僅為存在合格 MAG 的域執行 de_novo_wf
  → iphop add_to_db
  → iphop predict
```

如果已經有合格的 GTDB-Tk `de_novo_wf` 輸出，可以用 `--iphop-gtdb-dir` 重複使用。該目錄必須包含至少一個 `gtdbtk.*.decorated.tree` 檔案。它不是 `classify_wf` 產生的 summary TSV。

自動建樹按域隔離輸出，真實非零返回碼會中止並記錄 failed，不會因另一域成功就記為完成。
沒有合格 MAG 的域記錄為 skipped。`metavirome_gtdbtk_denovo.json` 記錄每個 MAG 的納入、
排除及原因；發布到根目錄的樹和 `infer/` 中的 taxonomy 檔案必須配套。無 MAG 納入時失敗。
本次修正增加了宿主流程版本記錄，舊版結果不能直接以 `--resume` 作為新邏輯的已驗證結果；
請保留舊結果，並選擇新輸出目錄，或在確認後顯式使用 `--force` 重建。

純數字 MAG 檔名會自動增加 `MAG_` 前綴，其他不安全字元會轉換為底線。原始 MAG 不會被修改。

## 常用參數

| 參數 | 必須 | 預設值 | 說明 |
|---|---:|---:|---|
| `--input_votus`, `-i` | 是 | — | 分群後的 vOTU FASTA。 |
| `--output_dir`, `-o` | 是 | — | 本模組輸出目錄。 |
| `--db_dir`, `-d` | 是 | — | `MetaVirome_db` 根目錄。 |
| `--conda_env_dir`, `-c` | 是 | — | Conda 環境上級目錄。 |
| `--method` | 否 | `iphop` | `iphop` 或 `phabox2`。 |
| `--mode` | 否 | `auto` | 自動根據 `--mag_dir` 選擇 `basic` 或 `mag`。 |
| `--threads`, `-t` | 否 | `8` | 執行緒數。 |
| `--mag_dir` | 否 | — | 自定義 MAG FASTA 目錄；提供後進入 MAG 增強模式。 |
| `--dry-run` | 否 | 關閉 | 檢查資源並顯示計畫，不執行外部軟體。 |
| `--resume` | 否 | 關閉 | 僅在輸入、參數和資源一致時安全續跑。 |
| `--force` | 否 | 關閉 | 只清理本模組管理的結果後重新執行。 |

PhaBOX2 方法的 `--resume` 現在同時核對輸入、MAG/GTDB 輸入、資料庫目錄清單、Conda
包記錄及結果 TSV/JSON 的內容指紋。已完成結果內容變化或缺少舊輸出指紋時會拒絕續跑，
請使用新目錄或明確 `--force`；不會把“檔案存在”當作結果已驗證。重複成功續跑保留原完成記錄。
CRISPR 資料庫須有非空的 `.nhr/.nin/.nsq` 配套索引，不能只留下一個索引檔。

### iPHoP 參數

| 參數 | 必須 | 預設值 | 說明 |
|---|---:|---:|---|
| `--iphop-min-score` | 否 | `90` | 最終宿主報告最低分數，範圍 75–100。 |
| `--iphop-no-qc` / `--iphop-qc` | 否 | `--iphop-no-qc` | 是否跳過 iPHoP 輸入 QC；預設沿用原流程的 `--no_qc`。 |
| `--iphop-add-tsv-output` | 否 | 關閉 | 請求 iPHoP 的附加 TSV 輸出。 |
| `--iphop-debug` | 否 | 關閉 | 保留額外中間結果用於排錯。 |
| `--iphop-max-thread-wish` | 否 | — | 限制並行 WIsH 程式數，需要 iPHoP 1.4.2+；所附 1.4.1 環境不支援，會提前回報錯誤。 |
| `--iphop-single-thread-wish` | 否 | 關閉 | 以單程式方式執行 WIsH；不能與上一參數同時使用。 |
| `--iphop-gtdb-dir` | 否 | — | 已有的 GTDB-Tk `de_novo_wf` 輸出；僅 MAG 模式。 |
| `--iphop-bacteria-outgroup` | 否 | `p__Patescibacteriota` | 自動細菌 de novo 建樹的外群。 |
| `--iphop-archaea-outgroup` | 否 | `p__Altiarchaeota` | 自動古菌 de novo 建樹的外群。 |

PhaBOX2 的完整可調參數可透過以下指令查看：

```bash
MetaVirome run votus-host-prediction --help
```

這些參數只可與 `--method phabox2` 一起使用；iPHoP 專用參數也不能與 `--method phabox2` 混用，防止使用者誤以為參數已經傳給另一軟體。

## 使用範例

iPHoP 基礎模式：

```bash
MetaVirome run votus-host-prediction \
  -i /path/to/02_votus_cluster/vOTUs.fasta \
  -o /path/to/09_votus_host_prediction \
  -d /path/to/MetaVirome_db \
  -c /path/to/MetaVirome_conda_environments \
  -t 20
```

iPHoP MAG 增強模式：

```bash
MetaVirome run votus-host-prediction \
  -i /path/to/02_votus_cluster/vOTUs.fasta \
  -o /path/to/09_votus_host_prediction \
  -d /path/to/MetaVirome_db \
  -c /path/to/MetaVirome_conda_environments \
  --mag_dir /path/to/MAGs \
  -t 20
```

PhaBOX2 可選模式：

```bash
MetaVirome run votus-host-prediction \
  -i /path/to/02_votus_cluster/vOTUs.fasta \
  -o /path/to/09_votus_host_prediction \
  -d /path/to/MetaVirome_db \
  -c /path/to/MetaVirome_conda_environments \
  --method phabox2 \
  -t 20
```

[主流程完整範例](../README.zh-TW.md#main-run-參數)預設啟用 iPHoP。選擇 PhaBOX2 時需要完整安裝範圍，並在範例末尾追加 `--host-method phabox2`。

確實需要跳過宿主預測時可顯式添加 `--no-host-predictions`。舊寫法 `-hp` 和
`--host_predictions` 仍然相容，但不再是啟用預設宿主預測所必需的參數。

## iPHoP 輸出

```text
09_votus_host_prediction/
├── 01_custom_iphop_database/       # 僅 MAG 增強模式
│   ├── 00_MAGs_fasta/
│   ├── 01_gtdbtk_denovo/
│   └── 02_iphop_custom_db/
├── 02_iphop_prediction/
│   ├── Host_prediction_to_genus_m90.csv
│   ├── Host_prediction_to_genome_m90.csv
│   └── Detailed_output_by_tool.csv
├── vOTU_host_predictions.tsv       # MetaVirome 統一發布的屬級結果
├── votus_host_prediction_summary.tsv
├── votus_host_prediction_run.json
└── logs/
```

所有包裝指令碼和執行日誌使用英文。失敗時，主日誌、每一步的獨立日誌和 JSON 執行記錄都會保留錯誤類型、指令和 traceback，便於定位問題。

## 上游文件

- [iPHoP 官方儲存庫與使用說明](https://github.com/simroux/iphop)
- [GTDB-Tk de_novo_wf](https://ecogenomics.github.io/GTDBTk/commands/de_novo_wf.html)
- [PhaBOX2 官方儲存庫](https://github.com/KennthShang/PhaBOX)
