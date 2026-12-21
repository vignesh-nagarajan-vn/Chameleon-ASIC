#!/usr/bin/env bash
# Zero-delay simulation of the CI tt_submission. Run from the worktree root.
set -euo pipefail
artifact=${1:-runs/usb-v14}
top=tt_um_vignesh_nagarajan_vn_chameleon
lib=$PDK_ROOT/$PDK/libs.ref/${PDK#ihp-}_stdcell/verilog
out=runs/usb-gates
mkdir -p "$out"
# The CI artifact predates B-02. Pin its netlist independently of current RTL.
echo "6d3af6a3c74e3a58e406fb57c0403d3f80bbaa9c8bb83d03c4c86613faeabd12  $artifact/tt_submission/$top.v" | sha256sum -c -
cat "$artifact/tt_submission/commit_id.json"

# The PDK's two dfrbpq cells use specify-delayed ports and a sequential
# UDP. Verilator cannot simulate that UDP. Substitute their functional
# positive-edge, asynchronous active-low reset equivalents in a local copy.
python - "$lib/${PDK#ihp-}_stdcell.v" "$out/cells.v" <<'PY'
import re
import sys
from pathlib import Path

cells = Path(sys.argv[1]).read_text()
cells, count = re.subn(
    r'module (sg13cmos5l_dfrbpq_[12]) .*?endmodule',
    r"""module \1(output reg Q, input CLK, D, RESET_B);
    always @(posedge CLK or negedge RESET_B)
        if (!RESET_B) Q <= 0;
        else Q <= D;
endmodule""", cells, flags=re.S)
assert count == 2
Path(sys.argv[2]).write_text(cells)
PY
verilator --cc --exe --build -j 3 --prefix Vchip --Mdir "$out" \
  --top-module "$top" --no-timing -Wno-fatal -Wno-PINMISSING \
  -DFUNCTIONAL -DSIM -DSYNTHESIS -CFLAGS "-O3 -march=native" \
  demos/usb/sim/fast.cpp test/sram_model/RM*.v \
  "$lib/${PDK#ihp-}_udp.v" "$out/cells.v" "$artifact/tt_submission/$top.v"
