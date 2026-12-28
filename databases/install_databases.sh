#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
    cat >&2 <<'EOF'
Usage:
  install_databases.sh DB_ROOT CONDA_ENV_ROOT [OPTIONS] [DATABASE ...]

Database keys:
  vibrant virsorter2 genomad checkv tax vcontact3 phabox2 gtdb iphop cherry antidefense dram

If no key is supplied, all databases are selected.
Tax_db is downloaded and built automatically unless a prepared source is set.

Options:
  --main-run       Select databases for the default main-run (without MAGs).
  --with-mags      Include GTDB R232 with --main-run (already included in all).
  --skip-existing  Validate and skip existing databases; never overwrite them.
  --check-only     Validate selected installed databases without downloading.
  --plan           Preview targets and required environments without changes.

Environment variables:
  THREADS                       Worker count (default: 8)
  METAVIROME_TAX_DB_SOURCE      Existing prepared Tax_db directory
  METAVIROME_TAX_DB_ARCHIVE     Prepared Tax_db .tar.gz, .tar, or .zip archive
  METAVIROME_TAX_DB_URL         URL of a prepared Tax_db archive
  DRAM_INCLUDE_UNIREF           Set to 1 for the very large DRAM UniRef setup
  METAVIROME_PYTHON             Python >= 3.9 executable for installer helpers
  METAVIROME_PHABOX_DB_ARCHIVE  Local phabox_db_v2_2.zip (optional)
  METAVIROME_GTDB_DB_ARCHIVE    Local gtdbtk_r232_data.tar.gz (optional)
  METAVIROME_IPHOP_DB_ARCHIVE   Local iPHoP_db_Jun25_rw.tar.gz with .md5 sidecar
  METAVIROME_PHABOX_SHA256      Optional trusted SHA-256 for the PhaBOX2 archive
  METAVIROME_TAX_SHA256         Trusted SHA-256 for a local Tax_db archive
  METAVIROME_DRAM_INPUT_DIR     Optional raw DRAM source files (see docs/INSTALL.md)
EOF
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
    usage
    exit 0
fi

