#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
    cat <<'EOF'
Usage: bash install.sh --prefix /absolute/install/root [OPTIONS]

Options:
  --prefix PATH       Parent for environments, databases and deployment logs.
  --profile NAME      main-run (default) or all (all standalone methods).
  --with-mags         Include GTDB-Tk/R232 for custom MAG host prediction.
  --stage NAME        all (default), preflight, core, environments, databases, or check.
                      preflight checks local prerequisites without creating files.
                      core installs just the CLI and its Python dependencies.
  --tax-archive PATH  Optional prepared Tax_db archive and .sha256 sidecar.
  --tax-source PATH   Existing validated Tax_db directory to copy.
  --tax-url URL       Published Tax_db archive URL, with a .sha256 sidecar.
  --threads N         Database setup threads (default: 8).
  -h, --help          Show this help.

First installation: run --stage preflight, then repeat without --stage.
To try the CLI first, run --stage core and source the printed activation file.
Existing tool environments and databases are checked before reuse.
Tax_db is downloaded and built automatically unless an optional source is set.
Conda must already be on PATH. Mamba is used for solving when available.
See docs/INSTALL.md for Linux/HPC requirements and staged installation.
EOF
}

PREFIX=""
PROFILE=main-run
STAGE=all
WITH_MAGS=0
THREADS=${THREADS:-8}
TAX_ARGUMENT=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        -h|--help) usage; exit 0 ;;
        --prefix|--profile|--stage|--tax-archive|--tax-source|--tax-url|--threads)
            [[ $# -ge 2 && -n "$2" && "$2" != --* ]] || { echo "Missing value for $1" >&2; exit 2; }
            case "$1" in
                --prefix) PREFIX=$2 ;;
                --profile) PROFILE=$2 ;;
                --stage) STAGE=$2 ;;
                --threads) THREADS=$2 ;;
                --tax-*)
                    [[ -z "${TAX_ARGUMENT}" ]] || { echo "Choose exactly one Tax_db source." >&2; exit 2; }
                    TAX_ARGUMENT=$1
                    unset METAVIROME_TAX_DB_ARCHIVE METAVIROME_TAX_DB_SOURCE METAVIROME_TAX_DB_URL
                    case "$1" in
                        --tax-archive) export METAVIROME_TAX_DB_ARCHIVE=$2 ;;
                        --tax-source) export METAVIROME_TAX_DB_SOURCE=$2 ;;
                        --tax-url) export METAVIROME_TAX_DB_URL=$2 ;;
                    esac
                    ;;
            esac
            shift 2 ;;
        --with-mags) WITH_MAGS=1; shift ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

