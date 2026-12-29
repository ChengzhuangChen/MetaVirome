# votus-diversity 子指令

[简体中文](README.md) · **繁體中文** · [專案首頁](../../README.zh-TW.md)

輸出目錄：`-o` 預設指定結果根目錄，自動添加 `07_votu_diversity/`；已指定標準模組目錄則直接使用。
已有執行記錄的舊目錄保留原配置。詳見[輸出目錄與零結果說明](../../docs/OUTPUTS_AND_EMPTY_RESULTS.zh-TW.md)。

`MetaVirome run votus-diversity` 使用 MetaPop 對 `votus-cluster` 產生的
`vOTUs.fasta` 進行種群內微多樣性、樣本內/樣本間宏多樣性及視覺化分析。

該模組固定呼叫：

```text
/path/to/MetaVirome_conda_environments/Virome-MetaPop
```

不需要 `MetaVirome_db` 資料庫目錄。MetaPop 環境內需要安裝 MetaPop、SAMtools、
bcftools、Prodigal、R 及其官方要求的 R/Python 相依性。MetaVirome 使用環境絕對路徑
執行，無需使用者手動執行 `conda activate`。

## 預設邏輯

```text
02_votus_cluster/vOTUs.fasta
  + 05_votu_mapping/bam/*.sorted.bam
  + 05_votu_mapping/samples.tsv 中的雙端 reads
        │
        ├── 核對 votus-mapping 已完成狀態和 vOTU FASTA 內容指紋
        ├── 核對每個 BAM header 的 reference ID 與長度
        ├── full/macro 模式統計 R1 和 R2 FASTQ records，產生無表頭歸一化表
        ├── 建立 MetaPop 所需的 BAM 與 FASTA 輸入目錄
        └── MetaPop preprocessing
              ├── microdiversity
              ├── macrodiversity
              └── visualization
```

主流程預設輸出固定為：

```text
07_votu_diversity/
```

MetaPop 目前原始碼實際要求 `--reference` 指向一個包含 FASTA 檔案的目錄。使用者仍只需
透過 `-i` 提供單個 `vOTUs.fasta`，MetaVirome 會自動建立相容目錄，並產生大寫、每條
完整序列占一行的暫存 FASTA。程式會核對規範化前後的序列 ID 和長度完全一致，原始
輸入檔案不會被修改。執行前還會檢查
MetaPop、SAMtools、BCFtools、Prodigal、Rscript 以及官方要求的 Python/R packages 是否
可用，並要求 SAMtools、BCFtools 版本不低於 1.10。受控包裝器會為 MetaPop 內部
mpileup 呼叫補建缺失的 FASTA 索引，
同時捕獲 SAMtools、BCFtools、Prodigal 和 Rscript 的所有非零退出；失敗會寫入明確記錄
並使模組失敗。由於
MetaPop 目前 FASTA 合併邏輯只接受 `A/C/G/T/N`，MetaVirome 會在啟動前拒絕包含其他
字元的序列。規範化也避免換行後的最後一行恰好只有一個堿基時被 MetaPop 靜默忽略。

## 推薦用法：自動重複使用 votus-mapping

標準主流程目錄中無需重複提供 BAM 和 reads：

```bash
MetaVirome run votus-diversity \
    -i /path/to/MetaVirome_output/02_votus_cluster/vOTUs.fasta \
    -o /path/to/MetaVirome_output/07_votu_diversity \
    -t 20 \
    -c /path/to/MetaVirome_conda_environments
```

程式會自動查找同一專案下的 `05_votu_mapping/bam/`。自動重複使用要求：

- `05_votu_mapping/votus_mapping_run.json` 的狀態為 `completed`；
- 執行記錄中的 vOTU FASTA SHA-256 與目前 `-i` 完全一致；
- 每個 BAM 均存在 `.bai`；
- `05_votu_mapping/samples.tsv` 能復原每個樣本的 R1/R2 檔案；
- BAM header 的 reference ID 和 reference length 與 `-i` 完全一致。

非標準目錄可顯式指定：

```bash
MetaVirome run votus-diversity \
    -i /path/to/vOTUs.fasta \
    --mapping-dir /path/to/05_votu_mapping \
    -o /path/to/07_votu_diversity \
    -c /path/to/MetaVirome_conda_environments
```

