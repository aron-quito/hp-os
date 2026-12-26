#!/usr/bin/env bash
set -euo pipefail

# hpOS archiso Builder — stages repo into /opt/hpos inside airootfs and invokes mkarchiso

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
WORK_DIR="${REPO_ROOT}/work"
OUT_DIR="${REPO_ROOT}/out"
PROFILE_DIR="${WORK_DIR}/profile"

if ! command -v mkarchiso >/dev/null 2>&1; then
  echo "Error: mkarchiso no está instalado. Instálalo en Arch con: sudo pacman -S archiso" >&2
  exit 1
fi

rm -rf "${WORK_DIR}"
mkdir -p "${PROFILE_DIR}" "${OUT_DIR}"

cp -r "${SCRIPT_DIR}/"* "${PROFILE_DIR}/"
mkdir -p "${PROFILE_DIR}/airootfs/opt/hpos"
for item in core desktop docs installer system; do
  cp -r "${REPO_ROOT}/${item}" "${PROFILE_DIR}/airootfs/opt/hpos/"
done
chmod 755 "${PROFILE_DIR}/airootfs/root/customize_airootfs.sh"
chmod 755 "${PROFILE_DIR}/airootfs/usr/local/bin/hpos-install-disk"

mkarchiso -v -w "${WORK_DIR}/archiso-work" -o "${OUT_DIR}" "${PROFILE_DIR}"

(
  cd "${OUT_DIR}"
  for iso in hpOS-*.iso; do
    if [[ -f "${iso}" ]]; then
      sha256sum "${iso}" > "${iso}.sha256"
    fi
  done
)

echo "✓ ISO generada en ${OUT_DIR}/"
ls -lh "${OUT_DIR}"
