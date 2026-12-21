#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

SOURCE_ICON="${PROJECT_DIR}/../frontend/public/img/icon.png"
BUILD_DIR="${PROJECT_DIR}/build"
OUTPUT_ICON="${BUILD_DIR}/icon.png"

if [[ ! -f "${SOURCE_ICON}" ]]; then
  echo "Icon source not found: ${SOURCE_ICON}"
  exit 1
fi

if ! command -v sips >/dev/null 2>&1; then
  echo "sips not found (required on macOS)."
  exit 1
fi

mkdir -p "${BUILD_DIR}"
rm -rf "${BUILD_DIR}/icon.iconset"
sips -z 1024 1024 "${SOURCE_ICON}" --out "${OUTPUT_ICON}" >/dev/null
echo "Generated macOS icon: ${OUTPUT_ICON}"