[[ "${PREFIX}" == /* && "${PREFIX}" != / ]] || { echo "--prefix must be an absolute installation directory, not /." >&2; exit 2; }
[[ "${PROFILE}" == main-run || "${PROFILE}" == all ]] || { echo "--profile must be main-run or all." >&2; exit 2; }
case "${STAGE}" in all|preflight|core|environments|databases|check) ;; *) echo "Unknown stage: ${STAGE}" >&2; exit 2 ;; esac
[[ "${THREADS}" =~ ^[1-9][0-9]*$ ]] || { echo "--threads must be positive." >&2; exit 2; }
[[ "${PREFIX%/}" != /path/to/MetaVirome-install && "${PREFIX%/}" != /path/to/apps/MetaVirome ]] || { echo "Replace the example --prefix with a writable absolute path on your storage." >&2; exit 2; }
(( BASH_VERSINFO[0] >= 4 )) || { echo "Bash 4 or later is required." >&2; exit 2; }
[[ "$(uname -s)" == Linux && "$(uname -m)" == x86_64 ]] || { echo "This deployment supports Linux x86_64." >&2; exit 2; }
export THREADS
PROJECT_ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)

# Check the closest existing parent without creating the requested prefix.
parent=${PREFIX}
while [[ ! -e "${parent}" && ! -L "${parent}" ]]; do
    parent=${parent%/*}
    parent=${parent:-/}
done
[[ -d "${parent}" && -w "${parent}" && -x "${parent}" ]] || {
    echo "Cannot create or use the installation directory under ${parent}. Choose a writable directory." >&2
    exit 2
}
if [[ -d "${PREFIX}" && "$(cd -- "${PREFIX}" && pwd -P)" == / ]]; then
    echo "--prefix resolves to /; choose a dedicated directory." >&2
    exit 2
fi
missing=()
for tool in conda flock tee sha256sum awk grep sort; do
    if ! command -v "${tool}" >/dev/null; then missing+=("${tool}"); fi
done
if [[ ${#missing[@]} -gt 0 ]]; then
    echo "Missing commands: ${missing[*]}. Load Conda or install Miniforge for conda; flock is part of util-linux." >&2
    exit 2
fi
if ! conda_base=$(conda info --base) || [[ ! -r "${conda_base}/etc/profile.d/conda.sh" ]]; then
    echo "Conda activation is unavailable. Load a working Conda installation and check 'conda info --base'." >&2
    exit 2
fi
if [[ "${STAGE}" == preflight ]]; then
    echo "Installation: ${PREFIX}"
    echo "Environments: ${PREFIX}/MetaVirome_conda_environments"
    echo "Databases: ${PREFIX}/MetaVirome_db"
    echo "Conda: ${conda_base}"
    for tool in find tar gzip wget; do
        command -v "${tool}" >/dev/null || echo "[WARN] Missing ${tool}; some database installers may need it."
    done
    df -hP "${parent}" || echo "[WARN] Check available space manually."
    echo "Check your quota, Conda cache and network access separately. No installation started."
    echo "DEPLOYMENT_STATUS=PREFLIGHT_OK"
    exit 0
fi
if [[ ( "${STAGE}" == check || "${STAGE}" == databases ) && ! -x "${PREFIX}/MetaVirome_conda_environments/MetaVirome/bin/python" ]]; then
    echo "No core installation found under ${PREFIX}. Check --prefix or run --stage environments first." >&2
    exit 1
fi
mkdir -p "${PREFIX}"
PREFIX=$(cd -- "${PREFIX}" && pwd -P)
[[ "${PREFIX}" != / ]] || { echo "--prefix resolves to /; choose a dedicated directory." >&2; exit 2; }
ENV_ROOT="${PREFIX}/MetaVirome_conda_environments"
DB_ROOT="${PREFIX}/MetaVirome_db"
mkdir -p "${PREFIX}/logs"
exec 8>"${PREFIX}/.deployment.lock"
flock -n 8 || { echo "Another deployment is using ${PREFIX}." >&2; exit 1; }
LOG="${PREFIX}/logs/deploy-$(date -u +%Y%m%dT%H%M%SZ)-$$.log"
exec > >(tee -a "${LOG}") 2>&1
trap 'code=$?; if [[ ${code} -ne 0 ]]; then echo "DEPLOYMENT_STATUS=FAILED; see ${LOG}. Retry the same command after resolving the error."; fi' EXIT
echo "Source: ${PROJECT_ROOT}; installation: ${PREFIX}; profile: ${PROFILE}; stage: ${STAGE}"
echo "Deployment log: ${LOG}"

# Validate optional prepared taxonomy inputs before creating environments.
if [[ ( "${STAGE}" == all || "${STAGE}" == databases ) && ! -d "${DB_ROOT}/Tax_db" ]]; then
    tax_sources=0
    for value in "${METAVIROME_TAX_DB_ARCHIVE:-}" "${METAVIROME_TAX_DB_SOURCE:-}" "${METAVIROME_TAX_DB_URL:-}"; do
        if [[ -n "${value}" ]]; then tax_sources=$((tax_sources + 1)); fi
    done
    [[ ${tax_sources} -le 1 ]] || { echo "Choose at most one prepared Tax_db source." >&2; exit 2; }
    if [[ ${tax_sources} == 0 ]]; then echo "Tax_db will be downloaded and built automatically in Virome-Tax."; fi
    if [[ -n "${METAVIROME_TAX_DB_ARCHIVE:-}" && ! -s "${METAVIROME_TAX_DB_ARCHIVE}" ]]; then
        echo "Tax_db archive is missing or empty: ${METAVIROME_TAX_DB_ARCHIVE}" >&2
        exit 2
    fi
    if [[ -n "${METAVIROME_TAX_DB_ARCHIVE:-}" ]]; then
        expected=${METAVIROME_TAX_SHA256:-}
        if [[ -z "${expected}" && -s "${METAVIROME_TAX_DB_ARCHIVE}.sha256" ]]; then
            expected=$(awk 'NR == 1 {print $1}' "${METAVIROME_TAX_DB_ARCHIVE}.sha256")
        fi
        [[ "${expected}" =~ ^[a-fA-F0-9]{64}$ ]] || { echo "A valid Tax_db SHA-256 sidecar or METAVIROME_TAX_SHA256 is required." >&2; exit 2; }
        actual=$(sha256sum "${METAVIROME_TAX_DB_ARCHIVE}" | awk '{print $1}')
        [[ "${actual}" == "${expected,,}" ]] || { echo "Tax_db archive checksum mismatch." >&2; exit 1; }
    fi
    if [[ -n "${METAVIROME_TAX_DB_SOURCE:-}" && ! -s "${METAVIROME_TAX_DB_SOURCE}/NCBI_RefSeq_viral.dmnd" ]]; then
        echo "Tax_db source directory is incomplete: ${METAVIROME_TAX_DB_SOURCE}" >&2
        exit 2
    fi
fi
if [[ "${STAGE}" != databases ]]; then
    (
        cd -- "${PROJECT_ROOT}/MetaVirome/lifestyle_prediction/deephage_models"
        sha256sum -c SHA256SUMS
    )
fi
ENV_OPTIONS=(--skip-existing)
DATABASE_OPTIONS=(--skip-existing)
if [[ "${PROFILE}" == main-run ]]; then
    ENV_OPTIONS+=(--main-run)
    DATABASE_OPTIONS+=(--main-run)
    if [[ "${WITH_MAGS}" == 1 ]]; then
        ENV_OPTIONS+=(--with-mags)
        DATABASE_OPTIONS+=(--with-mags)
    fi
fi

if [[ "${STAGE}" == core ]]; then
    bash "${PROJECT_ROOT}/environments/install_environments.sh" "${ENV_ROOT}" MetaVirome --skip-existing
elif [[ "${STAGE}" == all || "${STAGE}" == environments ]]; then
    bash "${PROJECT_ROOT}/environments/install_environments.sh" "${ENV_ROOT}" "${ENV_OPTIONS[@]}"
fi
if [[ ! -x "${ENV_ROOT}/MetaVirome/bin/python" ]]; then
    echo "Core environment is missing; run --stage environments first." >&2
    exit 1
fi
export METAVIROME_PYTHON="${ENV_ROOT}/MetaVirome/bin/python"

if [[ "${STAGE}" == all || "${STAGE}" == databases ]]; then
    bash "${PROJECT_ROOT}/databases/install_databases.sh" "${DB_ROOT}" "${ENV_ROOT}" "${DATABASE_OPTIONS[@]}"
fi
# Installers already validate their outputs; reserve a second full audit for check.
if [[ "${STAGE}" == check ]]; then
    bash "${PROJECT_ROOT}/environments/install_environments.sh" "${ENV_ROOT}" "${ENV_OPTIONS[@]}" --check-only
    bash "${PROJECT_ROOT}/databases/install_databases.sh" "${DB_ROOT}" "${ENV_ROOT}" "${DATABASE_OPTIONS[@]}" --check-only
fi

ACTIVATION="${PREFIX}/activate_metavirome.sh"
{
    echo '# Generated by MetaVirome install.sh. Source this file from Bash.'
    printf 'if ! command -v conda >/dev/null; then echo "Load Conda before sourcing this file." >&2; return 1; fi\n'
    echo 'source "$(conda info --base)/etc/profile.d/conda.sh" || return 1'
    printf 'conda activate %q || return 1\n' "${ENV_ROOT}/MetaVirome"
    printf 'export METAVIROME_CONDA_ENV_DIR=%q\n' "${ENV_ROOT}"
    printf 'export METAVIROME_DB_DIR=%q\n' "${DB_ROOT}"
} > "${ACTIVATION}.tmp"
mv "${ACTIVATION}.tmp" "${ACTIVATION}"
echo "Requested deployment stage completed: ${STAGE}"
printf 'Start a session with: source %q\n' "${ACTIVATION}"
if [[ "${STAGE}" == all || "${STAGE}" == check ]]; then
    echo "DEPLOYMENT_STATUS=VALIDATED"
elif [[ "${STAGE}" == core ]]; then
    echo "Core CLI only. After activation, try MetaVirome --version. To finish, repeat the installation without --stage core."
    echo "DEPLOYMENT_STATUS=STAGE_COMPLETED"
else
    echo "DEPLOYMENT_STATUS=STAGE_COMPLETED (run --stage check after preparing all resources)"
fi
