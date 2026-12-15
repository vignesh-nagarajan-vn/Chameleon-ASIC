#!/usr/bin/env bash
# Area study: synthesizes a design with Yosys and maps it to the IHP
# SG13CMOS5L standard cells (typical corner, 1.20 V, 25 C), then reports cell
# counts and area. Reports go to docs/area/.
#   scripts/area.sh   engine block, one FIFO, and the current top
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

synth() { # name top verilog
  local name=$1 top=$2 src=$3
  yosys -q -l "$work/$name.log" -p "
    read_verilog -sv $src
    synth -top $top -flatten
    dfflibmap -liberty $LIB
    abc -liberty $LIB
    opt_clean -purge
    tee -o $work/$name.stat stat -liberty $LIB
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
rm -rf "$work"