## 顯式 BAM 與歸一化輸入

`-b/--bam-input` 可以是單個 BAM 或只包含 BAM 的目錄，並可重複使用。`full` 或
`macro` 模式下，顯式 BAM 沒有 MetaVirome mapping 執行記錄，因此必須另外提供以下
兩種歸一化來源之一。`micro` 和 `preprocess` 模式不進行宏多樣性分析，可以不提供
reads 或歸一化表。

第一種是提供 reads 目錄：

```bash
MetaVirome run votus-diversity \
    -i /path/to/vOTUs.fasta \
    -b /path/to/votu_bam \
    -r /path/to/clean_reads \
    -o /path/to/votu_diversity \
    -c /path/to/MetaVirome_conda_environments
```

`-r` 的目錄掃描、樣本 ID 和雙端配對規則與 `votus-mapping` 完全一致，也相容引號包裹的
`R1,R2;R1,R2` 表達式。MetaVirome 會分別統計兩端 FASTQ records，要求 R1/R2
記錄數相同，再以兩端記錄數之和作為樣本 library count。

第二種是直接提供 MetaPop 歸一化表：

```bash
MetaVirome run votus-diversity \
    -i /path/to/vOTUs.fasta \
    -b /path/to/votu_bam \
    --norm-file /path/to/metapop_norm_counts.tsv \
    -o /path/to/votu_diversity \
    -c /path/to/MetaVirome_conda_environments
```

歸一化檔案必須是無表頭、Tab 分隔的兩列檔案，第一欄為去掉 `.bam` 的樣本 ID，
第二列為正數 reads 數或定序堿基數：

```text
Sample1	52000000
Sample2	43000000
```

## 樣本選擇

舊指令碼中水體和沉積物的樣本名篩選規則屬於特定專案，不寫死在 MetaVirome 中。
通用子指令可使用：

- `--sample-file samples.txt`：每行一個樣本 ID，空行和 `#` 註解忽略；
- `--sample-regex REGEX`：對 BAM 樣本 ID 應用正則表達式；
- 兩者同時提供時取兩個篩選結果的交集。

未知樣本、篩選後無樣本、缺失 BAM/read/norm 記錄都會在 MetaPop 啟動前回報錯誤。

## 參數

