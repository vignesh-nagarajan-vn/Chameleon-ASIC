#!/usr/bin/env bash
# The liberty files for area.py, pinned: fetch_pdk.sh FOLDER
# The SRAM macro is the same cell in both PDKs, and only sg13g2 has its file in this commit.
set -euo pipefail
base=https://raw.githubusercontent.com/IHP-GmbH/IHP-Open-PDK/e73adb4045731ddec21634146d536380057f6a26
mkdir -p "$1"
cd "$1"
curl -fsSLO "$base/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_typ_1p20V_25C.lib"
curl -fsSLO "$base/ihp-sg13g2/libs.ref/sg13g2_sram/lib/RM_IHPSG13_1P_1024x32_c2_bm_bist_typ_1p20V_25C.lib"
sha256sum -c <<'SUMS'
34163f3e7de9f854afac57332ba06f1739b78e7ac35660a8a5ddd39c570124ad  sg13cmos5l_stdcell_typ_1p20V_25C.lib
4eba4f904ad61e1c0dbb78a6b636e486335be19803370048276438e41a0c26d3  RM_IHPSG13_1P_1024x32_c2_bm_bist_typ_1p20V_25C.lib
SUMS
