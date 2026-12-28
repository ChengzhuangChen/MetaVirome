#!/usr/bin/env bash
set -euo pipefail

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
    echo "Usage: $0 TAX_DB_DIRECTORY OUTPUT_ARCHIVE.tar.gz"
    exit 0
fi

if [[ $# -ne 2 ]]; then
    echo "Usage: $0 TAX_DB_DIRECTORY OUTPUT_ARCHIVE.tar.gz" >&2
    exit 2
fi

SOURCE_DIR=$(cd -- "$1" && pwd)
PYTHON_COMMAND=${METAVIROME_PYTHON:-python3}
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
OUTPUT_ARCHIVE=$2
OUTPUT_PARENT=$(dirname -- "${OUTPUT_ARCHIVE}")
mkdir -p "${OUTPUT_PARENT}"
OUTPUT_PARENT=$(cd -- "${OUTPUT_PARENT}" && pwd)
OUTPUT_ARCHIVE="${OUTPUT_PARENT}/$(basename -- "${OUTPUT_ARCHIVE}")"
case "${OUTPUT_ARCHIVE}" in
    "${SOURCE_DIR}"/*) echo "The output archive must be outside Tax_db." >&2; exit 2 ;;
    *.tar.gz) ;;
    *) echo "Output must use a .tar.gz suffix." >&2; exit 2 ;;
esac
"${PYTHON_COMMAND}" "${SCRIPT_DIR}/verify_databases.py" "$(dirname -- "${SOURCE_DIR}")" tax --database-path "${SOURCE_DIR}"
if [[ -n "$(find "${SOURCE_DIR}" -type l -print -quit)" ]]; then
    echo "Tax_db contains symbolic links; create a regular-file copy before packaging." >&2
    exit 2
fi

REQUIRED_FILES=(
    NCBI_RefSeq_viral.dmnd
    pro2ictv_8_rank_tax.txt
    marker_VOG.hmm
    VOG_marker_table.txt
    IMGVR_high-quality_phage_vOTU_representatives.faa
    IMGVR_high-quality_phage_vOTU_representatives_pro2viral_gn_map.csv
)

for required_file in "${REQUIRED_FILES[@]}"; do
    if [[ ! -s "${SOURCE_DIR}/${required_file}" ]]; then
        echo "Missing required Tax_db file: ${SOURCE_DIR}/${required_file}" >&2
        exit 1
    fi
done

if [[ -e "${OUTPUT_ARCHIVE}" || -L "${OUTPUT_ARCHIVE}" || -e "${OUTPUT_ARCHIVE}.part" || -e "${OUTPUT_ARCHIVE}.sha256" || -L "${OUTPUT_ARCHIVE}.sha256" ]]; then
    echo "Output archive already exists: ${OUTPUT_ARCHIVE}" >&2
    exit 1
fi

tar -czf "${OUTPUT_ARCHIVE}.part" -C "$(dirname -- "${SOURCE_DIR}")" "$(basename -- "${SOURCE_DIR}")"
gzip -t "${OUTPUT_ARCHIVE}.part"
mv "${OUTPUT_ARCHIVE}.part" "${OUTPUT_ARCHIVE}"
(
    cd -- "${OUTPUT_PARENT}"
    sha256sum "$(basename -- "${OUTPUT_ARCHIVE}")" > "$(basename -- "${OUTPUT_ARCHIVE}").sha256"
)
echo "Created ${OUTPUT_ARCHIVE}"
echo "Created ${OUTPUT_ARCHIVE}.sha256"
