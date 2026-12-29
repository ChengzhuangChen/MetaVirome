# MetaVirome 完整安裝說明

[English](INSTALL.md) · [简体中文](INSTALL.zh-CN.md) · **繁體中文** · [專案首頁](../README.zh-TW.md) · [更新日誌](../CHANGELOG.zh-TW.md)

適用於 MetaVirome v0.1.2 和 Linux x86_64。先選一種安裝方式，兩種方式使用相同的安裝範圍，完成後都不會自動執行樣本分析。

| 使用場景 | 從這裡開始 |
|---|---|
| 軟體與資料庫放在同一個上層目錄 | [單目錄快速安裝](#單目錄快速安裝) |
| 軟體與資料庫存放於不同磁碟、重複使用共享資料庫、先預覽下載清單 | [分步安裝 Step 1](#step-1取得原始碼並設定路徑) |
| 已裝好，重新登入伺服器 | [重新開啟終端機](#重新開啟終端機及首次使用) |
| 安裝中斷或檢查失敗 | [故障復原](#故障復原) |

## 單目錄快速安裝

先確認[執行條件](#安裝前確認)、[安裝範圍](#先選安裝範圍)和[磁碟空間](#空間和時間估算)。**預設主流程也包含體積較大的 iPHoP 資料庫**。請把範例路徑改為容量充足的可寫絕對路徑，已有原始碼時直接進入專案根目錄。

```bash
git clone https://github.com/ChengzhuangChen/MetaVirome.git
cd MetaVirome
PREFIX="/path/to/MetaVirome-install"
bash install.sh --prefix "$PREFIX"
```

預設安裝主流程。需全功能安裝時，在執行前給最後一行加上 `--profile all`。指令成功退出並顯示 `DEPLOYMENT_STATUS=VALIDATED` 後，執行以下指令進入環境。

```bash
source "$PREFIX/activate_metavirome.sh"
MetaVirome --version
```

輸出版本應為 `0.1.2`。至此安裝完成，**無需再執行 Step 1–4**。下次登入只需載入 Conda，再用實際路徑執行 `source /path/to/MetaVirome-install/activate_metavirome.sh`。按階段安裝見[一體化部署指令碼](#使用一體化部署指令碼)。

## 閱讀順序與目錄

分盤安裝時按 Step 1–4 順序執行。其他章節用於查詢選項、核驗和排錯。

- [先選安裝範圍](#先選安裝範圍)
- [安裝流程示意圖](#安裝流程示意圖)
- [安裝前確認](#安裝前確認)
- [Step 1：取得原始碼並設定路徑](#step-1取得原始碼並設定路徑)
- [Step 2：安裝核心環境](#step-2安裝核心環境)
- [Step 3：一行指令安裝其餘工具環境](#step-3一行指令安裝其餘工具環境)
- [Step 4：一行指令安裝資料庫](#step-4一行指令安裝資料庫)
- [安裝範圍與參數](#安裝範圍與參數)
- [全部環境及版本約束](#全部環境及版本約束)
- [空間和時間估算](#空間和時間估算)
- [安裝後的目錄](#安裝後的目錄)
- [資料庫自動準備流程](#資料庫自動準備流程)
- [預覽、檢查與安裝報告](#預覽檢查與安裝報告)
- [使用普通 Conda 環境目錄](#使用普通-conda-環境目錄)
- [單獨建立或檢查環境](#單獨建立或檢查環境)
- [使用一體化部署指令碼](#使用一體化部署指令碼)
- [Slurm 資料庫準備範例](#slurm-資料庫準備範例)
- [故障復原](#故障復原)
- [分批準備與本地輸入](#分批準備與本地輸入)
- [重新開啟終端機及首次使用](#重新開啟終端機及首次使用)
- [維護者：參考資料的建置、遷移與發布](#維護者參考資料的建置遷移與發布)
- [官方來源與引用](#官方來源與引用)

## 安裝流程示意圖

圖中的 `ENV_ROOT` 和 `DB_ROOT` 都由使用者指定，**可以位於不同磁碟**；
兩條分支在資料庫安裝指令處匯合，不表示它們必須放在同一個目錄。

```mermaid
flowchart TD
    A["取得原始碼，並確認 Conda 可用"] --> B["自定義兩個安裝路徑"]
    B --> C["ENV_ROOT：環境上級目錄"]
    B --> D["DB_ROOT：資料庫根目錄"]
    C --> E["建立並啟用核心環境"]
    E --> F["安裝其餘工具環境"]
    F --> G["統一安裝資料庫"]
    D --> G
    G --> H["自動預檢、下載、建索引並驗證"]
    H --> I{"檢查是否通過？"}
    I -- 是 --> J["安裝完成"]
    I -- 否 --> K["查看英文日誌，修復原因"]
    K --> G
```

文字版：取得原始碼並準備 Conda → 分別選擇環境和資料庫路徑 → 核心環境 →
其餘工具環境 → 資料庫自動安裝與驗證。下文四步與此圖對應。

## 安裝前確認

```bash
uname -sm
bash --version
conda --version
conda info
for tool in git flock tee sha256sum awk find tar gzip wget; do
    command -v "$tool" || echo "Missing: $tool"
done
```

確認輸出為 `Linux x86_64`。如有 `Missing` 提示，請先補齊相應工具。用 `conda info` 確認包快取路徑，並核對該分區的可用空間與個人配額。

- 使用 Linux x86_64 伺服器，已安裝或載入 Conda，並能存取軟體與資料庫下載站點。
- 系統需有 Bash 4+、Git、flock、tee、sha256sum、awk、find、tar、gzip，以及 curl 或 wget。
  部分官方下載器還需要 wget；缺少時請聯絡集群管理員。Mamba 可選。
- 完整軟體環境、包快取及安裝臨時檔案合計先按約 **100–150 GB** 規劃；
  資料庫建議另預留至少 **1 TB**，樣本分析輸出另計。
  這些是保守規劃預算，不是 Linux 實測最低要求；詳見本文[空間和時間估算](#空間和時間估算)。
- 大型資料庫準備可能需要數小時至數天。不要在限時、低記憶體的登入節點持續執行；
  先確認本集群允許聯網和長時間執行的節點。

## 先選安裝範圍

| 使用需求 | Step 3、Step 4 和後續檢查使用相同選項 | 含核心的環境數 | 資料庫目標數 |
|---|---|---:|---:|
| 已有組裝結果，使用預設主流程 | `--profile main-run`，可省略 | 15 | 9 |
| 預設主流程加自定義 MAG 支援 | `--with-mags` | 16 | 10 |
| 獨立執行品質控制與組裝或全部可選方法 | `--profile all` | 19 | 12 |

PhaBOX2 和 CHERRY 可以共享資源，資料庫目標數不等於下載次數。安裝範圍與病毒鑑定的 `--methods all` 含義不同。

## Step 1：取得原始碼並設定路徑

以下指令取得 GitHub 預設分支的目前原始碼。本手冊對應 0.1.2 版。

```bash
git clone https://github.com/ChengzhuangChen/MetaVirome.git
cd MetaVirome
```

如果已經下載原始碼，直接進入包含 `pyproject.toml` 的專案根目錄即可。

**使用者可以分別自定義 Conda 環境和資料庫的安裝路徑。** 兩者不必位於同一目錄、
同一磁碟，也不必位於原始碼目錄或 Conda 自身的安裝目錄中。
只需把下面**兩行**改成自己的可寫目錄；統一用 `/path/to/` 表示使用者自選的實際路徑：

```bash
ENV_ROOT="/path/to/MetaVirome_conda_environments"
DB_ROOT="/path/to/MetaVirome_db"
export METAVIROME_CONDA_ENV_DIR="$ENV_ROOT"
export METAVIROME_DB_DIR="$DB_ROOT"
```

- `ENV_ROOT` 對應 `--conda_env_dir`：所有 MetaVirome Conda 環境的**上級目錄**。
  核心環境實際安裝在 `"$ENV_ROOT/MetaVirome"`，其他工具環境安裝在其並列子目錄中。
- `DB_ROOT` 對應 `--db_dir`：統一資料庫的**根目錄**。各資料庫由指令碼安裝到它的子目錄，
  不要將 `--db_dir` 填成某一種資料庫的子目錄。

兩處 `/path/to/` 可以分別替換成不同的實際路徑，不是程式寫死的目錄；
例如 `ENV_ROOT="/path/to/virome_envs"`、`DB_ROOT="/path/to/virome_db"` 同樣可以。
**可自定義的是這兩個根路徑；內部環境名和資料庫子目錄名由程式約定，不應隨意改名。**

希望放在同一位置時，也可分別設定為 `/path/to/MetaVirome/MetaVirome_conda_environments`
和 `/path/to/MetaVirome/MetaVirome_db`，後續指令完全相同。
只需執行符合自己情況的一組路徑設定；不要把所有範例依次執行，以免覆蓋剛設定的變數。
已有安裝時填寫原來的目錄，無需移動資料。

安裝位置需要有寫入權限、足夠容量，並且後續執行任務的節點能夠存取。
後續指令按順序在**同一個終端機**執行，直接使用這兩個變數，並保留雙引號。
為相容各第三方軟體的內部指令碼，實際安裝和分析路徑建議僅使用英文字母、數字、底線、
連字號和目錄分隔符，不含空格、中文或 Shell 特殊字元。安裝器能正確傳遞帶空格的路徑，
但這不代表所有第三方分析工具都支援這種路徑。

## Step 2：安裝核心環境

新版核心環境 YAML 已包含打包所需的 setuptools 77.0.3 或更高版本。重複使用舊核心環境時，先啟用該環境，用 `python -m pip show setuptools` 查看版本。若版本偏低，在該核心環境中執行 `conda install "setuptools>=77.0.3"` 後再安裝 MetaVirome。其他工具環境無需調整。

MetaVirome 需要多種生物資訊軟體，不同工具的 Python 和軟體版本要求不同，因此推薦
獨立 Conda 環境，避免把所有相依套件裝入系統 Python、`base` 或同一個分析環境。
伺服器需先安裝或載入 Conda，可使用 [Miniforge](https://github.com/conda-forge/miniforge)
或 [Miniconda](https://www.anaconda.com/docs/getting-started/miniconda/main)。

完整安裝共 **19 個環境：1 個核心環境和 18 個工具環境**。推薦集中放在
`MetaVirome_conda_environments` 目錄中，它是所有環境的上級目錄，不是其中某一個環境。
各環境透過 `--prefix` 建立，仍由現有 Conda 管理，不需要再安裝一套 Conda。
Conda 包快取可能位於另一分區，應分別檢查環境目錄和快取目錄的空間。

```bash
source "$(conda info --base)/etc/profile.d/conda.sh"
conda env create -f environments/MetaVirome.yml -p "$ENV_ROOT/MetaVirome"
conda activate "$ENV_ROOT/MetaVirome"
python -m pip install --no-deps --no-build-isolation .
MetaVirome --version
MetaVirome --help
MetaVirome download --plan
```

最後一行只預覽目標，不下載資料庫或建立目錄。此時工具環境尚未安裝，顯示缺失是正常的。若計畫使用全功能範圍，預覽和後續兩步都加 `--profile all`。

能看到包含 `set_up_env`、`download`、`main-run` 和 `run` 的幫助，說明核心指令可用。
指令入口由安裝套件自動產生，不需要額外 chmod 或手工修改 PATH。
四個 DeePhage 模型隨專案提供，不需要單獨安裝。

核心環境已建立過時，不要再次執行 `conda env create`；啟用它後繼續未完成的步驟。
部分 YAML 來自已有集群的可執行環境匯出，但整套 MetaVirome 尚未經過全新 Linux
部署實測，不能據此聲稱已充分測試或保證固定安裝時間。

## Step 3：一行指令安裝其餘工具環境

```bash
MetaVirome set_up_env --conda_env_dir "$ENV_ROOT"
```

預設安裝主流程所需的 14 個工具環境。核心環境不會被重新建立或重複安裝；已有工具環境先檢查後重複使用。
新建環境時，安裝器把 YAML 中寫死的清華鏡像 URL 轉成標準渠道名並去重，按目前 Conda 設定解析。轉換結果儲存在環境根目錄的 `.install/*.resolved.yml`。原始 YAML 保持不變。直接執行 `conda env create` 時，Conda 只讀取指定的 YAML，不執行下述重試。

**舊版 Conda 軟體套件的相容處理**

安裝 VIBRANT、DeePhage 和 MetaPop 時，安裝器優先使用原始建置。若 Conda 或 Mamba 報告缺少套件或相依性衝突，且尚未建立目標環境目錄，安裝器會自動重試一次。對於帶雜湊值的普通建置號，重試允許選用同一版本的其他建置，保留 pip 相依性以及 MKL、OpenBLAS 等指定變體。日誌中的 `[RETRY]` 表示已觸發重試，實際使用的設定儲存在 `$ENV_ROOT/.install/<環境名稱>.compat.yml`。

如需嚴格使用原始建置，可在安裝指令前加上 `METAVIROME_STRICT_BUILDS=1`。已有環境不會被覆蓋。如果渠道中已沒有所需版本，重試也無法解決。

該指令也會檢查提前安裝的核心環境、其專用指令入口，以及已安裝套件內四個 DeePhage 模型
的 SHA-256，而不是只判斷核心目錄存在。模型缺失或損壞時先修復核心包，再繼續安裝工具環境。
首次重複使用通過檢查的工具環境時會記錄目前 YAML 的驗證值，後續 YAML 發生變化時拒絕靜默重複使用。
執行檢查不等於重新求解並證明所有包都與 YAML 完全一致；原匯出版本仍需在 Linux 新安裝中驗證。

此步驟成功結束後，再安裝資料庫。

安裝檢查覆蓋所選範圍內的工具環境（完整範圍為 18 個），並在各工具自己的 Python 環境中啟動相應 MetaVirome 封裝指令碼的 `--help`，
而不僅是檢查指令檔案存在。檢查報告的 `wrappers` 欄位記錄啟動返回碼；出現匯入或
語法錯誤時不會報告該環境透過。這仍不是完整分析測試，正式使用前需用小資料驗證。
VIBRANT、DeePhage 和 MetaPop 保留原 YAML 的 Python 3.7、3.6 和 3.7 版本，
封裝指令碼已採用相容實現，無需為了 MetaVirome 的日誌或結果整理而升級舊工具相依性。

`--conda_env_dir "$ENV_ROOT"` 指定其餘工具環境的安裝位置，不是固定安裝到目前目錄，
也不是填 `"$ENV_ROOT/MetaVirome"`。使用已有 Conda 的常規 `envs/` 目錄也是可選方案，
詳見本文[使用普通 Conda 環境目錄](#使用普通-conda-環境目錄)。

## Step 4：一行指令安裝資料庫

```bash
MetaVirome download --db_dir "$DB_ROOT" --conda_env_dir "$ENV_ROOT"
```

`--db_dir` 決定資料庫安裝在哪裡；`--conda_env_dir` 告訴安裝器到哪裡呼叫已經裝好的軟體。
它不會要求資料庫與環境同盤，也不會根據目前工作目錄替換使用者指定的安裝位置。

安裝器先檢查本次建庫所需的全部環境和工具入口，再依次下載、建索引並驗證。
預設 8 執行緒，需要時可在指令末尾加 `-t 16`。範例進度：

```text
[1/9] Installing database: vibrant
[DONE 1/9] vibrant -> ...
...
DATABASE_INSTALL_STATUS=VALIDATED
```

實際數量取決於安裝範圍和已完成的資源。指令成功退出並出現
`DATABASE_INSTALL_STATUS=VALIDATED`，表示本次請求的資料庫透過安裝檢查。
**安裝過程已自動檢查，無需立刻再重複檢查一遍。**

預設準備主流程資源；已完成且檢查通過的資料庫會重複使用，不會重複下載或靜默升級。
資料庫檔案檢查通過不等於完成生物學分析，正式發布前仍需 Linux 小型資料集驗證。

`download --check-only` 除檢查檔案和設定外，也檢查已有 `.install/<資料庫>.json`：
若記錄為 `running`、`failed` 或記錄損壞，即使關鍵檔案已經存在，也不會報告驗證通過。
沒有安裝記錄的外部匯入資料庫仍可接受結構檢查，但這不構成來源、版本或完整內容的證明。
不要刪除失敗記錄來偽裝成功；請保留日誌並核查未完成的安裝。

## 安裝範圍與參數

下面顯式指定預設範圍。若需所有工具和資料庫，請把兩行的 `main-run` 同時換成 `all`。

```bash
MetaVirome set_up_env --conda_env_dir "$ENV_ROOT" --profile main-run
MetaVirome download --db_dir "$DB_ROOT" --conda_env_dir "$ENV_ROOT" --profile main-run
```

預設主流程含核心在內共 15 個環境。有自定義 MAG 宿主預測需求時，
**兩個指令都追加** `--with-mags`，共 16 個環境；全功能安裝已經包含它。
不要混用不同安裝範圍，否則可能缺少可選環境或資料庫。

### set_up_env 參數

`--conda_env_dir` / `-c` 指定環境上級目錄。`--profile all` 安裝全部功能。
`--profile main-run` 僅準備預設主流程工具，`--with-mags` 為該範圍增加 GTDB-Tk。
`--check-only` 只檢查已安裝工具並寫報告，不建立或更新環境。
`--help` / `-h` 顯示英文幫助。不存在的環境或缺失的入口會回報錯誤，不會因目錄存在就認為安裝完成。

### download 參數

下面的參數只控制資料庫準備，不會自動替代軟體環境安裝：

| 參數 | 必須 | 預設值 | 說明 |
|---|---|---|---|
| `--db_dir` / `--db-dir` / `-d` | 未設定環境變數時必填 | `METAVIROME_DB_DIR` | 資料庫根目錄，推薦絕對路徑 |
| `--conda_env_dir` / `--conda-env-dir` / `-c` | 未設定環境變數時必填 | `METAVIROME_CONDA_ENV_DIR` | 已建立的軟體環境上級目錄 |
| `--threads` / `-t` | 否 | 8 | 建庫執行緒數 |
| `--profile` | 否 | `main-run` | `all` 為全部資料庫；`main-run` 為預設主流程需要的資料庫 |
| `--with-mags` | 否 | 關閉 | 為 `main-run` 增加 GTDB R232；`all` 已包含 |
| `--plan` | 否 | 關閉 | 只預覽安裝目標和所需環境，不下載、不建立目錄 |
| `--check-only` | 否 | 關閉 | 只讀檢查現有資料庫，不下載、不修改資料庫 |
| `--help` / `-h` | 否 | 無 | 英文參數說明與範例 |

`--plan` 與 `--check-only` 不能同時使用。已有資料庫預設檢查後重複使用，不提供自動覆蓋或
靜默升級；這也不是修復不完整資料庫的選項。

預設主流程需要九類資料庫：`vibrant virsorter2 genomad checkv tax vcontact3 iphop antidefense dram`。
自定義 MAG 增加 `gtdb`；PhaTYP 生活型態方法需要 `phabox2`，PhaBOX2 宿主方法需要 `cherry`。
預設 DeePhage 的模型隨原始碼和安裝套件提供，QC/組裝、mapping、vRhyme、MetaPop 不另下載資料庫。

## 全部環境及版本約束

| 環境 | 主要用途 |
|---|---|
| `MetaVirome` | 主指令、模組調度和 MetaVirome Python 相依性 |
| `Virome-qc_assembly` | fastp、MEGAHIT、metaSPAdes、MetaQUAST |
| `Virome-VIBRANT` | VIBRANT 病毒鑑定 |
| `Virome-VirSorter2` | VirSorter2 病毒鑑定及 DRAM-v 輸入準備 |
| `Virome-geNomad` | geNomad 病毒鑑定和分類學註解 |
| `Virome-CheckV` | CheckV 病毒品質評估 |
| `Virome-MMseqs2` | MMseqs2 vOTU 分群 |
| `Virome-Tax` | DIAMOND 與 HMMER 分類證據搜尋 |
| `Virome-vConTACT3` | vConTACT3 基因共享網路 |
| `Virome-DeePhage` | 內建 DeePhage 模型推斷 |
| `Virome-PhaBOX2` | PhaBOX2/PhaTYP 生活型態預測 |
| `Virome-mapping` | Bowtie2、SAMtools、CoverM |
| `Virome-vRhyme` | vRhyme 病毒分箱 |
| `Virome-MetaPop` | MetaPop 多樣性分析 |
| `Virome-DRAM-v` | DRAM-v AMG 註解和彙整 |
| `Virome-AntiDefenseFinder` | DefenseFinder/AntiDefenseFinder 抗防禦系統預測 |
| `Virome-iPHoP` | iPHoP 宿主預測 |
| `Virome-CHERRY` | PhaBOX2/CHERRY 宿主預測及 MAG 證據 |
| `Virome-GTDB-Tk` | GTDB-Tk MAG 分類和 de novo 建樹 |

### 環境檔案來源與約束

軟體環境主要來自 Linux 集群環境的完整匯出，保留相依套件版本和 build，移除了原伺服器的絕對路徑。

其中有四個例外：

- `Virome-vConTACT3.yml` 使用 `vcontact3_nobuild.yaml` 匯出的相依性和版本，保留原頻道順序，不鎖定建置號。

- `MetaVirome.yml` 是新專案的核心 Python 環境，原匯出目錄中沒有對應環境，因此根據
  `pyproject.toml` 建置。
- `Virome-qc_assembly.yml` 以完整 `miniforge__Assemby.yml` 為主體，並補入完整 QC 環境中
  已驗證的 `fastp=1.0.1`。
- `Virome-DRAM-v.yml` 在原匯出目錄中沒有對應環境，因此採用 DRAM 1.5 官方環境相依性和
  `DRAM-bio==1.5.0`。

`Virome-GTDB-Tk.yml` 明確來自完整的 `miniforge__gtdbtk-2.7.2.yml`，使用
`gtdbtk=2.7.2`，不使用 2.6.1 環境。

### 隨專案提供的環境檔案

安裝時只需使用本儲存庫 `environments/` 中的檔案，不需要取得原集群的匯出檔案。
`set_up_env` 會根據安裝範圍自動選擇這些 YAML，無需逐個執行表中的檔案。

| 環境 | 本專案提供的 YAML |
|---|---|
| `MetaVirome` | [MetaVirome.yml](../environments/MetaVirome.yml) |
| `Virome-qc_assembly` | [Virome-qc_assembly.yml](../environments/Virome-qc_assembly.yml) |
| `Virome-VIBRANT` | [Virome-VIBRANT.yml](../environments/Virome-VIBRANT.yml) |
| `Virome-VirSorter2` | [Virome-VirSorter2.yml](../environments/Virome-VirSorter2.yml) |
| `Virome-geNomad` | [Virome-geNomad.yml](../environments/Virome-geNomad.yml) |
| `Virome-CheckV` | [Virome-CheckV.yml](../environments/Virome-CheckV.yml) |
| `Virome-MMseqs2` | [Virome-MMseqs2.yml](../environments/Virome-MMseqs2.yml) |
| `Virome-Tax` | [Virome-Tax.yml](../environments/Virome-Tax.yml) |
| `Virome-vConTACT3` | [Virome-vConTACT3.yml](../environments/Virome-vConTACT3.yml) |
| `Virome-DeePhage` | [Virome-DeePhage.yml](../environments/Virome-DeePhage.yml) |
| `Virome-PhaBOX2` | [Virome-PhaBOX2.yml](../environments/Virome-PhaBOX2.yml) |
| `Virome-mapping` | [Virome-mapping.yml](../environments/Virome-mapping.yml) |
| `Virome-vRhyme` | [Virome-vRhyme.yml](../environments/Virome-vRhyme.yml) |
| `Virome-MetaPop` | [Virome-MetaPop.yml](../environments/Virome-MetaPop.yml) |
| `Virome-DRAM-v` | [Virome-DRAM-v.yml](../environments/Virome-DRAM-v.yml) |
| `Virome-AntiDefenseFinder` | [Virome-AntiDefenseFinder.yml](../environments/Virome-AntiDefenseFinder.yml) |
| `Virome-iPHoP` | [Virome-iPHoP.yml](../environments/Virome-iPHoP.yml) |
| `Virome-CHERRY` | [Virome-CHERRY.yml](../environments/Virome-CHERRY.yml) |
| `Virome-GTDB-Tk` | [Virome-GTDB-Tk.yml](../environments/Virome-GTDB-Tk.yml) |

### 環境與資料庫是兩件事

YAML 負責軟體和相依性，不包含大型資料庫。Step 3 成功後仍需 Step 4。
GTDB-Tk 固定為 2.7.2；YAML 不寫入原集群的 `GTDBTK_DATA_PATH`，
MetaVirome 執行時根據 `DB_ROOT/GTDB_R232_db` 設定該路徑。
完整匯出檔案面向 Linux x86_64，包含固定 build，不能保證在所有伺服器上求解成功。
若自動重試仍失敗，先核對日誌中的套件名稱、版本和渠道。若已有部分建立的目錄，請保留現場，在新目錄中驗證。

## 空間和時間估算

下表為容量規劃範圍，不是本專案全新 Linux 安裝實測。時間假設約 100–300 Mbps 網路、
8–16 執行緒與普通 HPC 儲存；實際受網速、上游限速、CPU、記憶體和並行檔案系統影響。

| 資料庫目錄 | 參考來源 | 下載量 | 最終空間 | 建議安裝前空閑空間 | 預計安裝時間 |
|---|---|---:|---:|---:|---|
| `VIBRANT_db` | VIBRANT 1.2.1 配套資料 | 約 10–12 GB | 約 11–12 GB | ≥25 GB | 15–60 分鐘 |
| `VirSorter2_db` | 所裝 VirSorter2 的官方 setup | 約 10 GB | 約 10–12 GB | ≥20 GB | 10–45 分鐘 |
| `geNomad_db` | 所裝 geNomad 提供的官方資料庫 | 約 2–3 GB | 約 2.5–3 GB | ≥6 GB | 5–20 分鐘 |
| `checkv_db` | CheckV 官方資料庫 | 約 6–7 GB | 約 6–7 GB | ≥14 GB | 10–40 分鐘 |
| `Tax_db` | RefSeq viral、ICTV、VOG97 配套參考 | 暫估 0.5–3 GB | 暫估 1–4 GB | ≥10 GB | 30–120 分鐘 |
| `vConTACT3_db` | [v230](https://doi.org/10.5281/zenodo.15598380) | 約 2.1 GB | 待實測 | 需另留解壓縮空間 | 視網路而定 |
| `phabox2_db` | PhaBOX2 v2.2 | 約 0.66 GB | 約 2–4 GB | ≥6 GB | 5–30 分鐘 |
| `cherry_db` | 與 PhaBOX2 共用 | 已有配套庫時不再下載 | 連結幾乎不增加 | 同上 | 驗證後建連結通常 <1 分鐘 |
| `GTDB_R232_db` | GTDB-Tk R232 | 約 56.63 GB | 約 100 GB | ≥170 GB | 2–12 小時 |
| `iPHoP_db` | iPHoP June 2025 rw | 約 298.8 GB | 約 300–500 GB | ≥650 GB | 8–72 小時 |
| `antidefense-finder_db` | DefenseFinder/AntiDefenseFinder 模型 | 約 10–50 MB | 約 10–50 MB | ≥200 MB | 1–5 分鐘 |
| `dram_db` | DRAM 1.5，預設不含 UniRef90 | 約 20–30 GB | 約 30 GB | ≥150 GB | 2–8 小時 |

“空閑空間”包括快取、解壓與最終資料，不是在最終空間之外再加一次；上游庫更新和保留
建置工作區可能增加實際占用。298.8 GB 在 100 Mbps 下僅傳輸已約需 7 小時，10 Mbps
下約 66 小時，還要加上驗證、解壓和索引時間。

完整安裝建議至少 1 TB 可用磁碟，Conda 環境與包快取另計。
普通下載解壓通常預留 8–32 GB 記憶體；分類參考整理建議 4–8 GB；DRAM 預設建庫可需要
64–128 GB 或更多。若主動安裝 UniRef90，最終空間可能超過 500 GB，
建庫可能需要約 512 GB 記憶體，需重新規劃至少 1.5 TB 級空間。
這些範圍不能替代集群資源申請與實際監測。

## 安裝後的目錄

以下子目錄自動建立，分析時通常只需提供共同的 `DB_ROOT`：

```text
MetaVirome_db/
├── VIBRANT_db/                 # Virus identification
├── VirSorter2_db/
├── geNomad_db/
├── checkv_db/                  # Quality assessment
├── Tax_db/                     # Taxonomy references
├── vConTACT3_db/               # v230 reference data
├── phabox2_db/                 # Optional PhaTYP resources
├── cherry_db/                  # Shared PhaBOX2 host resources
├── GTDB_R232_db/               # Custom MAG resources
├── iPHoP_db/                   # Default host prediction
├── antidefense-finder_db/
├── dram_db/
├── .downloads/                 # Retained download cache
├── .install/                   # Per-database status
└── logs/
```

完整原始碼應提交 `databases/` 指令碼和文件，不提交本機 `database/` 資料副本。
只安裝預設主流程時，可選目錄可以不存在。正常安裝無需手動修改目錄名稱。

環境目錄與資料庫目錄獨立，兩個根目錄中的 `/path/to/` 可以不同。環境目錄示意如下：

```text
/path/to/MetaVirome_conda_environments/
├── MetaVirome/
├── Virome-VIBRANT/
├── Virome-mapping/
├── Virome-GTDB-Tk/
└── ... (see the complete environment table above)
```

## 資料庫自動準備流程

1. 解析安裝範圍並去重，檢查必要環境、已有資料狀態和本地輸入。
2. 取得資料庫根目錄鎖，記錄本次英文安裝日誌；同一根目錄不允許並行寫入。
3. 按固定順序下載、匯入或呼叫官方建庫工具。大多數庫在臨時目錄準備後才發布。
4. 檢查關鍵資料、模型、HMMER/DIAMOND 索引及設定檔；失敗不記為完成。
5. 儲存逐庫狀態和驗證報告，最後對本次全部請求資料庫產生總報告。

| key | 建庫時使用的環境 | 預設準備方式 |
|---|---|---|
| `vibrant` | `Virome-VIBRANT` | Bioconda `download-db.sh`；檢查三類 HMM 與 pressed 索引 |
| `virsorter2` | `Virome-VirSorter2` | `virsorter setup -d ... -j ...` |
| `genomad` | `Virome-geNomad` | `genomad download-database` |
| `checkv` | `Virome-CheckV` | `checkv download_database` |
| `tax` | `Virome-Tax` | 自動取得配套參考、產生對應並建立 DIAMOND/HMMER 索引 |
| `vcontact3` | `Virome-vConTACT3` | 準備 v230 參考庫，檢查 `230.json` 和 `v230/` |
| `phabox2` / `cherry` | 下載匯入不呼叫模組軟體 | 下載固定 PhaBOX2 v2.2 ZIP 或重複使用對方；分別檢查生活型態或宿主資源 |
| `gtdb` | 下載匯入不呼叫模組軟體 | 固定 R232 歸檔並檢查官方 MD5 與中繼資料 |
| `iphop` | 下載匯入不呼叫模組軟體 | 固定 June 2025 rw；先核對官方 checksum，再下載整包並檢查 |
| `antidefense` | `Virome-AntiDefenseFinder` | `defense-finder update --models-dir`，檢查 ADF definitions 與 HMM |
| `dram` | `Virome-DRAM-v` | DRAM 1.5 `prepare_databases`，預設 `--skip_uniref`；匯出設定 |

VirSorter2 和 DRAM 在最終路徑建置，因為內部環境或設定包含絕對路徑，不能隨意移動。
其他庫通常在 `.staging-*` 目錄通過檢查後發布。所有路徑與模組執行時的目錄約定一致。

geNomad、CheckV 和 DefenseFinder 的資料庫版本取決於所裝工具和上游發布。
固定分類參考沿用配套的歷史 marker/分類框架，不聲稱它們是最新 ICTV 體系；
實際來源與驗證記錄寫入版本清單。新專案確定資料庫版本後，應使用獨立目錄更新，
不要混合不同版本的蛋白、模型與分類表。

GTDB-Tk 固定 2.7.2/R232，用於自定義 MAG；iPHoP June 2025 自帶分類來自 GTDB R226，
不能手動替換內部表格來改成 R232。MAG 增強流程仍需在 Linux 上真實驗證跨工具相容性。
DRAM 使用 1.5 的 DRAM-v 介面，不是 DRAM2。

iPHoP 資料庫檢查採用官方內部結構：模型位於 `iPHoP_db/db/rafah_data` 和
`iPHoP_db/db/rewish_models`，宿主中繼資料與參考樹位於 `iPHoP_db/db_infos`。
不要為了滿足舊版驗證器而移動或複製這些子目錄。已有標準資料庫可直接重新執行只讀檢查。
所附環境固定 iPHoP 1.4.1，支援 `--iphop-single-thread-wish`；
`--iphop-max-thread-wish` 僅適用於另外驗證過的 iPHoP 1.4.2+ 環境，舊版本會提前回報錯誤。

## 預覽、檢查與安裝報告

只預覽資料庫安裝位置、環境要求，不下載也不建立目錄：

```bash
MetaVirome download --db_dir "$DB_ROOT" --conda_env_dir "$ENV_ROOT" --plan
```

安裝時已自動檢查。以後需要重新核驗時按原範圍執行。以下為預設範圍，完整安裝須在兩行都補上 `--profile all`。

```bash
MetaVirome set_up_env --conda_env_dir "$ENV_ROOT" --check-only
MetaVirome download --db_dir "$DB_ROOT" --conda_env_dir "$ENV_ROOT" --check-only
```

安裝過 `main-run` 或 MAG 資源時，檢查指令保持相同的 `--profile` 和 `--with-mags`。
環境檢查會寫報告；資料庫檢查只讀、不下載、不建立資料庫目錄。
資料庫只讀檢查通過時輸出 `DATABASE_VALIDATION_STATUS=VALIDATED`。

檢查範圍與安裝時保持一致。安裝完成會輸出：

```text
DATABASE_INSTALL_STATUS=VALIDATED
```

只讀檢查成功輸出 `DATABASE_VALIDATION_STATUS=VALIDATED`。輸出失敗狀態或非零退出碼時，
不能僅憑某個目錄已經出現判斷成功。檔案與路徑驗證不等於已經跑通生物學分析。

正式啟動 `main-run` 時還會重複使用資料庫檢查器，檢查本次主流程實際需要的資料庫檔案、索引、
設定路徑及已有安裝狀態，避免只有空目錄也進入長時間分析。即使鑑定只選擇 geNomad，
預設 AMG 階段仍需 VirSorter2 資料庫；環境與資料庫應按整個流程準備，而不是只按第一步準備。
此預檢不下載資料，也不代替各工具內部的格式和相容性檢查。

```text
MetaVirome_db/logs/install-時間-PID.log
MetaVirome_db/logs/install-時間-PID.validation.json
MetaVirome_db/.install/KEY.json
MetaVirome_db/.install/KEY.validation.json
```

總報告包含本次請求的全部資料庫，包括已重複使用的資料庫；只有工具返回成功且檔案檢查通過，
狀態才寫為 `completed`。日誌盡量包含失敗資料庫、執行指令、行號、下載來源和驗證資訊。

## 使用普通 Conda 環境目錄

這是分步安裝中 `--prefix` 方式的替代方案，兩種方式選擇一種即可。
如果希望使用現有 Conda 的常規環境目錄，可以在原始碼根目錄執行：

```bash
conda env create -f environments/MetaVirome.yml -n MetaVirome
conda activate MetaVirome
python -m pip install --no-deps --no-build-isolation .
ENV_ROOT="$(dirname "$CONDA_PREFIX")"
DB_ROOT="/path/to/MetaVirome_db"
MetaVirome set_up_env --conda_env_dir "$ENV_ROOT"
MetaVirome download --db_dir "$DB_ROOT" --conda_env_dir "$ENV_ROOT"
```

`CONDA_PREFIX` 由成功啟用的 Conda 環境提供；`dirname` 去掉末尾的 `MetaVirome`，
得到實際環境上級目錄，避免猜測環境究竟在 `miniforge3/envs` 還是 `.conda/envs` 下。
也可以透過 `conda env list` 查看完整路徑後手動填寫。
`DB_ROOT` 仍由使用者獨立選擇，與 Conda 安裝目錄無關。
不要把 `--conda_env_dir` 填為 `.../envs/MetaVirome`；其餘工具按固定名稱透過 `--prefix` 建立。
推薦統一獨立目錄，避免與其他專案的同名環境混淆。

## 單獨建立或檢查環境

如果只需要排查某個環境，可從原始碼根目錄使用其對應 YAML。
例如，僅建立缺少的 mapping 環境：

```bash
conda env create -f environments/Virome-mapping.yml -p "$ENV_ROOT/Virome-mapping"
```

有 Mamba 時可將上面的 `conda` 替換為 `mamba`。如果環境已經存在，不要重複建立；
先執行檢查，並查看對應報告。CLI 會驗證後重複使用舊環境；YAML 指紋已記錄且發生變化時會拒絕重複使用。

底層環境安裝指令碼也可建立指定環境，適用於維護或排錯：

```bash
bash environments/install_environments.sh "$ENV_ROOT" Virome-mapping --skip-existing
bash environments/install_environments.sh "$ENV_ROOT" Virome-mapping --check-only
```

省略環境名時，底層指令碼預設包括核心環境在內的全部 19 個環境；它可能重新安裝核心包。
普通使用者用 Step 3 的 `MetaVirome set_up_env` 即可，不必重複執行底層指令碼。

## 使用一體化部署指令碼

從原始碼根目錄執行：

```bash
bash install.sh --prefix /path/to/apps/MetaVirome --profile all --threads 16
source /path/to/apps/MetaVirome/activate_metavirome.sh
```

上例是首頁單目錄安裝的全功能版本。預設範圍省略 `--profile all` 即可。已有完整安裝時無需再執行。需要分盤時使用 Step 1–4。

分階段執行可加 `--stage environments`、`--stage databases` 或 `--stage check`。
各階段使用同樣的安裝根目錄與範圍。單階段完成顯示 `DEPLOYMENT_STATUS=STAGE_COMPLETED`，全程安裝或綜合檢查通過後顯示 `DEPLOYMENT_STATUS=VALIDATED`。成功會產生 `activate_metavirome.sh`，
但不會修改使用者的 `.bashrc`。

## Slurm 資料庫準備範例

先完成軟體環境安裝，按本集群規定調整 CPU、記憶體、分區和限時。
下面只提供模板，不會自動提交；計算節點不能聯網時不要直接套用。

```bash
#!/usr/bin/env bash
#SBATCH --job-name=MetaVirome_DB
#SBATCH --cpus-per-task=16
#SBATCH --mem=128G
#SBATCH --time=96:00:00
#SBATCH --output=MetaVirome_DB.%j.log

set -euo pipefail
source /path/to/miniforge3/etc/profile.d/conda.sh
conda activate /path/to/MetaVirome/MetaVirome_conda_environments/MetaVirome
MetaVirome download --db_dir /path/to/MetaVirome/MetaVirome_db --conda_env_dir /path/to/MetaVirome/MetaVirome_conda_environments -t "$SLURM_CPUS_PER_TASK"
```

128 GB 是範例，不是所有資料庫或參陣列合都適用；特別是安裝 UniRef90 時需重新規劃資源。

## 故障復原

環境求解失敗時，先確認計算節點能存取設定的渠道，再核對安裝日誌中的套件名稱、版本和 build。請勿直接刪除所有版本約束。預覽、檢查和修復時請沿用首次安裝範圍。

1. 先看終端機最後的英文錯誤和提示的日誌檔，確認是網路、空間、環境缺失還是資料不完整。
2. 修復原因後，重新執行未完成的 `set_up_env` 或 `download` 指令。
3. 新開了終端機時，先重新設定 Step 1 的路徑變數，再啟用 `"$ENV_ROOT/MetaVirome"`。
   不必重新 clone，也不要重複建立已經存在的核心環境。

已完成資源檢查後跳過，支援續傳的下載繼續使用快取；安裝器不自動覆蓋或刪除已有資料。
如果提示“資料庫目錄不完整”，不要當作普通網路中斷反復重試，
應按本節下方的故障處理表處理。

日誌位於 `"$ENV_ROOT/logs"` 和 `"$DB_ROOT/logs"`。
需要幫助時，提供失敗指令、日誌路徑和日誌最後約 50 行即可，不必發送大型資料庫檔案。

### 快取、離線遷移與具體故障

統一下載器使用 `.part` 檔案和來源記錄續傳，完整快取儲存 URL、大小、下載日期與 SHA-256。
GTDB/iPHoP 還核對固定官方 MD5；多個驗證算法盡量在一次讀取中完成，減少大型歸檔的重複 I/O。
重複使用完整快取前重新驗證內容，不僅判斷檔案是否存在。

沒有獨立上游 checksum 的資源只能記錄本地 SHA-256，並檢查歸檔/內容結構；
它不等於上游可信 checksum。官方下載器內部的續傳與驗證由其自身管理，
不承諾所有庫都能斷點重建索引。已完成且驗證通過的資料庫不會再下載。

計算節點離線時，優先在聯網節點的最終共享路徑建庫，再讓計算節點只讀使用。
普通資料庫可遷移已驗證目錄；VirSorter2 的嵌套環境和 DRAM 的設定包含絕對路徑，
不能認為簡單複製就完成部署。Conda/PyPI 離線安裝還需完整包快取與 repodata。

| 問題 | 處理方式 |
|---|---|
| 下載中斷 | 修復網路後重跑同一指令，完整資料庫重複使用，可續傳的快取繼續下載 |
| 快取 URL 或 checksum 不匹配 | 保留問題檔案及 sidecar，移到備份目錄後重新取得；不要改 checksum 掩蓋錯誤 |
| 伺服器不支援 Range 或完整 .part 無法續傳 | 完整檔案匹配可信驗證值時會自動發布；無法確認完整性時保留快取，檢查來源後備份並重下，不強行拼接 |
| 資料庫目錄不完整 | 查看逐庫狀態和日誌，保留或移動不完整目標後重建；預設重複使用不是修復 |
| 已發布目錄但狀態仍為 failed/running | 可能在狀態落盤前中斷；先核查日誌、報告和完整性，不自動把它當作已成功安裝 |
| VirSorter2/DRAM 中斷 | 檢查最終目標，備份未完成目錄及相關狀態，再按相同最終路徑重建 |
| DRAM 某個舊下載地址失效 | 從官方取得配套源檔案並使用下面的本地輸入選項；不要拿任意年份的資料替換 |
| 儲存或記憶體不足 | 按容量表申請計算節點和空間，尤其避免在受限登入節點解壓大型庫或建置 DRAM |
| HMM、模型或索引缺失 | 以驗證報告為準，不將官方下載器最後一行“成功”作為完成憑據 |

安裝器不自動刪除舊資料、工作區或快取。確認 Linux 安裝和分析驗證成功後，再自行歸檔或清理
診斷檔案；刪除快取後下一次需要重新下載。不能同時在同一資料庫根目錄執行兩個安裝器。

## 分批準備與本地輸入

普通使用者只需要前面的一行指令。需要單庫排錯時，可使用底層指令碼，例如：

```bash
THREADS=16 bash databases/install_databases.sh /path/to/MetaVirome_db /path/to/MetaVirome_conda_environments genomad checkv --skip-existing
```

支援的 key 見本文資料庫自動準備流程中的表格。底層指令碼預設不重複使用已有目標，顯式加 `--skip-existing` 才檢查後跳過；
CLI `MetaVirome download` 已預設啟用此行為。底層指令碼和 CLI 使用相同安裝流程。

提前在聯網節點下載的歸檔可透過下列環境變數提供，其他庫仍按正常流程安裝：

| 變數 | 用途 |
|---|---|
| `METAVIROME_PHABOX_DB_ARCHIVE` | 本地 PhaBOX2 v2.2 ZIP |
| `METAVIROME_PHABOX_SHA256` | 可選可信 PhaBOX2 SHA-256 |
| `METAVIROME_GTDB_DB_ARCHIVE` | 本地 R232 歸檔，仍檢查固定 MD5 |
| `METAVIROME_IPHOP_DB_ARCHIVE` | 本地 June 2025 rw 歸檔，需配套 `.md5` |
| `METAVIROME_DRAM_INPUT_DIR` | DRAM 配套原始檔案目錄；未提供的資源仍由官方工具下載 |

DRAM 本地輸入支援以下固定檔名。它們應來自已核對的配套發布，而不是任意下載後改名：

```text
profiles.tar.gz                 ko_list.gz
Pfam-A.full.gz                  Pfam-A.hmm.dat.gz
dbCAN-HMMdb.txt                  dbcan_fam_activities.txt
vog.hmm.tar.gz                   vog.annotations.tsv.gz
viral.protein.faa.gz             pepunit.lib
genome_summary_form.tsv          module_step_form.tsv
etc_module_database.tsv          function_heatmap_form.tsv
amg_database.tsv
```

預設保留 DRAM 原始下載檔案，並印出詳細建庫日誌。
本地輸入只減少缺少資源的下載，不自動保證完全離線。特殊設定或遷移後，
按官方 `DRAM-setup.py set_database_locations` / `mv_db_folder` 修正並重新匯出
`dram_db/DRAM_CONFIG.json`。檢查器要求設定中的預設分析資源具有有效絕對路徑。
確實需要 UniRef90 時，在執行安裝指令前設定 `DRAM_INCLUDE_UNIREF=1`，並重新規劃資源。

## 重新開啟終端機及首次使用

關閉終端機後，前面設定的變數不會自動保留；資料庫和環境本身仍然存在。
重新開啟終端機後只需重新設定自己的路徑、啟用核心環境，不要重新建立：

```bash
ENV_ROOT="/path/to/MetaVirome_conda_environments"
DB_ROOT="/path/to/MetaVirome_db"
conda activate "$ENV_ROOT/MetaVirome"
MetaVirome main-run --help
```

若不想每次傳路徑，可在設定上面兩個變數後執行以下指令。

```bash
export METAVIROME_CONDA_ENV_DIR="$ENV_ROOT"
export METAVIROME_DB_DIR="$DB_ROOT"
```

顯式傳入的 `-c`、`-d` 優先。未設定變數時繼續使用原參數。一體化安裝產生的啟用指令碼已匯出這兩個變數。
`main-run --check-only` 在正式執行前核查資源，不產生計畫和執行記錄。`main-run --plan-only` 或 `--dry-run` 只寫計畫。資源預檢失敗時，修復後可用原指令重試。已有執行記錄時仍需遵守續跑規則。
安裝流程只負責軟體與資料庫準備，不會自動開始樣本分析。
開發者若需要在原始碼修改後立即使用，可在核心環境中執行：

```bash
python -m pip install --no-deps --no-build-isolation -e .
```

普通使用者不需要額外做這一步。正式發布前應在新 Linux 目錄完整部署並用小型資料集驗證，
儲存軟體版本、環境定義、資料庫版本和日誌。本文的語法或離線檢查不能代替這些驗證。
### vConTACT3

預設安裝已包含 vConTACT3 3.1.6 和 v230 資料庫。單獨補裝時，從儲存庫根目錄執行以下指令。先設定 `METAVIROME_CONDA_ENV_DIR` 和 `METAVIROME_DB_DIR` 為安裝時使用的絕對路徑。

```bash
conda env create -f environments/Virome-vConTACT3.yml -p "$METAVIROME_CONDA_ENV_DIR/Virome-vConTACT3"
conda run -p "$METAVIROME_CONDA_ENV_DIR/Virome-vConTACT3" vcontact3 version
bash databases/install_databases.sh "$METAVIROME_DB_DIR" "$METAVIROME_CONDA_ENV_DIR" vcontact3 --skip-existing
```

資料庫安裝器呼叫上游 `prepare_databases`。已有 v230 資料時，可將包含 `230.json` 和 `v230/` 的上層目錄連結到 `$METAVIROME_DB_DIR/vConTACT3_db`，再執行上面的資料庫指令檢查。單獨執行 `votus-tax-classification -m genomad` 無需這套環境和資料庫。

## 維護者：參考資料的建置、遷移與發布

本節記錄已有維護指令碼的輸入、索引與歸檔要求，普通使用者使用安裝指令時不需要執行本節指令。
參考資料仍由 Step 4 的統一入口自動準備，不是另一個必需的安裝步驟。

`Tax_db` 包含 RefSeq 病毒蛋白與八級分類對應、VOG marker 與其分類表。整合模式另外使用 `geNomad_db/` 和 `vConTACT3_db/`。

### 自動準備實現

準備好 `Virome-Tax` 環境後，直接執行：

```bash
THREADS=16 bash databases/install_databases.sh \
    /path/to/MetaVirome_db /path/to/MetaVirome_conda_environments tax --skip-existing
```

正常的 `MetaVirome download` 和一體化部署指令碼都已包含這一步，使用者無需單獨執行。自動流程由
`prepare_tax_database.py` 調度，再重複使用 `build_tax_database.py` 的配套核驗和建索引邏輯。

| 來源 | 自動處理方式 |
|---|---|
| NCBI RefSeq viral | 從官方目錄發現全部編號 protein FASTA/GPFF 配對分片，包括目錄中存在的 WP 分片；儲存檔案列表和下載時間 |
| ICTV | 使用凍結的 2022 MSL38 v3 分類表；僅按明確的名稱精確匹配上層七級，不推斷同義詞 |
| VOG | 下載 VOG97 HMM，驗證官方 MD5；只合併配套 marker 表中的 HMM，再建立 HMMER 索引 |
| RefSeq DIAMOND | 保留完整蛋白 accession.version；與 GPFF 中同一 ID 嚴格匹配，產生八級對應並建立索引 |

Tax_db 預設按照[下載來源設定](../databases/tax_sources.json)中記錄的連結、版本和驗證值，
自動下載配套參考資料、核驗並建立索引。使用者只需執行 Step 4 的 `MetaVirome download`，
無需提前準備已有 Tax_db 或手動打包匯入。下載的是參考資料，不會下載或執行外部專案的
Python/Shell 指令碼。執行日誌為英文。

注意：這裡採用凍結的歷史 marker/ICTV 分類框架，**不等於最新 ICTV 分類體系**。
RefSeq 來源是初次安裝時的官方目錄快照；上層未匹配的 rank 填 `NA`，species 位置沿用
NCBI organism 標簽，不聲稱它一定是 ICTV 目前認可物種。無精確版本 GPFF 的蛋白同步從
FASTA 和分類表排除，排除數量寫入日誌及來源清單。更換分類體系須整體更新配套參考，
不能只把 VOG97 換成 latest，或將 MSL38 的名稱對應解釋成目前分類。

快取位於 `MetaVirome_db/.downloads/tax/`，支援下載斷點續傳和完整檔案驗證後重複使用。
RefSeq 分片列表、大小及修改標識首次下載後凍結，重試不重新刷新列表；未完成分片的上游
檔案發生變更時停止，完整快取核驗後可直接重複使用。固定參考檔案驗證 Git blob，VOG97
驗證官方 MD5；RefSeq 記錄本地 SHA-256 並由 gzip 讀取驗證壓縮完整性，這不等同於官方
發布驗證。來源、數量及各檔案驗證值儲存在最終 `Tax_db_manifest.json`。

失敗時保留快取、來源工作目錄及日誌；目標 `Tax_db/` 只在核驗及索引建立成功後發布。
若官方目前目錄在兩次下載間更新，舊分片不可用或配套失敗時會回報錯誤；應使用新資料庫根目錄
重新下載並建置，不要隨意混入另一批檔案。自動準備暫估 30–120 分鐘、4–8 GB 記憶體，
預留至少 10 GB 磁碟；取決於網路和 RefSeq 規模，尚未經過本專案 Linux 全量安裝實測。

### 維護者：從成套輸入建置索引

指令碼 `build_tax_database.py` 負責核對配套輸入、建立 DIAMOND 與 HMMER 索引和產生版本
清單。分類對應必須先完成整理；指令碼不會把目前 ICTV 分類自動套到任意年份的蛋白資料上。

源目錄包含以下四個檔案（此處用 `.faa` 代替安裝後的 `.dmnd`，且尚未產生四個 HMMER 索引）：

```text
tax_sources/
├── NCBI_RefSeq_viral.faa
├── pro2ictv_8_rank_tax.txt
├── marker_VOG.hmm
└── VOG_marker_table.txt
```

#### RefSeq 病毒蛋白與 ICTV 對應

從 [NCBI RefSeq viral](https://ftp.ncbi.nlm.nih.gov/refseq/release/viral/) 下載同一發布時點的
全部 `viral.*.protein.faa.gz` 以及配套 `protein.gpff.gz`。保留檔案列表、下載日期和官方
驗證資訊，解壓後合併蛋白檔案。GPFF 的蛋白 ACCESSION/VERSION、SOURCE/ORGANISM 和
分類資訊用於把每條蛋白連線到其來源病毒，再對應到
[ICTV Master Species List](https://ictv.global/msl)。

不要僅按名稱相似度強行配對物種。記錄名稱變更、同義詞和精確匹配策略；缺少可靠分類時
使用空欄位或 `NA`。指令碼要求八個位置固定為：

```text
realm;kingdom;phylum;class;order;family;genus;species
```

`pro2ictv_8_rank_tax.txt` 為無表頭 TSV：

```text
YP_000001.1	Duplodnaviria;Heunggongvirae;Uroviricota;Caudoviricetes;NA;NA;NA;NA
```

範例中的 `\t` 表示一個實際 Tab。第一欄必須與對應 `.faa` 的首個 header token 完全一致，
包括 `.1` 等版本編號；不允許只在其中一個檔案中刪除版本編號。每個蛋白在表中保留一行。
若維護者決定排除無法註解的蛋白，應同步從 `.faa` 與對應中排除，不能只更新其中之一。

#### VOG marker

從 [VOGDB](https://vogdb.org/) 取得同一版本的 HMM 和 annotation/taxonomy 資訊。
`marker_VOG.hmm` 應只合併經過選擇的病毒分類 marker；不是把所有 VOG 無差別地拼接後
作為分類 marker。儲存 marker 選擇依據和版本。

`VOG_marker_table.txt` 使用 Tab 分隔，格式為：

```text
#VOG	Function	Taxonomy (LCA)
VOG00001	Major capsid protein	Duplodnaviria;Heunggongvirae;Uroviricota;Caudoviricetes;NA;NA
```

marker HMM 的每個 `NAME` 必須與表格第一欄一一對應。LCA 分類按已知 rank 填寫；不能把
缺失等級擠掉導致後續欄位錯位。指令碼會呼叫 `hmmpress` 建立 `.h3f/.h3i/.h3m/.h3p`。

#### 建置指令

先建立 `sources.json`，用實際版本、地址、日期和授權替換以下範例文字：

```json
{
  "refseq": {"release": "填寫實際發布號", "date": "YYYY-MM-DD", "url": "填寫來源", "license": "填寫使用條款"},
  "ictv": {"release": "填寫實際MSL版本", "url": "填寫來源"},
  "vog": {"release": "填寫實際VOG版本", "selection": "填寫marker篩選依據", "url": "填寫來源"}
}
```

```bash
conda activate /path/to/MetaVirome_conda_environments/Virome-Tax

python databases/build_tax_database.py \
    --source /path/to/tax_sources \
    --output /path/to/builds/Tax_db \
    --release MetaVirome-Tax-YYYYMMDD \
    --source-metadata /path/to/tax_sources/sources.json \
    --threads 16
```

只有建置成功才會出現 `TAX_DB_STATUS=SUCCESS`；`Tax_db_manifest.json` 記錄來源、輸入
SHA-256、數量和 DIAMOND 版本。目標目錄存在時會拒絕覆蓋；失敗後保留臨時目錄供診斷。
這一步不執行病毒序列分類測試，維護者還應使用小型已知分類測試集檢查註解結果。

目前歷史輸入約 0.81 GB，索引建置通常預留 10–60 分鐘、4–8 GB 記憶體和至少 3–5 GB
空閑磁碟。更新為更大參考集合時，應按源資料大小重新規劃；原始資料整理與分類人工核驗
可能需要數小時至數天，不能與單純解壓安裝時間混為一談。

### 發布

建置後使用 `package_tax_database.sh` 產生 `.tar.gz` 和 `.sha256`，連同來源清單、版本說明
和授權資訊一起儲存。確認資料允許再分發後再發布。預設安裝按下載來源設定自動取得配套
資料並建庫，不依賴維護者另行發布的 Tax_db 整庫歸檔。

## 官方來源與引用

- [VIBRANT](https://github.com/AnantharamanLab/VIBRANT)
- [VirSorter2](https://github.com/jiarong/VirSorter2)
- [geNomad](https://portal.nersc.gov/genomad/installation.html)
- [CheckV](https://pypi.org/project/checkv/)
- [PhaBOX2](https://github.com/KennthShang/PhaBOX/wiki)
- [GTDB-Tk](https://ecogenomics.github.io/GTDBTk/installing/index.html)
- [iPHoP](https://github.com/simroux/iphop) 與 [官方資料目錄](https://portal.nersc.gov/cfs/m342/iphop/db/)
- [VOGDB release 97](https://vogdb.org/vogdb/97)
- [NCBI RefSeq viral](https://ftp.ncbi.nlm.nih.gov/refseq/release/viral/)
- [ICTV](https://ictv.global/msl)
- [vConTACT3 資料庫說明](https://vcontact3.readthedocs.io/en/latest/databases.html)
- [DRAM 1.x](https://github.com/BortonWrightonLabs/DRAM/wiki/2.-How-to-Install-and-Set-Up-DRAM)
- [DefenseFinder / AntiDefenseFinder](https://github.com/mdmparis/defense-finder)

所有來源具有各自的版本、引用和使用要求。安裝完成不代表可以忽略原軟體與資料庫的引用。
