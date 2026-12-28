#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
    echo "Usage: $0 ENV_ROOT [--main-run] [--with-mags] [--skip-existing] [--skip-core] [--check-only] [ENVIRONMENT ...]"
}

if [[ "${1:-}" == -h || "${1:-}" == --help ]]; then usage; exit 0; fi

if [[ $# -lt 1 ]]; then
    usage >&2
    exit 2
fi

ENV_ROOT=$1
shift
[[ "${ENV_ROOT}" == /* && "${ENV_ROOT}" != / ]] || { echo "ENV_ROOT must be an absolute dedicated directory, not /." >&2; exit 2; }
[[ ! -d "${ENV_ROOT}/conda-meta" ]] || { echo "Pass the parent of the tool environments, not one Conda environment." >&2; exit 2; }
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
PROJECT_ROOT=$(cd -- "${SCRIPT_DIR}/.." && pwd)
unset PYTHONPATH PYTHONHOME
export PYTHONNOUSERSITE=1
SKIP_EXISTING=0
CHECK_ONLY=0
MAIN_RUN_ONLY=0
WITH_MAGS=0
SKIP_CORE=0
REQUESTED_ENVIRONMENTS=()
for argument in "$@"; do
    case "${argument}" in
        --skip-existing) SKIP_EXISTING=1 ;;
        --check-only) CHECK_ONLY=1 ;;
        --main-run) MAIN_RUN_ONLY=1 ;;
        --with-mags) WITH_MAGS=1 ;;
        --skip-core) SKIP_CORE=1 ;;
        --*) echo "Unknown option: ${argument}" >&2; exit 2 ;;
        *) REQUESTED_ENVIRONMENTS+=("${argument}") ;;
    esac
done

if command -v mamba >/dev/null 2>&1; then
    SOLVER=mamba
elif command -v conda >/dev/null 2>&1; then
    SOLVER=conda
else
    echo "Neither mamba nor conda is available in PATH." >&2
    exit 1
fi

ALL_ENVIRONMENTS=(
    MetaVirome
    Virome-qc_assembly
    Virome-VIBRANT
    Virome-VirSorter2
    Virome-geNomad
    Virome-CheckV
    Virome-MMseqs2
    Virome-Tax
    Virome-vConTACT3
    Virome-DeePhage
    Virome-PhaBOX2
    Virome-mapping
    Virome-vRhyme
    Virome-MetaPop
    Virome-DRAM-v
    Virome-AntiDefenseFinder
    Virome-iPHoP
    Virome-CHERRY
    Virome-GTDB-Tk
)

if [[ "${MAIN_RUN_ONLY}" == 1 ]]; then
    [[ ${#REQUESTED_ENVIRONMENTS[@]} == 0 ]] || { echo "Do not combine --main-run with environment names." >&2; exit 2; }
    REQUESTED_ENVIRONMENTS=(
        MetaVirome Virome-VIBRANT Virome-VirSorter2 Virome-geNomad Virome-CheckV
        Virome-MMseqs2 Virome-Tax Virome-vConTACT3 Virome-DeePhage Virome-mapping
        Virome-vRhyme Virome-MetaPop Virome-DRAM-v Virome-AntiDefenseFinder Virome-iPHoP
    )
    if [[ "${WITH_MAGS}" == 1 ]]; then REQUESTED_ENVIRONMENTS+=(Virome-GTDB-Tk); fi
elif [[ ${#REQUESTED_ENVIRONMENTS[@]} == 0 ]]; then
    REQUESTED_ENVIRONMENTS=("${ALL_ENVIRONMENTS[@]}")
elif [[ "${WITH_MAGS}" == 1 ]]; then
    echo "--with-mags is only supported with --main-run or the default full selection." >&2
    exit 2
fi

if [[ "${SKIP_CORE}" == 1 ]]; then
    TOOL_ENVIRONMENTS=()
    for environment_name in "${REQUESTED_ENVIRONMENTS[@]}"; do
        if [[ "${environment_name}" != MetaVirome ]]; then TOOL_ENVIRONMENTS+=("${environment_name}"); fi
    done
    REQUESTED_ENVIRONMENTS=("${TOOL_ENVIRONMENTS[@]}")
fi

mkdir -p "${ENV_ROOT}"
ENV_ROOT=$(cd -- "${ENV_ROOT}" && pwd -P)
[[ "${ENV_ROOT}" != / ]] || { echo "ENV_ROOT resolves to /; choose a dedicated directory." >&2; exit 2; }
command -v flock >/dev/null || { echo "flock (util-linux) is required." >&2; exit 2; }
exec 9>"${ENV_ROOT}/.environment-install.lock"
flock -n 9 || { echo "Another environment installer is using ${ENV_ROOT}." >&2; exit 1; }
mkdir -p "${ENV_ROOT}/logs" "${ENV_ROOT}/.install"
INSTALL_LOG="${ENV_ROOT}/logs/install-$(date -u +%Y%m%dT%H%M%SZ)-$$.log"
exec > >(tee -a "${INSTALL_LOG}") 2>&1
trap 'code=$?; if [[ ${code} -ne 0 ]]; then echo "[ERROR] Environment installation failed; see ${INSTALL_LOG}. Existing environments were retained."; fi' EXIT

# Fail before creating environments when any requested definition is unknown.
for environment_name in "${REQUESTED_ENVIRONMENTS[@]}"; do
    [[ "${environment_name}" != *[!A-Za-z0-9_-]* ]] || { echo "Invalid environment name: ${environment_name}" >&2; exit 2; }
    [[ -f "${SCRIPT_DIR}/${environment_name}.yml" ]] || { echo "Missing YAML: ${environment_name}" >&2; exit 2; }
    prefix="${ENV_ROOT}/${environment_name}"
    if [[ -e "${prefix}" && "${SKIP_EXISTING}" != 1 && "${CHECK_ONLY}" != 1 ]]; then
        echo "Environment already exists; use --skip-existing: ${prefix}" >&2
        exit 1
    fi
done

check_environment() {
    local name=$1 prefix="${ENV_ROOT}/$1"
    local wrapper_root="${PROJECT_ROOT}/MetaVirome"
    if [[ "${SKIP_CORE}" == 1 || "${CHECK_ONLY}" == 1 || ! -d "${wrapper_root}/scripts" ]]; then
        wrapper_root=$("${ENV_ROOT}/MetaVirome/bin/python" -I -c 'from pathlib import Path; import MetaVirome; print(Path(MetaVirome.__file__).resolve().parent)')
    fi
    echo "Checking wrappers in ${wrapper_root}"
    "${SOLVER}" run --no-capture-output --prefix "${prefix}" \
        python "${SCRIPT_DIR}/check_environment.py" "${name}" "${prefix}" \
        --report "${ENV_ROOT}/.install/${name}.validation.json" --wrapper-root "${wrapper_root}"
}

check_core_package() {
    [[ -x "${ENV_ROOT}/MetaVirome/bin/MetaVirome" ]] || { echo "The core MetaVirome command is missing; install the package in the selected core environment." >&2; exit 1; }
    (
        cd -- "${ENV_ROOT}"
        "${SOLVER}" run --no-capture-output --prefix "${ENV_ROOT}/MetaVirome" "${ENV_ROOT}/MetaVirome/bin/MetaVirome" --help
        "${SOLVER}" run --no-capture-output --prefix "${ENV_ROOT}/MetaVirome" \
            python -c 'from pathlib import Path; import hashlib, MetaVirome; p=Path(MetaVirome.__file__).parent/"lifestyle_prediction"/"deephage_models"; rows=[line.split() for line in (p/"SHA256SUMS").read_text().splitlines() if line.strip()]; assert len(rows)==4, "Model manifest must list four models"; assert all(hashlib.sha256((p/name).read_bytes()).hexdigest()==digest for digest,name in rows), "Bundled DeePhage models are missing or corrupted"'
    )
}

create_environment() {
    local name=$1 prefix=$2 definition=$3 log status
    local retry="${ENV_ROOT}/.install/${name}.compat.yml"
    local -a create=("${SOLVER}" env create --prefix "${prefix}" --file)
    if [[ "${METAVIROME_STRICT_BUILDS:-0}" == 1 || ! "${name}" =~ ^Virome-(DeePhage|VIBRANT|MetaPop)$ ]]; then
        "${create[@]}" "${definition}"
        return
    fi

    # Only diagnose the current attempt, never earlier failures in the install log.
    log=$(mktemp "${ENV_ROOT}/.install/solve.XXXXXXXX")
    if "${create[@]}" "${definition}" 2>&1 | tee "${log}"; then
        rm -f -- "${log}"
        return 0
    else
        status=$?
    fi
    if [[ -e "${prefix}" || -L "${prefix}" ]] ||
       ! grep -Eqi 'PackagesNotFoundError|ResolvePackageNotFound|UnsatisfiableError|Could not solve for environment specs' "${log}"; then
        rm -f -- "${log}"
        return "${status}"
    fi
    rm -f -- "${log}"

    # Keep exact versions, pip entries and named variants (BLAS, mutexes, ABI).
    awk '
        /^  - [A-Za-z0-9_.-]+=[^=[:space:]]+=(py[0-9]*|r[0-9]+)?h[0-9a-f]+_[0-9]+$/ {
            sub(/=[^=]+$/, "")
            sub(/=/, "==")
        }
        { print }
    ' "${definition}" > "${retry}"
    if cmp -s "${definition}" "${retry}"; then return "${status}"; fi
    echo "[RETRY] ${name}: keeping exact versions, relaxing hashed builds once. See ${retry}"
    "${create[@]}" "${retry}"
}

# Validate the separately bootstrapped core as well when called by set_up_env.
if [[ "${SKIP_CORE}" == 1 ]]; then
    check_environment MetaVirome
    check_core_package
fi

for environment_name in "${REQUESTED_ENVIRONMENTS[@]}"; do
    yaml_file="${SCRIPT_DIR}/${environment_name}.yml"
    environment_prefix="${ENV_ROOT}/${environment_name}"
    if [[ ! -f "${yaml_file}" ]]; then
        echo "Unknown environment or missing YAML: ${environment_name}" >&2
        exit 2
    fi
    fingerprint="${ENV_ROOT}/.install/${environment_name}.yaml.sha256"
    current_sha=$(sha256sum "${yaml_file}" | awk '{print $1}')
    if [[ "${CHECK_ONLY}" == 1 || -e "${environment_prefix}" ]]; then
        if [[ -f "${fingerprint}" && "$(< "${fingerprint}")" != "${current_sha}" ]]; then
            # Accept only the previous core definition with the older build requirement.
            if [[ "${environment_name}" != MetaVirome ||
                  "$(< "${fingerprint}")" != "$(sed 's/^  - setuptools>=77\.0\.3$/  - setuptools>=64/' "${yaml_file}" | sha256sum | awk '{print $1}')" ]]; then
                echo "YAML changed since installation: ${environment_name}; use a new environment root or rebuild explicitly." >&2
                exit 1
            fi
            echo "Found the previous core definition with setuptools>=64."
        fi
        if [[ "${environment_name}" == MetaVirome && "${CHECK_ONLY}" != 1 ]]; then
            # The local build uses --no-build-isolation. Fail before setting up other tools.
            installed=$("${environment_prefix}/bin/python" -I -c 'from importlib.metadata import version; print(version("setuptools"))')
            if ! printf '%s\n' 77.0.3 "${installed}" | sort -V -C; then
                echo "Core setuptools ${installed} is too old. Activate ${environment_prefix} and run: conda install 'setuptools>=77.0.3'" >&2
                exit 1
            fi
        fi
        check_environment "${environment_name}"
        if [[ "${CHECK_ONLY}" != 1 && ! -f "${fingerprint}" ]]; then
            printf '%s\n' "${current_sha}" > "${fingerprint}"
        fi
        echo "[SKIP] Validated existing environment: ${environment_name}"
        continue
    fi
    echo "Creating ${environment_name} at ${environment_prefix}"
    # Keep exported files and their existing fingerprints intact. Resolve channel
    # names through the user's Conda configuration for new environments.
    if grep -q 'mirrors.tuna.tsinghua.edu.cn/' "${yaml_file}"; then
        resolved="${ENV_ROOT}/.install/${environment_name}.resolved.yml"
        awk '
            /^channels:/ { channels=1 }
            /^dependencies:/ { channels=0 }
            channels && /^  - / {
                sub(/https:\/\/mirrors\.tuna\.tsinghua\.edu\.cn\/anaconda\/cloud\//, "")
                sub(/https:\/\/mirrors\.tuna\.tsinghua\.edu\.cn\/anaconda\/pkgs\/main$/, "defaults")
                if (seen[$0]++) next
            }
            { print }
        ' "${yaml_file}" > "${resolved}"
        yaml_file="${resolved}"
    fi
    create_environment "${environment_name}" "${environment_prefix}" "${yaml_file}"
    check_environment "${environment_name}"
    printf '%s\n' "${current_sha}" > "${fingerprint}"
done

core_requested=false
for environment_name in "${REQUESTED_ENVIRONMENTS[@]}"; do
    if [[ "${environment_name}" == "MetaVirome" ]]; then
        core_requested=true
        break
    fi
done

if [[ "${core_requested}" == true ]]; then
    if [[ "${CHECK_ONLY}" != 1 ]]; then
        echo "Installing MetaVirome into ${ENV_ROOT}/MetaVirome"
        "${SOLVER}" run --no-capture-output --prefix "${ENV_ROOT}/MetaVirome" \
            python -m pip install --no-deps --no-build-isolation "${PROJECT_ROOT}"
    fi
    # Verify the installed package from outside the source checkout.
    check_core_package
fi

echo "Requested MetaVirome environments were created successfully."
