#!/usr/bin/env bash
# Wrong bytes for real drivers: every byte that a sensor sends is changed on the
# wire, one in each run, and the driver has to cope.
#
#   bash demos/wrong-bytes/run.sh --short   one value for each byte of the first reading, no GDB. A few minutes
#   bash demos/wrong-bytes/run.sh           everything, about an hour on 4 cores
#
# Needs verilator, a C++ compiler with its sanitizers, make, git, patch, python3
# and riscv64-unknown-elf-gcc. The full run also needs openocd (0.12) and
# gdb-multiarch. The first run fetches Hazard3 and ten files of Zephyr at fixed
# commits. Everything lands in build/.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export B="${B:-$HERE/build}"
PYTHON="${PYTHON:-python3}"
short="${1:-}"
tools=(verilator make git patch g++ "$PYTHON" "${CROSS:-riscv64-unknown-elf-}gcc")
[ "$short" = --short ] || tools+=("${OPENOCD:-openocd}" "${GDB:-gdb-multiarch}")
for tool in "${tools[@]}"; do
  command -v "$tool" > /dev/null || { echo "run.sh: $tool is not installed" >&2; exit 2; }
done
bash "$HERE/build.sh"
if [ "$short" = --short ]; then
  "$PYTHON" "$HERE/sweep.py" chip --short
  "$PYTHON" "$HERE/sweep.py" replay --short       # the same runs, without the chip
else
  "$PYTHON" "$HERE/sweep.py" replay
  "$PYTHON" "$HERE/sweep.py" chip
  "$PYTHON" "$HERE/where.py"
fi
"$PYTHON" "$HERE/beside.py"
"$PYTHON" "$HERE/judge.py"
