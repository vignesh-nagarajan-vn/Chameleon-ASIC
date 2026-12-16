#!/usr/bin/env bash
# Area study: synthesizes a design with Yosys and maps it to the IHP
# SG13CMOS5L standard cells (typical corner, 1.20 V, 25 C), then reports cell
# counts and area. Reports go to docs/area/.
#   scripts/area.sh   engine block, one FIFO, the current top and the chip core
#                     (the SRAM macro counted from its liberty area)
# Set COMMIT to label the reports when git is not usable (WSL worktrees).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

LIB="$HOME/asic/pdk/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_typ_1p20V_25C.lib"
out=docs/area
work="$(mktemp -d)"
mkdir -p "$out"

(cd hw && dune build 2>&1)
(cd hw && dune exec --no-print-directory ./bin/generate.exe engine_block) > "$work/engine_block.v"
(cd hw && dune exec --no-print-directory ./bin/generate.exe engine_fifo) > "$work/engine_fifo.v"
(cd hw && dune exec --no-print-directory ./bin/generate.exe chip) > "$work/chip.v"
SRAM_LIB="$HOME/asic/pdk/ihp-sg13cmos5l/libs.ref/sg13cmos5l_sram/lib/RM_IHPSG13_1P_1024x32_c2_bm_bist_typ_1p20V_25C.lib"

synth() { # name top verilog [macro liberty]
  local name=$1 top=$2 src=$3 macro=${4:-}
  local read_macro="" stat_macro=""
  if [ -n "$macro" ]; then
    read_macro="read_liberty -lib $macro"
    stat_macro="-liberty $macro"
  fi
  yosys -q -l "$work/$name.log" -p "
    $read_macro
    read_verilog -sv $src
    synth -top $top -flatten
    dfflibmap -liberty $LIB
    abc -liberty $LIB
    opt_clean -purge
    tee -o $work/$name.stat stat -liberty $LIB $stat_macro
  " > /dev/null
  {
    echo "# Area report: $name"
    echo "# commit ${COMMIT:-$(git rev-parse --short HEAD 2>/dev/null || echo unknown)}, $(yosys -V)"
    echo "# liberty $(basename "$LIB")"
    grep -v '^$' "$work/$name.stat"
  } > "$out/$name.txt"
  echo "== $name"
  grep -E " cells$|Chip area|dfrbp" "$out/$name.txt" | head -20
}

synth engine_block chameleon_engine_block "$work/engine_block.v"
synth engine_fifo chameleon_engine_fifo "$work/engine_fifo.v"
synth top tt_um_vignesh_nagarajan_vn_chameleon src/chameleon.v
synth chip chameleon_chip "$work/chip.v" "$SRAM_LIB"
rm -rf "$work"
