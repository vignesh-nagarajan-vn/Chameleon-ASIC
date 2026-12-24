#!/usr/bin/env bash
# A live, simulated I2C bus and a GDB prompt on it. No Linux guest, no QEMU.
#
#   bash demos/breakpoints/play.sh
#
# Needs gdb, verilator, a C++ compiler, make and Python 3. The first start
# builds the chip, which takes about a minute.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$HERE/../.."
B="${OUT:-$HERE/build}"
TOP=tt_um_vignesh_nagarajan_vn_chameleon
for tool in "${GDB:-gdb}" verilator make "${PYTHON:-python3}"; do
  command -v "$tool" > /dev/null || { echo "play.sh: $tool is not installed" >&2; exit 1; }
done
mkdir -p "$B"
KERNEL=none                     # setup.sh also finds a kernel for run.sh
. "$HERE/setup.sh"
exec "${PYTHON:-python3}" "$HERE/play.py" "$B/obj/V$TOP" "$B/lines.txt" "$B/play.log" "${PORT:-0}" \
  "${GDB:-gdb}" -nx -q "$@" -ex "set confirm off" -ex "set architecture i386"