| 參數 | 必須 | 預設值 | 說明 |
|---|---:|---|---|
| `--input_votus`, `--input-votus`, `--input`, `-i` | 是 | — | `votus-cluster` 產生的 `vOTUs.fasta` |
| `--bam-input`, `--bam`, `--bam-dir`, `-b` | 否 | 自動查找 | 顯式 BAM 檔案或頂層 BAM 目錄；可重複使用 |
| `--mapping-dir`, `--votu-mapping-dir` | 否 | 自動查找 `05_votu_mapping` | 指定已完成的 mapping 目錄或其 `bam/` 子目錄 |
| `--input_reads`, `--input-reads`, `--reads`, `-r` | full/macro 條件必須 | 自動從 `samples.tsv` 復原 | 用於計算 library count 的雙端 reads 目錄或配對表達式 |
| `--norm-file` | full/macro 條件必須 | 自動統計 reads | 已計算的無表頭兩列 MetaPop 歸一化表；與 `-r` 二選一 |
| `--sample-file` | 否 | 全部樣本 | 每行一個待保留樣本 ID |
| `--sample-regex` | 否 | — | 透過正則表達式篩選 BAM 樣本 ID |
| `--output_dir`, `--out`, `-o` | 是 | — | 輸出目錄；主流程固定為 `07_votu_diversity` |
| `--threads`, `-t` | 否 | `8` | MetaPop 執行緒數 |
| `--conda_env_dir`, `-c` | 是 | — | 包含 `Virome-MetaPop` 環境的上級目錄 |
| `--analysis-mode` | 否 | `full` | `full`、`preprocess`、`micro` 或 `macro` |
| `--genes` | 否 | MetaPop/Prodigal 自動預測 | Prodigal `-d` 格式的核酸基因 FASTA |
| `--r-library` | 否 | R 預設庫 | MetaPop 使用的 R package 目錄 |
| `--metapop-id-min` | 否 | `95` | read alignment 最低一致性百分比 |
| `--metapop-min-len` | 否 | `50` | read 最短比對長度（bp） |
| `--metapop-min-cov` | 否 | `20` | 進入微多樣性分析的最低覆蓋廣度百分比 |
| `--metapop-min-dep` | 否 | `10` | 進入微多樣性分析的最低截斷平均深度 |
| `--metapop-trunc` | 否 | `10` | 計算截斷平均深度時兩端各移除的百分比，允許範圍 `0–49.9` |
| `--metapop-global-identity` | 否 | 關閉 | 以完整 read 長度而不是比對長度計算一致性 |
| `--metapop-min-qual` | 否 | `20` | SNP 初始堿基呼叫的最低 PHRED 分數 |
| `--metapop-min-obs` | 否 | `2` | SNP minor allele 的最低觀察次數 |
| `--metapop-min-pct` | 否 | `1` | SNP minor allele 的最低種群百分比 |
| `--metapop-ref-sample` | 否 | — | 作為跨樣本 SNP 參考的 BAM 樣本 ID |
| `--metapop-subsample-size` | 否 | `10` | 微多樣性計算時每個 SNP 位點的最大下採樣深度 |
| `--metapop-whole-genomes` | 否 | 關閉 | 將每條輸入參考序列作為完整基因組處理 |
| `--metapop-genome-detection-cutoff` | 否 | `0` | 宏多樣性檢出的最低覆蓋堿基百分比；非 0 時使用百分比判定 |
| `--metapop-minimum-bases-for-detection` | 否 | `5000` | 百分比閾值為 0 時，宏多樣性檢出的最低覆蓋堿基數，必須至少為 `1` |
| `--metapop-plot-all` | 否 | 關閉 | 繪制所有合格 vOTU，可能顯著延長執行時間 |
| `--metapop-snp-scale` | 否 | `local` | 視覺化使用 `local`、`global` 或 `both` SNP 尺度 |
| `--metapop-no-viz` | 否 | 關閉 | 跳過視覺化，僅保留所選數值分析 |
| `--dry-run` | 否 | 關閉 | 輸出執行計畫，不建立結果 |
| `--resume` | 否 | 關閉 | 輸入、環境、樣本和參數完全一致時安全續跑 |
| `--force` | 否 | 關閉 | 清理該模組管理的舊結果後重新執行 |
| `--help`, `-h` | 否 | — | 顯示完整英文幫助 |

`--analysis-mode micro` 表示預處理、微多樣性和相應視覺化，但跳過宏多樣性；
`macro` 表示預處理、宏多樣性和預處理相關視覺化，但跳過微多樣性；
`preprocess` 在過濾和覆蓋統計完成後停止。`micro` 和 `preprocess` 不要求歸一化來源，
也不會為了歸一化掃描 FASTQ。主流程固定使用 `full`，並保持其餘 MetaPop 參數為上表
預設值。

## 輸出目錄

```text
07_votu_diversity/
├── votu_diversity_run.json
├── metapop_inputs/
│   ├── bam/                         # 規範化樣本名的 BAM 軟連結
│   ├── reference/vOTUs.fasta        # 規範化後的 MetaPop 目錄式 reference 輸入
│   ├── metapop_norm_counts.tsv
│   ├── samples.used.tsv
│   └── inputs_manifest.json
├── metapop_results/
│   ├── MetaPop/                     # MetaPop 原始完整結果
│   ├── MetaVirome_MetaPop.completed.json
│   └── metapop_tool_wrappers/
└── logs/
    ├── votu_diversity.log
    ├── prepare_metapop_inputs.log
    ├── metapop.log
    └── 每一步對應的 .log.json
```

`votu_diversity_run.json` 只有在 MetaPop 返回成功、所有受控外部子程式成功，並且目前
分析模式的關鍵結果完整時才寫為 `completed`。預處理逐樣本核對 breadth/depth 檔案；
`micro` 核對全局和局部 contig 微多樣性表；`macro` 核對原始/歸一化豐度表和 alpha
多樣性表；請求視覺化時還要求產生非空視覺化檔案。相同設定續跑會重新核對這些清單，
並核對 vOTU FASTA 內容、BAM/read 檔案中繼資料、歸一化表、樣本篩選和 `metapop`
環境的 Conda package 記錄，避免缺失結果或舊閾值結果被誤判為完成。
