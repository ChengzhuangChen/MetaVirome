# MetaVirome 完整安装说明

[English](INSTALL.md) · **简体中文** · [繁體中文](INSTALL.zh-TW.md) · [项目首页](../README.zh-CN.md) · [更新日志](../CHANGELOG.md)

适用于 MetaVirome v0.1.2 和 Linux x86_64。先选一种安装方式，两种方式使用相同的安装范围，完成后都不会自动运行样本分析。

| 使用场景 | 从这里开始 |
|---|---|
| 软件和数据库放在同一父目录 | [单目录快速安装](#单目录快速安装) |
| 软件与数据库分盘、复用共享数据库、先预览下载清单 | [分步安装 Step 1](#step-1获取源码并设置路径) |
| 已装好，重新登录服务器 | [重新打开终端](#重新打开终端及首次使用) |
| 安装中断或检查失败 | [故障恢复](#故障恢复) |

## 单目录快速安装

先确认[运行条件](#安装前确认)、[安装范围](#先选安装范围)和[磁盘空间](#空间和时间估算)。**默认主流程也包含体积较大的 iPHoP 数据库**。请把示例路径改为容量充足的可写绝对路径，已有源码时直接进入项目根目录。

```bash
git clone https://github.com/ChengzhuangChen/MetaVirome.git
cd MetaVirome
PREFIX="/path/to/MetaVirome-install"
bash install.sh --prefix "$PREFIX"
```

默认安装主流程。需全功能安装时，在执行前给最后一行加上 `--profile all`。命令成功退出并显示 `DEPLOYMENT_STATUS=VALIDATED` 后，运行以下命令进入环境。

```bash
source "$PREFIX/activate_metavirome.sh"
MetaVirome --version
```

输出版本应为 `0.1.2`。至此安装完成，**无需再执行 Step 1–4**。下次登录只需加载 Conda，再用实际路径执行 `source /path/to/MetaVirome-install/activate_metavirome.sh`。按阶段安装见[一体化部署脚本](#使用一体化部署脚本)。

## 阅读顺序与目录

分盘安装时按 Step 1–4 顺序执行。其他章节用于查询选项、核验和排错。

- [先选安装范围](#先选安装范围)
- [安装流程示意图](#安装流程示意图)
- [安装前确认](#安装前确认)
- [Step 1：获取源码并设置路径](#step-1获取源码并设置路径)
- [Step 2：安装核心环境](#step-2安装核心环境)
- [Step 3：一行安装其余工具环境](#step-3一行安装其余工具环境)
- [Step 4：一行安装数据库](#step-4一行安装数据库)
- [安装范围与参数](#安装范围与参数)
- [全部环境及版本约束](#全部环境及版本约束)
- [空间和时间估算](#空间和时间估算)
- [安装后的目录](#安装后的目录)
- [数据库自动准备流程](#数据库自动准备流程)
- [预览、检查与安装报告](#预览检查与安装报告)
- [使用普通 Conda 环境目录](#使用普通-conda-环境目录)
- [单独创建或检查环境](#单独创建或检查环境)
- [使用一体化部署脚本](#使用一体化部署脚本)
- [Slurm 数据库准备示例](#slurm-数据库准备示例)
- [故障恢复](#故障恢复)
- [分批准备与本地输入](#分批准备与本地输入)
- [重新打开终端及首次使用](#重新打开终端及首次使用)
- [维护者：参考数据的构建、迁移与发布](#维护者参考数据的构建迁移与发布)
- [官方来源与引用](#官方来源与引用)

## 安装流程示意图

图中的 `ENV_ROOT` 和 `DB_ROOT` 都由用户指定，**可以位于不同磁盘**；
两条分支在数据库安装命令处汇合，不表示它们必须放在同一个目录。

```mermaid
flowchart TD
    A["获取源码，并确认 Conda 可用"] --> B["自定义两个安装路径"]
    B --> C["ENV_ROOT：环境上级目录"]
    B --> D["DB_ROOT：数据库根目录"]
    C --> E["创建并激活核心环境"]
    E --> F["安装其余工具环境"]
    F --> G["统一安装数据库"]
    D --> G
    G --> H["自动预检、下载、建索引并验证"]
    H --> I{"检查是否通过？"}
    I -- 是 --> J["安装完成"]
    I -- 否 --> K["查看英文日志，修复原因"]
    K --> G
```

文字版：获取源码并准备 Conda → 分别选择环境和数据库路径 → 核心环境 →
其余工具环境 → 数据库自动安装与校验。下文四步与此图对应。

## 安装前确认

```bash
uname -sm
bash --version
conda --version
conda info
for tool in git flock tee sha256sum awk find tar gzip wget; do
    command -v "$tool" || echo "Missing: $tool"
done
```

确认输出为 `Linux x86_64`。如有 `Missing` 提示，请先补齐相应工具。用 `conda info` 确认包缓存路径，并核对该分区的可用空间与个人配额。

- 使用 Linux x86_64 服务器，已安装或加载 Conda，并能访问软件与数据库下载站点。
- 系统需有 Bash 4+、Git、flock、tee、sha256sum、awk、find、tar、gzip，以及 curl 或 wget。
  部分官方下载器还需要 wget；缺少时请联系集群管理员。Mamba 可选。
- 完整软件环境、包缓存及安装临时文件合计先按约 **100–150 GB** 规划；
  数据库建议另预留至少 **1 TB**，样本分析输出另计。
  这些是保守规划预算，不是 Linux 实测最低要求；详见本文[空间和时间估算](#空间和时间估算)。
- 大型数据库准备可能需要数小时至数天。不要在限时、低内存的登录节点持续运行；
  先确认本集群允许联网和长时间运行的节点。

## 先选安装范围

| 使用需求 | Step 3、Step 4 和后续检查使用相同选项 | 含核心的环境数 | 数据库目标数 |
|---|---|---:|---:|
| 已有组装结果，使用默认主流程 | `--profile main-run`，可省略 | 15 | 9 |
| 默认主流程加自定义 MAG 支持 | `--with-mags` | 16 | 10 |
| 独立质控组装或全部可选方法 | `--profile all` | 19 | 12 |

PhaBOX2 和 CHERRY 可以共享资源，数据库目标数不等于下载次数。安装范围与病毒鉴定的 `--methods all` 含义不同。

## Step 1：获取源码并设置路径

以下命令获取 GitHub 默认分支的当前源码。本手册对应 0.1.2 版。

```bash
git clone https://github.com/ChengzhuangChen/MetaVirome.git
cd MetaVirome
```

如果已经下载源码，直接进入包含 `pyproject.toml` 的项目根目录即可。

**用户可以分别自定义 Conda 环境和数据库的安装路径。** 两者不必位于同一目录、
同一磁盘，也不必位于源码目录或 Conda 自身的安装目录中。
只需把下面**两行**改成自己的可写目录；统一用 `/path/to/` 表示用户自选的实际路径：

```bash
ENV_ROOT="/path/to/MetaVirome_conda_environments"
DB_ROOT="/path/to/MetaVirome_db"
export METAVIROME_CONDA_ENV_DIR="$ENV_ROOT"
export METAVIROME_DB_DIR="$DB_ROOT"
```

- `ENV_ROOT` 对应 `--conda_env_dir`：所有 MetaVirome Conda 环境的**上级目录**。
  核心环境实际安装在 `"$ENV_ROOT/MetaVirome"`，其他工具环境安装在其并列子目录中。
- `DB_ROOT` 对应 `--db_dir`：统一数据库的**根目录**。各数据库由脚本安装到它的子目录，
  不要将 `--db_dir` 填成某一种数据库的子目录。

两处 `/path/to/` 可以分别替换成不同的实际路径，不是程序写死的目录；
例如 `ENV_ROOT="/path/to/virome_envs"`、`DB_ROOT="/path/to/virome_db"` 同样可以。
**可自定义的是这两个根路径；内部环境名和数据库子目录名由程序约定，不应随意改名。**

希望放在同一位置时，也可分别设置为 `/path/to/MetaVirome/MetaVirome_conda_environments`
和 `/path/to/MetaVirome/MetaVirome_db`，后续命令完全相同。
只需执行符合自己情况的一组路径设置；不要把所有示例依次执行，以免覆盖刚设置的变量。
已有安装时填写原来的目录，无需移动数据。

安装位置需要有写入权限、足够容量，并且后续运行任务的节点能够访问。
后续命令按顺序在**同一个终端**执行，直接使用这两个变量，并保留双引号。
为兼容各第三方软件的内部脚本，实际安装和分析路径建议仅使用英文字母、数字、下划线、
短横线和目录分隔符，不含空格、中文或 Shell 特殊字符。安装器能正确传递带空格的路径，
但这不代表所有第三方分析工具都支持这种路径。

## Step 2：安装核心环境

新版核心环境 YAML 已包含打包所需的 setuptools 77.0.3 或更高版本。复用旧核心环境时，先激活该环境，用 `python -m pip show setuptools` 查看版本。若版本偏低，在该核心环境中运行 `conda install "setuptools>=77.0.3"` 后再安装 MetaVirome。其他工具环境无需调整。

MetaVirome 依赖多种生物信息学软件，不同工具的 Python 和软件版本要求不同，因此推荐
独立 Conda 环境，避免把全部依赖装入系统 Python、`base` 或同一个分析环境。
服务器需先安装或加载 Conda，可使用 [Miniforge](https://github.com/conda-forge/miniforge)
或 [Miniconda](https://www.anaconda.com/docs/getting-started/miniconda/main)。

完整安装共 **19 个环境：1 个核心环境和 18 个工具环境**。推荐集中放在
`MetaVirome_conda_environments` 目录中，它是所有环境的上级目录，不是其中某一个环境。
各环境通过 `--prefix` 创建，仍由现有 Conda 管理，不需要再安装一套 Conda。
Conda 包缓存可能位于另一分区，应分别检查环境目录和缓存目录的空间。

```bash
source "$(conda info --base)/etc/profile.d/conda.sh"
conda env create -f environments/MetaVirome.yml -p "$ENV_ROOT/MetaVirome"
conda activate "$ENV_ROOT/MetaVirome"
python -m pip install --no-deps --no-build-isolation .
MetaVirome --version
MetaVirome --help
MetaVirome download --plan
```

最后一行只预览目标，不下载数据库或创建目录。此时工具环境尚未安装，显示缺失是正常的。若计划使用全功能范围，预览和后续两步都加 `--profile all`。

能看到包含 `set_up_env`、`download`、`main-run` 和 `run` 的帮助，说明核心命令可用。
命令入口由安装包自动生成，不需要额外 chmod 或手工修改 PATH。
四个 DeePhage 模型随项目提供，不需要单独安装。

核心环境已创建过时，不要再次执行 `conda env create`；激活它后继续未完成的步骤。
部分 YAML 来自已有集群的可运行环境导出，但整套 MetaVirome 尚未经过全新 Linux
部署实测，不能据此声称已充分测试或保证固定安装时间。

## Step 3：一行安装其余工具环境

```bash
MetaVirome set_up_env --conda_env_dir "$ENV_ROOT"
```

默认安装主流程所需的 14 个工具环境。核心环境不会被重新创建或重复安装；已有工具环境先检查后复用。
新建环境时，安装器把 YAML 中写死的清华镜像 URL 转成标准渠道名并去重，按当前 Conda 配置解析。转换结果保存在环境根目录的 `.install/*.resolved.yml`。原始 YAML 保持不变。直接运行 `conda env create` 时，Conda 只读取指定的 YAML，不执行下述重试。

**旧版 Conda 软件包的兼容处理**

安装 VIBRANT、DeePhage 和 MetaPop 时，安装器优先使用原始构建。若 Conda 或 Mamba 报告缺包或依赖冲突，且尚未创建目标环境目录，安装器会自动重试一次。对于带哈希值的普通构建号，重试允许选用同一版本的其他构建，保留 pip 依赖以及 MKL、OpenBLAS 等指定变体。日志中的 `[RETRY]` 表示已触发重试，实际使用的配置保存在 `$ENV_ROOT/.install/<环境名>.compat.yml`。

如需严格使用原始构建，可在安装命令前加上 `METAVIROME_STRICT_BUILDS=1`。已有环境不会被覆盖。如果渠道中已没有所需版本，重试也无法解决。

该命令也会检查提前安装的核心环境、其专用命令入口，以及已安装包内四个 DeePhage 模型
的 SHA-256，而不是只判断核心目录存在。模型缺失或损坏时先修复核心包，再继续安装工具环境。
首次复用通过检查的工具环境时会记录当前 YAML 的校验值，后续 YAML 发生变化时拒绝静默复用。
运行检查不等于重新求解并证明所有包都与 YAML 完全一致；原导出版本仍需在 Linux 新安装中验证。

此步骤成功结束后，再安装数据库。

安装检查覆盖所选范围内的工具环境（完整范围为 18 个），并在各工具自己的 Python 环境中启动相应 MetaVirome 封装脚本的 `--help`，
而不仅是检查命令文件存在。检查报告的 `wrappers` 字段记录启动返回码；出现导入或
语法错误时不会报告该环境通过。这仍不是完整分析测试，正式使用前需用小数据验证。
VIBRANT、DeePhage 和 MetaPop 保留原 YAML 的 Python 3.7、3.6 和 3.7 版本，
封装脚本已采用兼容实现，无需为了 MetaVirome 的日志或结果整理而升级旧工具依赖。

`--conda_env_dir "$ENV_ROOT"` 指定其余工具环境的安装位置，不是固定安装到当前目录，
也不是填 `"$ENV_ROOT/MetaVirome"`。使用已有 Conda 的常规 `envs/` 目录也是可选方案，
详见本文[使用普通 Conda 环境目录](#使用普通-conda-环境目录)。

## Step 4：一行安装数据库

```bash
MetaVirome download --db_dir "$DB_ROOT" --conda_env_dir "$ENV_ROOT"
```

`--db_dir` 决定数据库安装在哪里；`--conda_env_dir` 告诉安装器到哪里调用已经装好的软件。
它不会要求数据库与环境同盘，也不会根据当前工作目录替换用户指定的安装位置。

安装器先检查本次建库所需的全部环境和工具入口，再依次下载、建索引并校验。
默认 8 线程，需要时可在命令末尾加 `-t 16`。示例进度：

```text
[1/9] Installing database: vibrant
[DONE 1/9] vibrant -> ...
...
DATABASE_INSTALL_STATUS=VALIDATED
```

实际数量取决于安装范围和已完成的资源。命令成功退出并出现
`DATABASE_INSTALL_STATUS=VALIDATED`，表示本次请求的数据库通过安装检查。
**安装过程已自动检查，无需立刻再重复检查一遍。**

默认准备主流程资源；已完成且检查通过的数据库会复用，不会重复下载或静默升级。
数据库文件检查通过不等于完成生物学分析，正式发布前仍需 Linux 小型数据集验证。

`download --check-only` 除检查文件和配置外，也检查已有 `.install/<数据库>.json`：
若记录为 `running`、`failed` 或记录损坏，即使关键文件已经存在，也不会报告验证通过。
没有安装记录的外部导入数据库仍可接受结构检查，但这不构成来源、版本或完整内容的证明。
不要删除失败记录来伪装成功；请保留日志并核查未完成的安装。

## 安装范围与参数

下面显式指定默认范围。若需所有工具和数据库，请把两行的 `main-run` 同时换成 `all`。

```bash
MetaVirome set_up_env --conda_env_dir "$ENV_ROOT" --profile main-run
MetaVirome download --db_dir "$DB_ROOT" --conda_env_dir "$ENV_ROOT" --profile main-run
```

默认主流程含核心在内共 15 个环境。有自定义 MAG 宿主预测需求时，
**两条命令都追加** `--with-mags`，共 16 个环境；全功能安装已经包含它。
不要混用不同安装范围，否则可能缺少可选环境或数据库。

### set_up_env 参数

`--conda_env_dir` / `-c` 指定环境上级目录。`--profile all` 安装全部功能。
`--profile main-run` 仅准备默认主流程工具，`--with-mags` 为该范围增加 GTDB-Tk。
`--check-only` 只检查已安装工具并写报告，不创建或更新环境。
`--help` / `-h` 显示英文帮助。不存在的环境或缺失的入口会报错，不会因目录存在就认为安装完成。

### download 参数

下面的参数只控制数据库准备，不会自动替代软件环境安装：

| 参数 | 必须 | 默认值 | 说明 |
|---|---|---|---|
| `--db_dir` / `--db-dir` / `-d` | 未设置环境变量时必填 | `METAVIROME_DB_DIR` | 数据库根目录，推荐绝对路径 |
| `--conda_env_dir` / `--conda-env-dir` / `-c` | 未设置环境变量时必填 | `METAVIROME_CONDA_ENV_DIR` | 已创建的软件环境上级目录 |
| `--threads` / `-t` | 否 | 8 | 建库线程数 |
| `--profile` | 否 | `main-run` | `all` 为全部数据库；`main-run` 为默认主流程需要的数据库 |
| `--with-mags` | 否 | 关闭 | 为 `main-run` 增加 GTDB R232；`all` 已包含 |
| `--plan` | 否 | 关闭 | 只预览安装目标和所需环境，不下载、不创建目录 |
| `--check-only` | 否 | 关闭 | 只读检查现有数据库，不下载、不修改数据库 |
| `--help` / `-h` | 否 | 无 | 英文参数说明与示例 |

`--plan` 与 `--check-only` 不能同时使用。已有数据库默认检查后复用，不提供自动覆盖或
静默升级；这也不是修复不完整数据库的选项。

默认主流程需要九类数据库：`vibrant virsorter2 genomad checkv tax vcontact3 iphop antidefense dram`。
自定义 MAG 增加 `gtdb`；PhaTYP 生活方式方法需要 `phabox2`，PhaBOX2 宿主方法需要 `cherry`。
默认 DeePhage 的模型随源码和安装包提供，QC/组装、mapping、vRhyme、MetaPop 不另下载数据库。

## 全部环境及版本约束

| 环境 | 主要用途 |
|---|---|
| `MetaVirome` | 主命令、模块调度和 MetaVirome Python 依赖 |
| `Virome-qc_assembly` | fastp、MEGAHIT、metaSPAdes、MetaQUAST |
| `Virome-VIBRANT` | VIBRANT 病毒鉴定 |
| `Virome-VirSorter2` | VirSorter2 病毒鉴定及 DRAM-v 输入准备 |
| `Virome-geNomad` | geNomad 病毒鉴定和分类学注释 |
| `Virome-CheckV` | CheckV 病毒质量评估 |
| `Virome-MMseqs2` | MMseqs2 vOTU 聚类 |
| `Virome-Tax` | DIAMOND 与 HMMER 分类证据搜索 |
| `Virome-vConTACT3` | vConTACT3 基因共享网络 |
| `Virome-DeePhage` | 内置 DeePhage 模型推断 |
| `Virome-PhaBOX2` | PhaBOX2/PhaTYP 生活方式预测 |
| `Virome-mapping` | Bowtie2、SAMtools、CoverM |
| `Virome-vRhyme` | vRhyme 病毒分箱 |
| `Virome-MetaPop` | MetaPop 多样性分析 |
| `Virome-DRAM-v` | DRAM-v AMG 注释和汇总 |
| `Virome-AntiDefenseFinder` | DefenseFinder/AntiDefenseFinder 抗防御系统预测 |
| `Virome-iPHoP` | iPHoP 宿主预测 |
| `Virome-CHERRY` | PhaBOX2/CHERRY 宿主预测及 MAG 证据 |
| `Virome-GTDB-Tk` | GTDB-Tk MAG 分类和 de novo 建树 |

### 环境文件来源与约束

软件环境主要来自 Linux 集群环境的完整导出，保留依赖版本和 build，移除了原服务器的绝对路径。

其中有四个例外：

- `Virome-vConTACT3.yml` 使用 `vcontact3_nobuild.yaml` 导出的依赖和版本，保留原频道顺序，不锁定构建号。

- `MetaVirome.yml` 是新项目的核心 Python 环境，原导出目录中没有对应环境，因此根据
  `pyproject.toml` 构建。
- `Virome-qc_assembly.yml` 以完整 `miniforge__Assemby.yml` 为主体，并补入完整 QC 环境中
  已验证的 `fastp=1.0.1`。
- `Virome-DRAM-v.yml` 在原导出目录中没有对应环境，因此采用 DRAM 1.5 官方环境依赖和
  `DRAM-bio==1.5.0`。

`Virome-GTDB-Tk.yml` 明确来自完整的 `miniforge__gtdbtk-2.7.2.yml`，使用
`gtdbtk=2.7.2`，不使用 2.6.1 环境。

### 随项目提供的环境文件

安装时只需使用本仓库 `environments/` 中的文件，不需要获取原集群的导出文件。
`set_up_env` 会根据安装范围自动选择这些 YAML，无需逐个执行表中的文件。

| 环境 | 本项目提供的 YAML |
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

### 环境与数据库是两件事

YAML 负责软件和依赖，不包含大型数据库。Step 3 成功后仍需 Step 4。
GTDB-Tk 固定为 2.7.2；YAML 不写入原集群的 `GTDBTK_DATA_PATH`，
MetaVirome 运行时根据 `DB_ROOT/GTDB_R232_db` 设置该路径。
完整导出文件面向 Linux x86_64，包含固定 build，不能保证在所有服务器上求解成功。
若自动重试仍失败，先核对日志中的包名、版本和渠道。若已有部分创建的目录，请保留现场，在新目录中验证。

## 空间和时间估算

下表为容量规划范围，不是本项目全新 Linux 安装实测。时间假设约 100–300 Mbps 网络、
8–16 线程与普通 HPC 存储；实际受网速、上游限速、CPU、内存和并行文件系统影响。

| 数据库目录 | 参考来源 | 下载量 | 最终空间 | 建议安装前空闲空间 | 预计安装时间 |
|---|---|---:|---:|---:|---|
| `VIBRANT_db` | VIBRANT 1.2.1 配套数据 | 约 10–12 GB | 约 11–12 GB | ≥25 GB | 15–60 分钟 |
| `VirSorter2_db` | 所装 VirSorter2 的官方 setup | 约 10 GB | 约 10–12 GB | ≥20 GB | 10–45 分钟 |
| `geNomad_db` | 所装 geNomad 提供的官方数据库 | 约 2–3 GB | 约 2.5–3 GB | ≥6 GB | 5–20 分钟 |
| `checkv_db` | CheckV 官方数据库 | 约 6–7 GB | 约 6–7 GB | ≥14 GB | 10–40 分钟 |
| `Tax_db` | RefSeq viral、ICTV、VOG97 配套参考 | 暂估 0.5–3 GB | 暂估 1–4 GB | ≥10 GB | 30–120 分钟 |
| `vConTACT3_db` | [v230](https://doi.org/10.5281/zenodo.15598380) | 约 2.1 GB | 待实测 | 需另留解压空间 | 视网络而定 |
| `phabox2_db` | PhaBOX2 v2.2 | 约 0.66 GB | 约 2–4 GB | ≥6 GB | 5–30 分钟 |
| `cherry_db` | 与 PhaBOX2 共用 | 已有配套库时不再下载 | 链接几乎不增加 | 同上 | 验证后建链接通常 <1 分钟 |
| `GTDB_R232_db` | GTDB-Tk R232 | 约 56.63 GB | 约 100 GB | ≥170 GB | 2–12 小时 |
| `iPHoP_db` | iPHoP June 2025 rw | 约 298.8 GB | 约 300–500 GB | ≥650 GB | 8–72 小时 |
| `antidefense-finder_db` | DefenseFinder/AntiDefenseFinder 模型 | 约 10–50 MB | 约 10–50 MB | ≥200 MB | 1–5 分钟 |
| `dram_db` | DRAM 1.5，默认不含 UniRef90 | 约 20–30 GB | 约 30 GB | ≥150 GB | 2–8 小时 |

“空闲空间”包括缓存、解压与最终数据，不是在最终空间之外再加一次；上游库更新和保留
构建工作区可能增加实际占用。298.8 GB 在 100 Mbps 下仅传输已约需 7 小时，10 Mbps
下约 66 小时，还要加上校验、解压和索引时间。

完整安装建议至少 1 TB 可用磁盘，Conda 环境与包缓存另计。
普通下载解压通常预留 8–32 GB 内存；分类参考整理建议 4–8 GB；DRAM 默认建库可需要
64–128 GB 或更多。若主动安装 UniRef90，最终空间可能超过 500 GB，
建库可能需要约 512 GB 内存，需重新规划至少 1.5 TB 级空间。
这些范围不能替代集群资源申请与实际监测。

## 安装后的目录

以下子目录自动创建，分析时通常只需提供共同的 `DB_ROOT`：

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

完整源码应提交 `databases/` 脚本和文档，不提交本机 `database/` 数据副本。
只安装默认主流程时，可选目录可以不存在。正常安装无需手动修改目录名称。

环境目录与数据库目录独立，两个根目录中的 `/path/to/` 可以不同。环境目录示意如下：

```text
/path/to/MetaVirome_conda_environments/
├── MetaVirome/
├── Virome-VIBRANT/
├── Virome-mapping/
├── Virome-GTDB-Tk/
└── ... (see the complete environment table above)
```

## 数据库自动准备流程

1. 解析安装范围并去重，检查必要环境、已有数据状态和本地输入。
2. 获取数据库根目录锁，记录本次英文安装日志；同一根目录不允许并行写入。
3. 按固定顺序下载、导入或调用官方建库工具。大多数库在临时目录准备后才发布。
4. 检查关键数据、模型、HMMER/DIAMOND 索引及配置文件；失败不记为完成。
5. 保存逐库状态和验证报告，最后对本次全部请求数据库生成总报告。

| key | 建库时使用的环境 | 默认准备方式 |
|---|---|---|
| `vibrant` | `Virome-VIBRANT` | Bioconda `download-db.sh`；检查三类 HMM 与 pressed 索引 |
| `virsorter2` | `Virome-VirSorter2` | `virsorter setup -d ... -j ...` |
| `genomad` | `Virome-geNomad` | `genomad download-database` |
| `checkv` | `Virome-CheckV` | `checkv download_database` |
| `tax` | `Virome-Tax` | 自动获取配套参考、生成映射并建立 DIAMOND/HMMER 索引 |
| `vcontact3` | `Virome-vConTACT3` | 准备 v230 参考库，检查 `230.json` 和 `v230/` |
| `phabox2` / `cherry` | 下载导入不调用模块软件 | 下载固定 PhaBOX2 v2.2 ZIP 或复用对方；分别检查生活方式或宿主资源 |
| `gtdb` | 下载导入不调用模块软件 | 固定 R232 归档并检查官方 MD5 与元数据 |
| `iphop` | 下载导入不调用模块软件 | 固定 June 2025 rw；先核对官方 checksum，再下载整包并检查 |
| `antidefense` | `Virome-AntiDefenseFinder` | `defense-finder update --models-dir`，检查 ADF definitions 与 HMM |
| `dram` | `Virome-DRAM-v` | DRAM 1.5 `prepare_databases`，默认 `--skip_uniref`；导出配置 |

VirSorter2 和 DRAM 在最终路径构建，因为内部环境或配置包含绝对路径，不能随意移动。
其他库通常在 `.staging-*` 目录通过检查后发布。所有路径与模块运行时的目录约定一致。

geNomad、CheckV 和 DefenseFinder 的数据库版本取决于所装工具和上游发布。
固定分类参考沿用配套的历史 marker/分类框架，不声称它们是最新 ICTV 体系；
实际来源与校验记录写入版本清单。新项目确定数据库版本后，应使用独立目录更新，
不要混合不同版本的蛋白、模型与分类表。

GTDB-Tk 固定 2.7.2/R232，用于自定义 MAG；iPHoP June 2025 自带分类来自 GTDB R226，
不能手动替换内部表格来改成 R232。MAG 增强流程仍需在 Linux 上真实验证跨工具兼容性。
DRAM 使用 1.5 的 DRAM-v 接口，不是 DRAM2。

iPHoP 数据库检查采用官方内部结构：模型位于 `iPHoP_db/db/rafah_data` 和
`iPHoP_db/db/rewish_models`，宿主元数据与参考树位于 `iPHoP_db/db_infos`。
不要为了满足旧版校验器而移动或复制这些子目录。已有标准数据库可直接重新运行只读检查。
所附环境固定 iPHoP 1.4.1，支持 `--iphop-single-thread-wish`；
`--iphop-max-thread-wish` 仅适用于另外验证过的 iPHoP 1.4.2+ 环境，旧版本会提前报错。

## 预览、检查与安装报告

只预览数据库安装位置、环境要求，不下载也不创建目录：

```bash
MetaVirome download --db_dir "$DB_ROOT" --conda_env_dir "$ENV_ROOT" --plan
```

安装时已自动检查。以后需要重新核验时按原范围运行。以下为默认范围，完整安装须在两行都补上 `--profile all`。

```bash
MetaVirome set_up_env --conda_env_dir "$ENV_ROOT" --check-only
MetaVirome download --db_dir "$DB_ROOT" --conda_env_dir "$ENV_ROOT" --check-only
```

安装过 `main-run` 或 MAG 资源时，检查命令保持相同的 `--profile` 和 `--with-mags`。
环境检查会写报告；数据库检查只读、不下载、不创建数据库目录。
数据库只读检查通过时输出 `DATABASE_VALIDATION_STATUS=VALIDATED`。

检查范围与安装时保持一致。安装完成会输出：

```text
DATABASE_INSTALL_STATUS=VALIDATED
```

只读检查成功输出 `DATABASE_VALIDATION_STATUS=VALIDATED`。输出失败状态或非零退出码时，
不能仅凭某个目录已经出现判断成功。文件与路径验证不等于已经跑通生物学分析。

正式启动 `main-run` 时还会复用数据库检查器，检查本次主流程实际需要的数据库文件、索引、
配置路径及已有安装状态，避免只有空目录也进入长时间分析。即使鉴定只选择 geNomad，
默认 AMG 阶段仍需 VirSorter2 数据库；环境与数据库应按整个流程准备，而不是只按第一步准备。
此预检不下载数据，也不代替各工具内部的格式和兼容性检查。

```text
MetaVirome_db/logs/install-时间-PID.log
MetaVirome_db/logs/install-时间-PID.validation.json
MetaVirome_db/.install/KEY.json
MetaVirome_db/.install/KEY.validation.json
```

总报告包含本次请求的全部数据库，包括已复用的数据库；只有工具返回成功且文件检查通过，
状态才写为 `completed`。日志尽量包含失败数据库、执行命令、行号、下载来源和校验信息。

## 使用普通 Conda 环境目录

这是分步安装中 `--prefix` 方式的替代方案，两种方式选择一种即可。
如果希望使用现有 Conda 的常规环境目录，可以在源码根目录执行：

```bash
conda env create -f environments/MetaVirome.yml -n MetaVirome
conda activate MetaVirome
python -m pip install --no-deps --no-build-isolation .
ENV_ROOT="$(dirname "$CONDA_PREFIX")"
DB_ROOT="/path/to/MetaVirome_db"
MetaVirome set_up_env --conda_env_dir "$ENV_ROOT"
MetaVirome download --db_dir "$DB_ROOT" --conda_env_dir "$ENV_ROOT"
```

`CONDA_PREFIX` 由成功激活的 Conda 环境提供；`dirname` 去掉末尾的 `MetaVirome`，
得到实际环境上级目录，避免猜测环境究竟在 `miniforge3/envs` 还是 `.conda/envs` 下。
也可以通过 `conda env list` 查看完整路径后手动填写。
`DB_ROOT` 仍由用户独立选择，与 Conda 安装目录无关。
不要把 `--conda_env_dir` 填为 `.../envs/MetaVirome`；其余工具按固定名称通过 `--prefix` 创建。
推荐统一独立目录，避免与其他项目的同名环境混淆。

## 单独创建或检查环境

如果只需要排查某个环境，可从源码根目录使用其对应 YAML。
例如，仅创建缺少的 mapping 环境：

```bash
conda env create -f environments/Virome-mapping.yml -p "$ENV_ROOT/Virome-mapping"
```

有 Mamba 时可将上面的 `conda` 替换为 `mamba`。如果环境已经存在，不要重复创建；
先运行检查，并查看对应报告。CLI 会验证后复用旧环境；YAML 指纹已记录且发生变化时会拒绝复用。

底层环境安装脚本也可创建指定环境，适用于维护或排错：

```bash
bash environments/install_environments.sh "$ENV_ROOT" Virome-mapping --skip-existing
bash environments/install_environments.sh "$ENV_ROOT" Virome-mapping --check-only
```

省略环境名时，底层脚本默认包括核心环境在内的全部 19 个环境；它可能重新安装核心包。
普通用户用 Step 3 的 `MetaVirome set_up_env` 即可，不必重复执行底层脚本。

## 使用一体化部署脚本

从源码根目录执行：

```bash
bash install.sh --prefix /path/to/apps/MetaVirome --profile all --threads 16
source /path/to/apps/MetaVirome/activate_metavirome.sh
```

上例是首页单目录安装的全功能版本。默认范围省略 `--profile all` 即可。已有完整安装时无需再运行。需要分盘时使用 Step 1–4。

分阶段运行可加 `--stage environments`、`--stage databases` 或 `--stage check`。
各阶段使用同样的安装根目录与范围。单阶段完成显示 `DEPLOYMENT_STATUS=STAGE_COMPLETED`，全程安装或综合检查通过后显示 `DEPLOYMENT_STATUS=VALIDATED`。成功会生成 `activate_metavirome.sh`，
但不会修改用户的 `.bashrc`。

## Slurm 数据库准备示例

先完成软件环境安装，按本集群规定调整 CPU、内存、分区和限时。
下面只提供模板，不会自动提交；计算节点不能联网时不要直接套用。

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

128 GB 是示例，不是所有数据库或参数组合都适用；特别是安装 UniRef90 时需重新规划资源。

## 故障恢复

环境求解失败时，先确认计算节点能访问配置的渠道，再核对安装日志中的包名、版本和 build。请勿直接删除所有版本约束。预览、检查和修复时请沿用首次安装范围。

1. 先看终端最后的英文错误和提示的日志文件，确认是网络、空间、环境缺失还是数据不完整。
2. 修复原因后，重新执行未完成的 `set_up_env` 或 `download` 命令。
3. 新开了终端时，先重新设置 Step 1 的路径变量，再激活 `"$ENV_ROOT/MetaVirome"`。
   不必重新 clone，也不要重复创建已经存在的核心环境。

已完成资源检查后跳过，支持续传的下载继续使用缓存；安装器不自动覆盖或删除已有数据。
如果提示“数据库目录不完整”，不要当作普通网络中断反复重试，
应按本节下方的故障处理表处理。

日志位于 `"$ENV_ROOT/logs"` 和 `"$DB_ROOT/logs"`。
需要帮助时，提供失败命令、日志路径和日志最后约 50 行即可，不必发送大型数据库文件。

### 缓存、离线迁移与具体故障

统一下载器使用 `.part` 文件和来源记录续传，完整缓存保存 URL、大小、下载日期与 SHA-256。
GTDB/iPHoP 还核对固定官方 MD5；多个校验算法尽量在一次读取中完成，减少大型归档的重复 I/O。
复用完整缓存前重新校验内容，不仅判断文件是否存在。

没有独立上游 checksum 的资源只能记录本地 SHA-256，并检查归档/内容结构；
它不等于上游可信 checksum。官方下载器内部的续传与校验由其自身管理，
不承诺所有库都能断点重建索引。已完成且验证通过的数据库不会再下载。

计算节点离线时，优先在联网节点的最终共享路径建库，再让计算节点只读使用。
普通数据库可迁移已验证目录；VirSorter2 的嵌套环境和 DRAM 的配置包含绝对路径，
不能认为简单复制就完成部署。Conda/PyPI 离线安装还需完整包缓存与 repodata。

| 问题 | 处理方式 |
|---|---|
| 下载中断 | 修复网络后重跑同一命令，完整数据库复用，可续传的缓存继续下载 |
| 缓存 URL 或 checksum 不匹配 | 保留问题文件及 sidecar，移到备份目录后重新获取；不要改 checksum 掩盖错误 |
| 服务器不支持 Range 或完整 .part 无法续传 | 完整文件匹配可信校验值时会自动发布；无法确认完整性时保留缓存，检查来源后备份并重下，不强行拼接 |
| 数据库目录不完整 | 查看逐库状态和日志，保留或移动不完整目标后重建；默认复用不是修复 |
| 已发布目录但状态仍为 failed/running | 可能在状态落盘前中断；先核查日志、报告和完整性，不自动把它当作已成功安装 |
| VirSorter2/DRAM 中断 | 检查最终目标，备份未完成目录及相关状态，再按相同最终路径重建 |
| DRAM 某个旧下载地址失效 | 从官方获取配套源文件并使用下面的本地输入选项；不要拿任意年份的数据替换 |
| 存储或内存不足 | 按容量表申请计算节点和空间，尤其避免在受限登录节点解压大型库或构建 DRAM |
| HMM、模型或索引缺失 | 以验证报告为准，不将官方下载器最后一行“成功”作为完成凭据 |

安装器不自动删除旧数据、工作区或缓存。确认 Linux 安装和分析验证成功后，再自行归档或清理
诊断文件；删除缓存后下一次需要重新下载。不能同时在同一数据库根目录运行两个安装器。

## 分批准备与本地输入

普通用户只需要前面的一行命令。需要单库排错时，可使用底层脚本，例如：

```bash
THREADS=16 bash databases/install_databases.sh /path/to/MetaVirome_db /path/to/MetaVirome_conda_environments genomad checkv --skip-existing
```

支持的 key 见本文数据库自动准备流程中的表格。底层脚本默认不复用已有目标，显式加 `--skip-existing` 才检查后跳过；
CLI `MetaVirome download` 已默认启用此行为。底层脚本和 CLI 使用相同安装流程。

提前在联网节点下载的归档可通过下列环境变量提供，其他库仍按正常流程安装：

| 变量 | 用途 |
|---|---|
| `METAVIROME_PHABOX_DB_ARCHIVE` | 本地 PhaBOX2 v2.2 ZIP |
| `METAVIROME_PHABOX_SHA256` | 可选可信 PhaBOX2 SHA-256 |
| `METAVIROME_GTDB_DB_ARCHIVE` | 本地 R232 归档，仍检查固定 MD5 |
| `METAVIROME_IPHOP_DB_ARCHIVE` | 本地 June 2025 rw 归档，需配套 `.md5` |
| `METAVIROME_DRAM_INPUT_DIR` | DRAM 配套原始文件目录；未提供的资源仍由官方工具下载 |

DRAM 本地输入支持以下固定文件名。它们应来自已核对的配套发布，而不是任意下载后改名：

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

默认保留 DRAM 原始下载文件，并打印详细建库日志。
本地输入只减少缺少资源的下载，不自动保证完全离线。特殊配置或迁移后，
按官方 `DRAM-setup.py set_database_locations` / `mv_db_folder` 修正并重新导出
`dram_db/DRAM_CONFIG.json`。检查器要求配置中的默认分析资源具有有效绝对路径。
确实需要 UniRef90 时，在运行安装命令前设置 `DRAM_INCLUDE_UNIREF=1`，并重新规划资源。

## 重新打开终端及首次使用

关闭终端后，前面设置的变量不会自动保留；数据库和环境本身仍然存在。
重新打开终端后只需重新设置自己的路径、激活核心环境，不要重新创建：

```bash
ENV_ROOT="/path/to/MetaVirome_conda_environments"
DB_ROOT="/path/to/MetaVirome_db"
conda activate "$ENV_ROOT/MetaVirome"
MetaVirome main-run --help
```

若不想每次传路径，可在设置上面两个变量后执行以下命令。

```bash
export METAVIROME_CONDA_ENV_DIR="$ENV_ROOT"
export METAVIROME_DB_DIR="$DB_ROOT"
```

显式传入的 `-c`、`-d` 优先。未设置变量时继续使用原参数。一体化安装生成的激活脚本已导出这两个变量。
`main-run --check-only` 在正式运行前核查资源，不生成计划和执行记录。`main-run --plan-only` 或 `--dry-run` 只写计划。资源预检失败时，修复后可用原命令重试。已有执行记录时仍需遵守续跑规则。
安装流程只负责软件和数据库准备，不会自动开始样本分析。
开发者若需要在源码修改后立即使用，可在核心环境中运行：

```bash
python -m pip install --no-deps --no-build-isolation -e .
```

普通用户不需要额外做这一步。正式发布前应在新 Linux 目录完整部署并用小型数据集验证，
保存软件版本、环境定义、数据库版本和日志。本文的语法或离线检查不能代替这些验证。
### vConTACT3

默认安装已包含 vConTACT3 3.1.6 和 v230 数据库。单独补装时，从仓库根目录运行以下命令。先设置 `METAVIROME_CONDA_ENV_DIR` 和 `METAVIROME_DB_DIR` 为安装时使用的绝对路径。

```bash
conda env create -f environments/Virome-vConTACT3.yml -p "$METAVIROME_CONDA_ENV_DIR/Virome-vConTACT3"
conda run -p "$METAVIROME_CONDA_ENV_DIR/Virome-vConTACT3" vcontact3 version
bash databases/install_databases.sh "$METAVIROME_DB_DIR" "$METAVIROME_CONDA_ENV_DIR" vcontact3 --skip-existing
```

数据库安装器调用上游 `prepare_databases`。已有 v230 数据时，可将包含 `230.json` 和 `v230/` 的父目录链接到 `$METAVIROME_DB_DIR/vConTACT3_db`，再执行上面的数据库命令检查。单独运行 `votus-tax-classification -m genomad` 无需这套环境和数据库。

## 维护者：参考数据的构建、迁移与发布

本节记录已有维护脚本的输入、索引与归档要求，普通用户使用安装命令时不需要执行本节命令。
参考数据仍由 Step 4 的统一入口自动准备，不是另一个必需的安装步骤。

`Tax_db` 包含 RefSeq 病毒蛋白与八级分类映射、VOG marker 与其分类表。整合模式另外使用 `geNomad_db/` 和 `vConTACT3_db/`。

### 自动准备实现

准备好 `Virome-Tax` 环境后，直接运行：

```bash
THREADS=16 bash databases/install_databases.sh \
    /path/to/MetaVirome_db /path/to/MetaVirome_conda_environments tax --skip-existing
```

正常的 `MetaVirome download` 和一体化部署脚本都已包含这一步，用户无需单独执行。自动流程由
`prepare_tax_database.py` 调度，再复用 `build_tax_database.py` 的配套核验和建索引逻辑。

| 来源 | 自动处理方式 |
|---|---|
| NCBI RefSeq viral | 从官方目录发现全部编号 protein FASTA/GPFF 配对分片，包括目录中存在的 WP 分片；保存文件列表和下载时间 |
| ICTV | 使用冻结的 2022 MSL38 v3 分类表；仅按明确的名称精确匹配上层七级，不推断同义词 |
| VOG | 下载 VOG97 HMM，校验官方 MD5；只合并配套 marker 表中的 HMM，再建立 HMMER 索引 |
| RefSeq DIAMOND | 保留完整蛋白 accession.version；与 GPFF 中同一 ID 严格匹配，生成八级映射并建立索引 |

Tax_db 默认按照[下载来源配置](../databases/tax_sources.json)中记录的链接、版本和校验值，
自动下载配套参考数据、核验并建立索引。用户只需执行 Step 4 的 `MetaVirome download`，
无需提前准备已有 Tax_db 或手动打包导入。下载的是参考数据，不会下载或执行外部项目的
Python/Shell 脚本。运行日志为英文。

注意：这里采用冻结的历史 marker/ICTV 分类框架，**不等于最新 ICTV 分类体系**。
RefSeq 来源是初次安装时的官方目录快照；上层未匹配的 rank 填 `NA`，species 位置沿用
NCBI organism 标签，不声称它一定是 ICTV 当前认可物种。无精确版本 GPFF 的蛋白同步从
FASTA 和分类表排除，排除数量写入日志及来源清单。更换分类体系须整体更新配套参考，
不能只把 VOG97 换成 latest，或将 MSL38 的名称映射解释成当前分类。

缓存位于 `MetaVirome_db/.downloads/tax/`，支持下载断点续传和完整文件校验后复用。
RefSeq 分片列表、大小及修改标识首次下载后冻结，重试不重新刷新列表；未完成分片的上游
文件发生更改时停止，完整缓存核验后可直接复用。固定参考文件校验 Git blob，VOG97
校验官方 MD5；RefSeq 记录本地 SHA-256 并由 gzip 读取验证压缩完整性，这不等同于官方
发布校验。来源、数量及各文件校验值保存在最终 `Tax_db_manifest.json`。

失败时保留缓存、来源工作目录及日志；目标 `Tax_db/` 只在核验及索引建立成功后发布。
若官方当前目录在两次下载间更新，旧分片不可用或配套失败时会报错；应使用新数据库根目录
重新下载并构建，不要随意混入另一批文件。自动准备暂估 30–120 分钟、4–8 GB 内存，
预留至少 10 GB 磁盘；取决于网络和 RefSeq 规模，尚未经过本项目 Linux 全量安装实测。

### 维护者：从成套输入构建索引

脚本 `build_tax_database.py` 负责核对配套输入、建立 DIAMOND 与 HMMER 索引和生成版本
清单。分类映射必须先完成整理；脚本不会把当前 ICTV 分类自动套到任意年份的蛋白数据上。

源目录包含以下四个文件（此处用 `.faa` 代替安装后的 `.dmnd`，且尚未生成四个 HMMER 索引）：

```text
tax_sources/
├── NCBI_RefSeq_viral.faa
├── pro2ictv_8_rank_tax.txt
├── marker_VOG.hmm
└── VOG_marker_table.txt
```

#### RefSeq 病毒蛋白与 ICTV 映射

从 [NCBI RefSeq viral](https://ftp.ncbi.nlm.nih.gov/refseq/release/viral/) 下载同一发布时点的
全部 `viral.*.protein.faa.gz` 以及配套 `protein.gpff.gz`。保留文件列表、下载日期和官方
校验信息，解压后合并蛋白文件。GPFF 的蛋白 ACCESSION/VERSION、SOURCE/ORGANISM 和
分类信息用于把每条蛋白连接到其来源病毒，再对应到
[ICTV Master Species List](https://ictv.global/msl)。

不要仅按名称相似度强行配对物种。记录名称变更、同义词和精确匹配策略；缺少可靠分类时
使用空字段或 `NA`。脚本要求八个位置固定为：

```text
realm;kingdom;phylum;class;order;family;genus;species
```

`pro2ictv_8_rank_tax.txt` 为无表头 TSV：

```text
YP_000001.1	Duplodnaviria;Heunggongvirae;Uroviricota;Caudoviricetes;NA;NA;NA;NA
```

示例中的 `\t` 表示一个实际 Tab。首列必须与对应 `.faa` 的首个 header token 完全一致，
包括 `.1` 等版本号；不允许只在其中一个文件中删除版本号。每个蛋白在表中保留一行。
若维护者决定排除无法注释的蛋白，应同步从 `.faa` 与映射中排除，不能只更新其中之一。

#### VOG marker

从 [VOGDB](https://vogdb.org/) 获取同一版本的 HMM 和 annotation/taxonomy 信息。
`marker_VOG.hmm` 应只合并经过选择的病毒分类 marker；不是把所有 VOG 无差别地拼接后
作为分类 marker。保存 marker 选择依据和版本。

`VOG_marker_table.txt` 使用 Tab 分隔，格式为：

```text
#VOG	Function	Taxonomy (LCA)
VOG00001	Major capsid protein	Duplodnaviria;Heunggongvirae;Uroviricota;Caudoviricetes;NA;NA
```

marker HMM 的每个 `NAME` 必须与表格首列一一对应。LCA 分类按已知 rank 填写；不能把
缺失等级挤掉导致后续字段错位。脚本会调用 `hmmpress` 建立 `.h3f/.h3i/.h3m/.h3p`。

#### 构建命令

先建立 `sources.json`，用实际版本、地址、日期和许可替换以下示例文字：

```json
{
  "refseq": {"release": "填写实际发布号", "date": "YYYY-MM-DD", "url": "填写来源", "license": "填写使用条款"},
  "ictv": {"release": "填写实际MSL版本", "url": "填写来源"},
  "vog": {"release": "填写实际VOG版本", "selection": "填写marker筛选依据", "url": "填写来源"}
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

只有构建成功才会出现 `TAX_DB_STATUS=SUCCESS`；`Tax_db_manifest.json` 记录来源、输入
SHA-256、数量和 DIAMOND 版本。目标目录存在时会拒绝覆盖；失败后保留临时目录供诊断。
这一步不执行病毒序列分类测试，维护者还应使用小型已知分类测试集检查注释结果。

当前历史输入约 0.81 GB，索引构建通常预留 10–60 分钟、4–8 GB 内存和至少 3–5 GB
空闲磁盘。更新为更大参考集合时，应按源数据大小重新规划；原始数据整理与分类人工核验
可能需要数小时至数天，不能与单纯解压安装时间混为一谈。

### 发布

构建后使用 `package_tax_database.sh` 生成 `.tar.gz` 和 `.sha256`，连同来源清单、版本说明
和许可信息一起保存。确认数据允许再分发后再发布。默认安装按下载来源配置自动获取配套
数据并建库，不依赖维护者另行发布的 Tax_db 整库归档。

## 官方来源与引用

- [VIBRANT](https://github.com/AnantharamanLab/VIBRANT)
- [VirSorter2](https://github.com/jiarong/VirSorter2)
- [geNomad](https://portal.nersc.gov/genomad/installation.html)
- [CheckV](https://pypi.org/project/checkv/)
- [PhaBOX2](https://github.com/KennthShang/PhaBOX/wiki)
- [GTDB-Tk](https://ecogenomics.github.io/GTDBTk/installing/index.html)
- [iPHoP](https://github.com/simroux/iphop) 与 [官方数据目录](https://portal.nersc.gov/cfs/m342/iphop/db/)
- [VOGDB release 97](https://vogdb.org/vogdb/97)
- [NCBI RefSeq viral](https://ftp.ncbi.nlm.nih.gov/refseq/release/viral/)
- [ICTV](https://ictv.global/msl)
- [vConTACT3 数据库说明](https://vcontact3.readthedocs.io/en/latest/databases.html)
- [DRAM 1.x](https://github.com/BortonWrightonLabs/DRAM/wiki/2.-How-to-Install-and-Set-Up-DRAM)
- [DefenseFinder / AntiDefenseFinder](https://github.com/mdmparis/defense-finder)

所有来源具有各自的版本、引用和使用要求。安装完成不代表可以忽略原软件与数据库的引用。
