#!/usr/bin/env bash
# Real driver bugs, found on the wire: see README.md.
#
#   bash demos/real-bugs/run.sh               every bug on the list that runs
#   bash demos/real-bugs/run.sh pcf8523       one or more of them, by name
#
# Needs verilator, a C++ compiler, make, git, python3 with test/requirements.txt,
# riscv64-unknown-elf-gcc, openocd (0.12) and gdb-multiarch. The first run fetches
# Hazard3 and Zephyr's files at fixed commits. Everything lands in build/.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export B="${B:-$HERE/build}"
PYTHON="${PYTHON:-python3}"
for tool in verilator make git g++ "$PYTHON" "${CROSS:-riscv64-unknown-elf-}gcc" "${OPENOCD:-openocd}" "${GDB:-gdb-multiarch}"; do
  command -v "$tool" > /dev/null || { echo "run.sh: $tool is not installed" >&2; exit 2; }
done
CASES="$*" bash "$HERE/build.sh"
"$PYTHON" "$HERE/run.py" "$@"
"$PYTHON" "$HERE/judge.py" "$@"
