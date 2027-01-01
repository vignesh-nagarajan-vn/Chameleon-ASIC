#!/usr/bin/env bash
# Your I2C driver on a simulated board, and for each byte on the wire: which line of C computed it?
#
#   bash demos/your-driver/run.sh FILE.c [MORE.c ...] [--at 2F] [--regs "FE=5D 00=12"] [--level -Og]
#
#   --at      the address of your device, 7 bits, hexadecimal, such as 2F or 0x2F
#   --regs    what its registers have at the start. All others have 0, and they keep what you write
#   --level   the optimization of the compiler. -O0 if you say nothing, because then no line is joined with another
#
# Without a file it takes example.c. Your file has a function `void app(void)` and includes bus.h.
# Needs verilator, g++, make, git, python3, and riscv64-unknown-elf-gcc. On Ubuntu:
#   sudo apt install verilator g++ make git python3 python3-pyelftools gcc-riscv64-unknown-elf
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
for tool in verilator g++ make git python3 "${CROSS:-riscv64-unknown-elf-}gcc"; do
  command -v "$tool" > /dev/null || { echo "run.sh: $tool is not installed. On Ubuntu:
  sudo apt install verilator g++ make git python3 python3-pyelftools gcc-riscv64-unknown-elf" >&2; exit 2; }
done
[ -x "${B:-$HERE/../author/build}/obj/Vw2c_top" ] || echo "The simulated board is built now, once. That takes some minutes."
bash "$HERE/../author/build.sh"
exec python3 "$HERE/yours.py" "$@"