if [[ $# -lt 2 ]]; then
    usage
    exit 2
fi

DB_ROOT=$1
CONDA_ENV_ROOT=$2
shift 2
[[ "${DB_ROOT}" == /* && "${DB_ROOT}" != / ]] || { echo "DB_ROOT must be an absolute dedicated directory, not /." >&2; exit 2; }
[[ "${CONDA_ENV_ROOT}" == /* && "${CONDA_ENV_ROOT}" != / ]] || { echo "CONDA_ENV_ROOT must be an absolute environment parent, not /." >&2; exit 2; }
THREADS=${THREADS:-8}
DRAM_INCLUDE_UNIREF=${DRAM_INCLUDE_UNIREF:-0}
[[ "${DRAM_INCLUDE_UNIREF}" == 0 || "${DRAM_INCLUDE_UNIREF}" == 1 ]] || { echo "DRAM_INCLUDE_UNIREF must be 0 or 1." >&2; exit 2; }
SKIP_EXISTING=0
CHECK_ONLY=0
PLAN_ONLY=0
MAIN_RUN_ONLY=0
WITH_MAGS=0
SELECTED=()
for argument in "$@"; do
    case "${argument}" in
        --main-run) MAIN_RUN_ONLY=1 ;;
        --with-mags) WITH_MAGS=1 ;;
        --skip-existing) SKIP_EXISTING=1 ;;
        --check-only) CHECK_ONLY=1 ;;
        --plan) PLAN_ONLY=1 ;;
        --*) echo "Unknown option: ${argument}" >&2; exit 2 ;;
        *) SELECTED+=("${argument}") ;;
    esac
done

ALL_DATABASES=(vibrant virsorter2 genomad checkv tax vcontact3 phabox2 gtdb iphop cherry antidefense dram)
if [[ "${MAIN_RUN_ONLY}" == 1 ]]; then
    [[ ${#SELECTED[@]} == 0 ]] || { echo "Do not combine --main-run with database keys." >&2; exit 2; }
    SELECTED=(vibrant virsorter2 genomad checkv tax vcontact3 iphop antidefense dram)
    if [[ "${WITH_MAGS}" == 1 ]]; then SELECTED+=(gtdb); fi
elif [[ ${#SELECTED[@]} == 0 ]]; then
    SELECTED=("${ALL_DATABASES[@]}")
fi

if [[ "${WITH_MAGS}" == 1 && "${MAIN_RUN_ONLY}" != 1 ]]; then SELECTED+=(gtdb); fi
[[ "${CHECK_ONLY}" != 1 || "${PLAN_ONLY}" != 1 ]] || { echo "Choose --plan or --check-only, not both." >&2; exit 2; }

case "${THREADS}" in
    ''|*[!0-9]*) echo "THREADS must be a positive integer." >&2; exit 2 ;;
esac
if [[ "${THREADS}" -lt 1 ]]; then
    echo "THREADS must be a positive integer." >&2
    exit 2
fi

declare -A VALID
for key in "${ALL_DATABASES[@]}"; do VALID["${key}"]=1; done
for key in "${SELECTED[@]}"; do
    if [[ -z "${VALID[${key}]+x}" ]]; then
        echo "Unknown database key: ${key}" >&2
        usage
        exit 2
    fi
done

# De-duplicate user input and use a stable dependency-aware installation order.
# In particular, phabox2 must be installed before the cherry compatibility link.
ORDERED_SELECTED=()
for canonical_key in "${ALL_DATABASES[@]}"; do
    for requested_key in "${SELECTED[@]}"; do
        if [[ "${requested_key}" == "${canonical_key}" ]]; then
            ORDERED_SELECTED+=("${canonical_key}")
            break
        fi
    done
done
SELECTED=("${ORDERED_SELECTED[@]}")
REQUESTED_DATABASES=("${SELECTED[@]}")

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
export PYTHONDONTWRITEBYTECODE=1
export PYTHONNOUSERSITE=1
PYTHON_COMMAND=${METAVIROME_PYTHON:-python3}
command -v "${PYTHON_COMMAND}" >/dev/null || { echo "Python 3 is required; set METAVIROME_PYTHON." >&2; exit 2; }
"${PYTHON_COMMAND}" -c 'import sys; assert sys.version_info >= (3, 9), "Python >= 3.9 is required"'
if [[ "${PLAN_ONLY}" == 1 ]]; then
    exec "${PYTHON_COMMAND}" "${SCRIPT_DIR}/database_plan.py" "${DB_ROOT}" "${CONDA_ENV_ROOT}" "${SELECTED[@]}"
fi
if [[ "${CHECK_ONLY}" == 1 ]]; then
    exec "${PYTHON_COMMAND}" "${SCRIPT_DIR}/verify_databases.py" "${DB_ROOT}" "${SELECTED[@]}" --check-install-state
fi
[[ -d "${CONDA_ENV_ROOT}" ]] || { echo "Conda environment root does not exist: ${CONDA_ENV_ROOT}" >&2; exit 2; }
mkdir -p "${DB_ROOT}"
DB_ROOT=$(cd -- "${DB_ROOT}" && pwd -P)
CONDA_ENV_ROOT=$(cd -- "${CONDA_ENV_ROOT}" && pwd -P)
[[ "${DB_ROOT}" != / && "${CONDA_ENV_ROOT}" != / ]] || { echo "Installation roots must not resolve to /." >&2; exit 2; }
[[ "${DB_ROOT}" != "${CONDA_ENV_ROOT}" && ! -d "${CONDA_ENV_ROOT}/conda-meta" ]] || { echo "Use separate database and environment roots; pass an environment parent, not one Conda environment." >&2; exit 2; }
CACHE_DIR="${DB_ROOT}/.downloads"
mkdir -p "${CACHE_DIR}"
command -v flock >/dev/null || { echo "flock (util-linux) is required." >&2; exit 2; }
exec 9>"${DB_ROOT}/.installation.lock"
flock -n 9 || { echo "Another database installer is using ${DB_ROOT}." >&2; exit 1; }
mkdir -p "${DB_ROOT}/.install" "${DB_ROOT}/logs"
INSTALL_LOG="${DB_ROOT}/logs/install-$(date -u +%Y%m%dT%H%M%SZ)-$$.log"
VALIDATION_REPORT="${INSTALL_LOG%.log}.validation.json"
exec > >(tee -a "${INSTALL_LOG}") 2>&1
ACTIVE_DATABASE=""
on_error() {
    local code=$1
    trap - ERR EXIT INT TERM
    echo "[ERROR] Installation failed (exit ${code}); database=${ACTIVE_DATABASE:-preflight}; log=${INSTALL_LOG}"
    echo "[ERROR] Location: ${BASH_SOURCE[1]:-${BASH_SOURCE[0]}}:${2:-unknown}; command: ${3:-see preceding log entries}"
    if [[ -n "${ACTIVE_DATABASE}" ]]; then
        "${PYTHON_COMMAND}" "${SCRIPT_DIR}/database_utils.py" state \
            "${DB_ROOT}/.install/${ACTIVE_DATABASE}.json" "${ACTIVE_DATABASE}" failed "${INSTALL_LOG}" || true
    fi
    echo "Existing outputs, staged payloads and cached downloads were retained. No automatic deletion was performed."
    exit "${code}"
}
trap 'on_error $? "$LINENO" "$BASH_COMMAND"' ERR
trap 'code=$?; if [[ ${code} -ne 0 ]]; then on_error "${code}"; fi' EXIT
trap 'on_error 130' INT
trap 'on_error 143' TERM
echo "[INFO] Database root: ${DB_ROOT}; environment root: ${CONDA_ENV_ROOT}"
echo "[INFO] Selected databases: ${SELECTED[*]}; threads: ${THREADS}"
df -h "${DB_ROOT}"

command -v conda >/dev/null || { echo "Conda is required; activate the MetaVirome core environment or load your Conda module." >&2; exit 2; }
if command -v mamba >/dev/null 2>&1; then
    CONDA_COMMAND=mamba
elif command -v conda >/dev/null 2>&1; then
    CONDA_COMMAND=conda
else
    echo "Neither mamba nor conda is available in PATH." >&2
    exit 1
fi

download() {
    local url=$1
    local output=$2
    shift 2
    "${PYTHON_COMMAND}" "${SCRIPT_DIR}/database_utils.py" download "${url}" "${output}" "$@"
}

require_environment() {
    local name=$1
    local path="${CONDA_ENV_ROOT}/${name}"
    if [[ ! -d "${path}/conda-meta" ]]; then
        echo "Required Conda environment is missing: ${path}" >&2
        exit 1
    fi
}

run_in_environment() {
    local name=$1
    shift
    printf '[COMMAND] %q run --no-capture-output --prefix %q ' "${CONDA_COMMAND}" "${CONDA_ENV_ROOT}/${name}"
    printf '%q ' "$@"
    printf '\n'
    "${CONDA_COMMAND}" run --no-capture-output --prefix "${CONDA_ENV_ROOT}/${name}" "$@"
}

require_absent() {
    local path=$1
    if [[ -e "${path}" || -L "${path}" ]]; then
        echo "Target already exists; refusing to mix database versions: ${path}" >&2
        exit 1
    fi
}

new_stage() {
    local name=$1
    mktemp -d "${DB_ROOT}/.staging-${name}.XXXXXX"
}

publish_payload() {
    local key=$1 payload=$2 target=$3
    "${PYTHON_COMMAND}" "${SCRIPT_DIR}/verify_databases.py" "${DB_ROOT}" "${key}" --database-path "${payload}"
    require_absent "${target}"
    mv "${payload}" "${target}"
}

install_vibrant() {
    local target="${DB_ROOT}/VIBRANT_db"
    require_absent "${target}"
    require_environment Virome-VIBRANT
    local stage
    stage=$(new_stage vibrant)
    run_in_environment Virome-VIBRANT download-db.sh "${stage}/payload"
    [[ -d "${stage}/payload/databases" && -d "${stage}/payload/files" ]] || {
        echo "VIBRANT setup did not produce databases/ and files/." >&2; exit 1;
    }
    publish_payload vibrant "${stage}/payload" "${target}"
    rmdir "${stage}"
}

install_virsorter2() {
    local target="${DB_ROOT}/VirSorter2_db"
    require_absent "${target}"
    require_environment Virome-VirSorter2
    run_in_environment Virome-VirSorter2 virsorter setup -d "${target}" -j "${THREADS}"
    [[ -d "${target}/group" && -d "${target}/hmm" ]] || {
        echo "VirSorter2 setup produced an unexpected directory layout." >&2; exit 1;
    }
}

install_genomad() {
    local target="${DB_ROOT}/geNomad_db"
    require_absent "${target}"
    require_environment Virome-geNomad
    local stage
    stage=$(new_stage genomad)
    run_in_environment Virome-geNomad genomad download-database "${stage}"
    [[ -d "${stage}/genomad_db" ]] || {
        echo "geNomad download did not produce genomad_db." >&2; exit 1;
    }
    publish_payload genomad "${stage}/genomad_db" "${target}"
    # Official downloaders may leave the original archive alongside the payload.
    echo "Retained downloader work directory: ${stage}"
}

install_checkv() {
    local target="${DB_ROOT}/checkv_db"
    require_absent "${target}"
    require_environment Virome-CheckV
    local stage payload
    stage=$(new_stage checkv)
    run_in_environment Virome-CheckV checkv download_database "${stage}"
    payload=$(find "${stage}" -mindepth 1 -maxdepth 1 -type d -name 'checkv-db-*' -print -quit)
    [[ -n "${payload}" ]] || { echo "CheckV download directory was not found." >&2; exit 1; }
    publish_payload checkv "${payload}" "${target}"
    echo "Retained downloader work directory: ${stage}"
}

extract_tax_archive() {
    local archive=$1
    local stage=$2
    "${PYTHON_COMMAND}" "${SCRIPT_DIR}/database_utils.py" extract "${archive}" "${stage}"
}

tax_payload() {
    local stage=$1
    if [[ -s "${stage}/NCBI_RefSeq_viral.dmnd" ]]; then
        printf '%s\n' "${stage}"
        return
    fi
    find "${stage}" -type f -name NCBI_RefSeq_viral.dmnd -printf '%h\n' -quit
}

validate_tax_payload() {
    local payload=$1
    local required=(NCBI_RefSeq_viral.dmnd pro2ictv_8_rank_tax.txt marker_VOG.hmm VOG_marker_table.txt)
    for name in "${required[@]}"; do
        [[ -s "${payload}/${name}" ]] || { echo "Prepared Tax_db is missing ${name}." >&2; exit 1; }
    done
}

install_vcontact3() {
    local stage
    stage=$(new_stage vcontact3)
    mkdir "${stage}/payload"
    run_in_environment Virome-vConTACT3 vcontact3 prepare_databases \
        --get-version 230 --set-location "${stage}/payload"
    publish_payload vcontact3 "${stage}/payload" "${DB_ROOT}/vConTACT3_db"
}

install_tax() {
    local target="${DB_ROOT}/Tax_db"
    require_absent "${target}"
    local stage payload archive
    stage=$(new_stage tax)
    if [[ -n "${METAVIROME_TAX_DB_SOURCE:-}" ]]; then
        [[ -d "${METAVIROME_TAX_DB_SOURCE}" ]] || { echo "Tax_db source directory not found." >&2; exit 1; }
        mkdir "${stage}/Tax_db"
        cp -a "${METAVIROME_TAX_DB_SOURCE}/." "${stage}/Tax_db/"
    elif [[ -z "${METAVIROME_TAX_DB_ARCHIVE:-}" && -z "${METAVIROME_TAX_DB_URL:-}" ]]; then
        require_environment Virome-Tax
        run_in_environment Virome-Tax python "${SCRIPT_DIR}/prepare_tax_database.py" \
            --cache-dir "${CACHE_DIR}/tax" --output "${stage}/Tax_db" --threads "${THREADS}"
    else
        archive=${METAVIROME_TAX_DB_ARCHIVE:-}
        if [[ -z "${archive}" && -n "${METAVIROME_TAX_DB_URL:-}" ]]; then
            archive="${CACHE_DIR}/MetaVirome_Tax_db.tar.gz"
            download "${METAVIROME_TAX_DB_URL}.sha256" "${archive}.sha256"
            local remote_expected
            remote_expected=$(awk 'NR == 1 {print $1}' "${archive}.sha256")
            download "${METAVIROME_TAX_DB_URL}" "${archive}" --sha256 "${remote_expected}"
        fi
        [[ -n "${archive}" && -s "${archive}" ]] || {
            echo "Tax_db requires METAVIROME_TAX_DB_SOURCE, METAVIROME_TAX_DB_ARCHIVE, or METAVIROME_TAX_DB_URL." >&2
            exit 1
        }
        if [[ -n "${METAVIROME_TAX_SHA256:-}" ]]; then
            "${PYTHON_COMMAND}" "${SCRIPT_DIR}/database_utils.py" checksum "${archive}" "${METAVIROME_TAX_SHA256}"
        elif [[ -s "${archive}.sha256" ]]; then
            local expected
            expected=$(awk 'NR == 1 {print $1}' "${archive}.sha256")
            "${PYTHON_COMMAND}" "${SCRIPT_DIR}/database_utils.py" checksum "${archive}" "${expected}"
        else
            echo "A trusted SHA-256 or checksum sidecar is required for a prepared taxonomy archive." >&2
            exit 2
        fi
        extract_tax_archive "${archive}" "${stage}"
    fi
    payload=$(tax_payload "${stage}")
    [[ -n "${payload}" ]] || { echo "Could not locate the prepared Tax_db payload." >&2; exit 1; }
    validate_tax_payload "${payload}"
    publish_payload tax "${payload}" "${target}"
    echo "Retained staging directory: ${stage}"
}

install_phabox_payload() {
    local target=$1
    require_absent "${target}"
    if [[ "${target}" == "${DB_ROOT}/phabox2_db" && -d "${DB_ROOT}/cherry_db" ]]; then
        "${PYTHON_COMMAND}" "${SCRIPT_DIR}/verify_databases.py" "${DB_ROOT}" phabox2 --database-path "${DB_ROOT}/cherry_db"
        ln -s cherry_db "${target}"
        echo "[REUSE] phabox2_db -> cherry_db (validated shared official payload)"
        return
    fi
    local archive=${METAVIROME_PHABOX_DB_ARCHIVE:-${CACHE_DIR}/phabox_db_v2_2.zip}
    local stage payload
    local checksum_options=()
    if [[ -n "${METAVIROME_PHABOX_SHA256:-}" ]]; then checksum_options=(--sha256 "${METAVIROME_PHABOX_SHA256}"); fi
    if [[ -z "${METAVIROME_PHABOX_DB_ARCHIVE:-}" ]]; then
        download "https://github.com/KennthShang/PhaBOX/releases/download/v2/phabox_db_v2_2.zip" "${archive}" \
            "${checksum_options[@]}"
    fi
    if [[ -n "${METAVIROME_PHABOX_SHA256:-}" ]]; then
        if [[ -n "${METAVIROME_PHABOX_DB_ARCHIVE:-}" ]]; then
            "${PYTHON_COMMAND}" "${SCRIPT_DIR}/database_utils.py" checksum "${archive}" "${METAVIROME_PHABOX_SHA256}"
        fi
    else
        echo "[WARNING] No trusted PhaBOX2 checksum configured; ZIP CRC and layout will be checked."
        sha256sum "${archive}"
    fi
    stage=$(new_stage phabox2)
    extract_tax_archive "${archive}" "${stage}"
    payload=$(find "${stage}" -mindepth 1 -maxdepth 2 -type f -name RefVirus.faa -printf '%h\n' -quit)
    [[ -n "${payload}" ]] || { echo "PhaBOX2 database payload was not found." >&2; exit 1; }
    if [[ "${target}" == "${DB_ROOT}/cherry_db" ]]; then
        publish_payload cherry "${payload}" "${target}"
    else
        publish_payload phabox2 "${payload}" "${target}"
    fi
    echo "Retained staging directory: ${stage}"
}

install_gtdb() {
    local target="${DB_ROOT}/GTDB_R232_db"
    require_absent "${target}"
    local archive=${METAVIROME_GTDB_DB_ARCHIVE:-${CACHE_DIR}/gtdbtk_r232_data.tar.gz}
    local stage payload
    if [[ -z "${METAVIROME_GTDB_DB_ARCHIVE:-}" ]]; then
        download "https://data.gtdb.ecogenomic.org/releases/release232/232.0/auxillary_files/gtdbtk_package/full_package/gtdbtk_r232_data.tar.gz" "${archive}" \
            --md5 25a59e0352b1fd150c589f56559767d4
    else
        "${PYTHON_COMMAND}" "${SCRIPT_DIR}/database_utils.py" checksum "${archive}" \
            25a59e0352b1fd150c589f56559767d4 --algorithm md5
    fi
    stage=$(new_stage gtdb)
    extract_tax_archive "${archive}" "${stage}"
    payload=$(find "${stage}" -mindepth 1 -maxdepth 2 -type d -name markers -printf '%h\n' -quit)
    [[ -n "${payload}" ]] || { echo "GTDB R232 payload was not found." >&2; exit 1; }
    publish_payload gtdb "${payload}" "${target}"
    echo "Retained staging directory: ${stage}"
}

install_iphop() {
    local target="${DB_ROOT}/iPHoP_db"
    require_absent "${target}"
    local archive=${METAVIROME_IPHOP_DB_ARCHIVE:-${CACHE_DIR}/iPHoP_db_Jun25_rw.tar.gz}
    local checksum_file="${archive}.md5"
    local stage payload expected
    if [[ -z "${METAVIROME_IPHOP_DB_ARCHIVE:-}" ]]; then
        download "https://portal.nersc.gov/cfs/m342/iphop/db/iPHoP_db_Jun25_rw.tar.gz.md5" "${checksum_file}"
    fi
    expected=$(awk 'NR == 1 {print $1}' "${checksum_file}")
    [[ "${expected}" == "b16a4b1a45dfe496665b76664ec9bf98" ]] || {
        echo "Unexpected iPHoP June 2025 checksum; review the official release before changing the pinned database." >&2; exit 1;
    }
    if [[ -z "${METAVIROME_IPHOP_DB_ARCHIVE:-}" ]]; then
        download "https://portal.nersc.gov/cfs/m342/iphop/db/iPHoP_db_Jun25_rw.tar.gz" "${archive}" --md5 "${expected}"
    else
        "${PYTHON_COMMAND}" "${SCRIPT_DIR}/database_utils.py" checksum "${archive}" "${expected}" --algorithm md5
    fi
    stage=$(new_stage iphop)
    extract_tax_archive "${archive}" "${stage}"
    payload=$(find "${stage}" -mindepth 1 -maxdepth 2 -type d -name 'Jun_2025_pub_rw' -print -quit)
    [[ -n "${payload}" ]] || { echo "iPHoP Jun 2025 database payload was not found." >&2; exit 1; }
    publish_payload iphop "${payload}" "${target}"
    echo "Retained staging directory: ${stage}"
}

install_dram() {
    local target="${DB_ROOT}/dram_db"
    require_absent "${target}"
    require_environment Virome-DRAM-v
    local command=(DRAM-setup.py prepare_databases --output_dir "${target}" --threads "${THREADS}" --keep_database_files --verbose)
    if [[ "${DRAM_INCLUDE_UNIREF}" != "1" ]]; then command+=(--skip_uniref); fi
    if [[ -n "${METAVIROME_DRAM_INPUT_DIR:-}" ]]; then
        local name option
        local pairs=(
            profiles.tar.gz:kofam_hmm_loc ko_list.gz:kofam_ko_list_loc
            Pfam-A.full.gz:pfam_loc Pfam-A.hmm.dat.gz:pfam_hmm_loc
            dbCAN-HMMdb.txt:dbcan_loc vog.hmm.tar.gz:vogdb_loc
            vog.annotations.tsv.gz:vog_annotations viral.protein.faa.gz:viral_loc
            pepunit.lib:peptidase_loc
            dbcan_fam_activities.txt:dbcan_fam_activities
            genome_summary_form.tsv:genome_summary_form_loc module_step_form.tsv:module_step_form_loc
            etc_module_database.tsv:etc_module_database_loc function_heatmap_form.tsv:function_heatmap_form_loc
            amg_database.tsv:amg_database_loc
        )
        for pair in "${pairs[@]}"; do
            name=${pair%%:*}; option=${pair#*:}
            if [[ -s "${METAVIROME_DRAM_INPUT_DIR}/${name}" ]]; then
                command+=("--${option}" "${METAVIROME_DRAM_INPUT_DIR}/${name}")
            fi
        done
    fi
    run_in_environment Virome-DRAM-v "${command[@]}"
    run_in_environment Virome-DRAM-v DRAM-setup.py export_config --output_file "${target}/DRAM_CONFIG.json"
    [[ -s "${target}/DRAM_CONFIG.json" ]] || { echo "DRAM configuration export failed." >&2; exit 1; }
}

install_antidefense() {
    local target="${DB_ROOT}/antidefense-finder_db"
    require_absent "${target}"
    require_environment Virome-AntiDefenseFinder
    local stage payload
    stage=$(new_stage antidefense)
    payload="${stage}/payload"
    mkdir -p "${payload}"
    run_in_environment Virome-AntiDefenseFinder defense-finder update --models-dir "${payload}"
    [[ -d "${payload}/defense-finder-models" && -d "${payload}/CasFinder" ]] || {
        echo "DefenseFinder update produced an unexpected model layout." >&2; exit 1;
    }
    find "${payload}/defense-finder-models" -type f -path '*/ADF/*.xml' -print -quit |
        grep -q . || {
            echo "AntiDefenseFinder ADF XML models were not installed." >&2; exit 1;
        }
    publish_payload antidefense "${payload}" "${target}"
    rmdir "${stage}"
}

contains_key() {
    local wanted=$1
    local key
    for key in "${SELECTED[@]}"; do [[ "${key}" == "${wanted}" ]] && return 0; done
    return 1
}

final_validation() {
    "${PYTHON_COMMAND}" "${SCRIPT_DIR}/verify_databases.py" "${DB_ROOT}" "${REQUESTED_DATABASES[@]}" \
        --json-report "${VALIDATION_REPORT}" --check-install-state
    echo "[INFO] Validation report: ${VALIDATION_REPORT}"
    echo "DATABASE_INSTALL_STATUS=VALIDATED"
    echo "[NEXT] Database preparation is complete. You can now run MetaVirome main-run --help."
}

# Existing payloads are never overwritten. Opt-in reuse requires validation.
declare -A TARGETS=(
    [vibrant]=VIBRANT_db [virsorter2]=VirSorter2_db [genomad]=geNomad_db
    [checkv]=checkv_db [tax]=Tax_db [vcontact3]=vConTACT3_db [phabox2]=phabox2_db [gtdb]=GTDB_R232_db
    [iphop]=iPHoP_db [cherry]=cherry_db [antidefense]=antidefense-finder_db [dram]=dram_db
)
TO_INSTALL=()
for key in "${SELECTED[@]}"; do
    target="${DB_ROOT}/${TARGETS[${key}]}"
    if [[ -e "${target}" || -L "${target}" ]]; then
        [[ "${SKIP_EXISTING}" == 1 ]] || { echo "Target exists; use --skip-existing to validate and reuse: ${target}" >&2; exit 1; }
        "${PYTHON_COMMAND}" "${SCRIPT_DIR}/verify_databases.py" "${DB_ROOT}" "${key}"
        state="${DB_ROOT}/.install/${key}.json"
        if [[ -f "${state}" ]]; then
            "${PYTHON_COMMAND}" -c 'import json,sys; s=json.load(open(sys.argv[1])); assert s.get("status") == "completed", "Previous installation did not complete; inspect logs and retain or move the incomplete payload before retrying"' "${state}"
        fi
        echo "[SKIP] Validated existing database: ${key}"
    else
        TO_INSTALL+=("${key}")
    fi
done
SELECTED=("${TO_INSTALL[@]}")
if [[ ${#SELECTED[@]} == 0 ]]; then
    echo "All selected databases already passed validation. Nothing to install."
    final_validation
    exit 0
fi

# Fail before the first download if any later setup environment is incomplete.
PREFLIGHT_OPTIONS=(--check-environments)
if [[ "${MAIN_RUN_ONLY}" == 1 ]]; then PREFLIGHT_OPTIONS+=(--profile main-run); fi
if [[ "${WITH_MAGS}" == 1 ]]; then PREFLIGHT_OPTIONS+=(--with-mags); fi
"${PYTHON_COMMAND}" "${SCRIPT_DIR}/database_plan.py" "${DB_ROOT}" "${CONDA_ENV_ROOT}" "${SELECTED[@]}" "${PREFLIGHT_OPTIONS[@]}"

# A prepared archive is optional; the default is automatic source preparation.
if contains_key tax; then
    tax_sources=0
    for value in "${METAVIROME_TAX_DB_SOURCE:-}" "${METAVIROME_TAX_DB_ARCHIVE:-}" "${METAVIROME_TAX_DB_URL:-}"; do
        if [[ -n "${value}" ]]; then tax_sources=$((tax_sources + 1)); fi
    done
    [[ ${tax_sources} -le 1 ]] || { echo "Specify at most one prepared Tax_db source." >&2; exit 2; }
    if [[ ${tax_sources} == 0 ]]; then require_environment Virome-Tax; fi
    if [[ -n "${METAVIROME_TAX_DB_SOURCE:-}" ]]; then
        "${PYTHON_COMMAND}" "${SCRIPT_DIR}/verify_databases.py" "${DB_ROOT}" tax --database-path "${METAVIROME_TAX_DB_SOURCE}"
    fi
    if [[ -n "${METAVIROME_TAX_DB_ARCHIVE:-}" ]]; then
        expected=${METAVIROME_TAX_SHA256:-}
        if [[ -z "${expected}" && -s "${METAVIROME_TAX_DB_ARCHIVE}.sha256" ]]; then
            expected=$(awk 'NR == 1 {print $1}' "${METAVIROME_TAX_DB_ARCHIVE}.sha256")
        fi
        [[ "${expected}" =~ ^[a-fA-F0-9]{64}$ ]] || { echo "A valid Tax_db SHA-256 sidecar or METAVIROME_TAX_SHA256 is required." >&2; exit 2; }
        "${PYTHON_COMMAND}" "${SCRIPT_DIR}/database_utils.py" checksum "${METAVIROME_TAX_DB_ARCHIVE}" "${expected}"
    fi
fi
if contains_key iphop && [[ -n "${METAVIROME_IPHOP_DB_ARCHIVE:-}" ]]; then
    [[ -s "${METAVIROME_IPHOP_DB_ARCHIVE}.md5" ]] || { echo "The local iPHoP archive requires a matching .md5 file." >&2; exit 2; }
    expected=$(awk 'NR == 1 {print $1}' "${METAVIROME_IPHOP_DB_ARCHIVE}.md5")
    [[ "${expected}" == "b16a4b1a45dfe496665b76664ec9bf98" ]] || { echo "Local iPHoP sidecar does not match the pinned June 2025 release." >&2; exit 2; }
fi
if contains_key dram && [[ -n "${METAVIROME_DRAM_INPUT_DIR:-}" ]]; then
    METAVIROME_DRAM_INPUT_DIR=$(cd -- "${METAVIROME_DRAM_INPUT_DIR}" && pwd)
fi

# Validate all targets and environments before starting any long-running setup.
for key in "${SELECTED[@]}"; do
    case "${key}" in
        vibrant) require_absent "${DB_ROOT}/VIBRANT_db"; require_environment Virome-VIBRANT ;;
        virsorter2) require_absent "${DB_ROOT}/VirSorter2_db"; require_environment Virome-VirSorter2 ;;
        genomad) require_absent "${DB_ROOT}/geNomad_db"; require_environment Virome-geNomad ;;
        checkv) require_absent "${DB_ROOT}/checkv_db"; require_environment Virome-CheckV ;;
        vcontact3) require_absent "${DB_ROOT}/vConTACT3_db" ;;
        tax) require_absent "${DB_ROOT}/Tax_db" ;;
        phabox2) require_absent "${DB_ROOT}/phabox2_db" ;;
        gtdb) require_absent "${DB_ROOT}/GTDB_R232_db" ;;
        iphop) require_absent "${DB_ROOT}/iPHoP_db" ;;
        cherry) require_absent "${DB_ROOT}/cherry_db" ;;
        antidefense) require_absent "${DB_ROOT}/antidefense-finder_db"; require_environment Virome-AntiDefenseFinder ;;
        dram) require_absent "${DB_ROOT}/dram_db"; require_environment Virome-DRAM-v ;;
    esac
done

for archive_variable in METAVIROME_TAX_DB_ARCHIVE METAVIROME_PHABOX_DB_ARCHIVE METAVIROME_GTDB_DB_ARCHIVE METAVIROME_IPHOP_DB_ARCHIVE; do
    case "${archive_variable}" in
        METAVIROME_TAX_DB_ARCHIVE) contains_key tax || continue ;;
        METAVIROME_PHABOX_DB_ARCHIVE) if ! contains_key phabox2 && ! contains_key cherry; then continue; fi ;;
        METAVIROME_GTDB_DB_ARCHIVE) contains_key gtdb || continue ;;
        METAVIROME_IPHOP_DB_ARCHIVE) contains_key iphop || continue ;;
    esac
    archive=${!archive_variable:-}
    [[ -z "${archive}" || -s "${archive}" ]] || { echo "Local archive is missing or empty: ${archive_variable}=${archive}" >&2; exit 2; }
done
if contains_key cherry && [[ -d "${DB_ROOT}/phabox2_db" ]]; then
    "${PYTHON_COMMAND}" "${SCRIPT_DIR}/verify_databases.py" "${DB_ROOT}" cherry --database-path "${DB_ROOT}/phabox2_db"
fi

DATABASE_INDEX=0
for key in "${SELECTED[@]}"; do
    DATABASE_INDEX=$((DATABASE_INDEX + 1))
    ACTIVE_DATABASE=${key}
    "${PYTHON_COMMAND}" "${SCRIPT_DIR}/database_utils.py" state \
        "${DB_ROOT}/.install/${key}.json" "${key}" running "${INSTALL_LOG}"
    echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] [${DATABASE_INDEX}/${#SELECTED[@]}] Installing database: ${key}"
    case "${key}" in
        vibrant) install_vibrant ;;
        virsorter2) install_virsorter2 ;;
        genomad) install_genomad ;;
        checkv) install_checkv ;;
        vcontact3) install_vcontact3 ;;
        tax) install_tax ;;
        phabox2) install_phabox_payload "${DB_ROOT}/phabox2_db" ;;
        gtdb) install_gtdb ;;
        iphop) install_iphop ;;
        cherry)
            require_absent "${DB_ROOT}/cherry_db"
            if [[ -d "${DB_ROOT}/phabox2_db" ]]; then
                "${PYTHON_COMMAND}" "${SCRIPT_DIR}/verify_databases.py" "${DB_ROOT}" cherry --database-path "${DB_ROOT}/phabox2_db"
                ln -s phabox2_db "${DB_ROOT}/cherry_db"
            else
                install_phabox_payload "${DB_ROOT}/cherry_db"
            fi
            ;;
        antidefense) install_antidefense ;;
        dram) install_dram ;;
    esac
    "${PYTHON_COMMAND}" "${SCRIPT_DIR}/verify_databases.py" "${DB_ROOT}" "${key}" \
        --json-report "${DB_ROOT}/.install/${key}.validation.json"
    "${PYTHON_COMMAND}" "${SCRIPT_DIR}/database_utils.py" state \
        "${DB_ROOT}/.install/${key}.json" "${key}" completed "${INSTALL_LOG}"
    echo "[DONE ${DATABASE_INDEX}/${#SELECTED[@]}] ${key} -> ${DB_ROOT}/${TARGETS[${key}]}"
    ACTIVE_DATABASE=""
done

final_validation
echo "Requested MetaVirome databases were installed successfully under ${DB_ROOT}."
