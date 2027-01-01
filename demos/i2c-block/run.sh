#!/usr/bin/env bash
# From a byte on an I2C bus that hardware makes to the thread and the line of C: see README.md.
#
#   bash demos/i2c-block/run.sh                 the scenes: a story, its controls, calls that return at once
#   bash demos/i2c-block/run.sh scenes story    one or more scenes
#   bash demos/i2c-block/run.sh random 1-60     random programs, by seed. 1-60 takes hours. 1001-1003 is a short try
#   bash demos/i2c-block/run.sh patience        how long each controller puts up with a held clock
#   bash demos/i2c-block/run.sh buses           a program with two I2C buses, without a simulation
#   bash demos/i2c-block/run.sh play            a GDB prompt on the story. Try: continue, backtrace, monitor who
#
# Needs verilator, a C++ compiler, make, git, cmake, ninja, dtc, riscv64-unknown-elf-gcc, openocd (0.12),
# gdb-multiarch, and python3 with test/requirements.txt and demos/i2c-block/requirements.txt. The first run
# fetches the processor, the controllers and Zephyr at fixed commits. Everything lands in build/.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export B="${B:-$HERE/build}"
PYTHON="${PYTHON:-python3}"
for tool in verilator make git g++ cmake ninja dtc "$PYTHON" "${CROSS:-riscv64-unknown-elf-}gcc" \
    "${OPENOCD:-openocd}" "${GDB:-gdb-multiarch}"; do
  command -v "$tool" > /dev/null || { echo "run.sh: $tool is not installed" >&2; exit 2; }
done
what="${1:-scenes}"
shift || true
case "$what" in
  scenes) "$PYTHON" "$HERE/scenes.py" "$@" ;;
  random) "$PYTHON" "$HERE/random/lines.py" --seeds "${1:-1001-1003}" "${@:2}" ;;
  patience) "$PYTHON" "$HERE/patience/measure.py" "$@" ;;
  buses) "$PYTHON" "$HERE/test_two_buses.py" ;;
  play) "$PYTHON" "$HERE/session.py" ;;
  *) sed -n '2,14p' "${BASH_SOURCE[0]}"; exit 2 ;;
esac
