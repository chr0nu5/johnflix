#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
APP_NAME="Johnflix.app"
APPLICATIONS_DIR="/Applications"
TARGET_APP="${APPLICATIONS_DIR}/${APP_NAME}"

echo "==> Johnflix Desktop (macOS) installer"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "This installer is for macOS only."
  exit 1
fi

if ! command -v node >/dev/null 2>&1; then
  echo "Node.js not found. Install Node 20+ and try again."
  exit 1
fi

if ! command -v npm >/dev/null 2>&1; then
  echo "npm not found. Install Node 20+ and try again."
  exit 1
fi

cd "${PROJECT_DIR}"

echo "==> Installing dependencies"
if [[ -f "package-lock.json" ]]; then
  npm ci
else
  npm install
fi

echo "==> Building macOS app bundle"
npm run dist:mac:app

APP_BUNDLE="$(find "${PROJECT_DIR}/dist" -maxdepth 3 -type d -name "${APP_NAME}" | head -n 1 || true)"
if [[ -z "${APP_BUNDLE}" ]]; then
  echo "Could not find built app bundle in dist/. Build output:"
  find "${PROJECT_DIR}/dist" -maxdepth 3 -print || true
  exit 1
fi

echo "==> Installing into ${APPLICATIONS_DIR}"
if [[ -d "${TARGET_APP}" ]]; then
  rm -rf "${TARGET_APP}" 2>/dev/null || sudo rm -rf "${TARGET_APP}"
fi

cp -R "${APP_BUNDLE}" "${APPLICATIONS_DIR}" 2>/dev/null || sudo cp -R "${APP_BUNDLE}" "${APPLICATIONS_DIR}"

echo "==> Removing macOS quarantine attribute (if any)"
xattr -dr com.apple.quarantine "${TARGET_APP}" 2>/dev/null || true

echo "==> Installed: ${TARGET_APP}"
echo "==> Opening app"
open -a "${TARGET_APP}"
