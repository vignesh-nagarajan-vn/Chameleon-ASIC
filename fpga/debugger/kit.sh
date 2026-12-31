#!/usr/bin/env bash
# The compiled programs for the Raspberry Pi, which has no RISC-V compiler: pi/programs.tar.xz.
#
#   kit.sh            builds the programs of demos/wire-to-code and demos/real-bugs with their own build.sh, and
#                     packs them. Run it on Ubuntu 26.04, as the workflow `real bugs` does: another compiler
#                     makes other programs, and the results of the simulation are from this one
#   kit.sh check      the same, and compares every program with the packed one
#
# In the archive are also the drivers and those files of Zephyr that GDB shows. They are Zephyr's, Apache-2.0,
# with its LICENSE. The programs are the ones of the simulation, not changed for the board.
set -euo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
W=${KIT:-$HERE/build/kit}
P=$W/pack/programs
mkdir -p "$W"/{rb,w2c}/obj
for k in rb w2c; do printf '#!/bin/sh\n' > "$W/$k/obj/Vw2c_top"; chmod +x "$W/$k/obj/Vw2c_top"; done   # no simulator needed
CASES=$(sed -n 's/^name = "\(.*\)"/\1/p' "$ROOT/demos/real-bugs/bugs.toml" | tr '\n' ' ')
B=$W/w2c bash "$ROOT/demos/wire-to-code/build.sh"
CASES=$CASES B=$W/rb bash "$ROOT/demos/real-bugs/build.sh"
rm -rf "$W/pack"
for k in rb w2c; do
  mkdir -p "$P/$k"
  cp "$W/$k/"*.elf "$P/$k/"
  names=$(for e in "$W/$k/"*.elf; do "${CROSS:-riscv64-unknown-elf-}objdump" --dwarf=decodedline "$e"; done |
    grep -oE '[A-Za-z0-9_-]+\.[ch]:' | tr -d : | sort -u)
  (cd "$W/$k/zephyr-src" && find . -path ./.git -prune -o -type f -print) | sed 's|^\./||' | sort | while read -r f; do
    if [ "$f" = LICENSE ] || grep -qxF "$(basename "$f")" <<< "$names"; then
      mkdir -p "$P/$k/zephyr-src/$(dirname "$f")" && cp "$W/$k/zephyr-src/$f" "$P/$k/zephyr-src/$f"
    fi
  done
done
cp -r "$W/rb/generated" "$P/rb/"
for c in $CASES; do mkdir -p "$P/rb/src" && cp -r "$W/rb/src/$c" "$P/rb/src/"; done
# Of the code and data only: the debug information has the folder of the build in it
sums() { (cd "$1" && find . -name '*.elf' | sort | while read -r e; do
  "${CROSS:-riscv64-unknown-elf-}objcopy" -O binary "$e" "$W/one.bin"; echo "$(sha256sum < "$W/one.bin" | cut -d' ' -f1)  $e"; done); }
if [ "${1:-}" = check ]; then
  rm -rf "$W/have" && mkdir "$W/have" && tar -xf "$HERE/pi/programs.tar.xz" -C "$W/have"
  sums "$P" > "$W/new.sha256"
  sums "$W/have/programs" > "$W/have.sha256"
  diff "$W/new.sha256" "$W/have.sha256"
  echo "$(wc -l < "$W/new.sha256") programs are the packed ones"
else
  tar --sort=name --owner=0 --group=0 --numeric-owner --mtime=2026-12-31 --mode=u+rwX,go+rX,go-w -C "$W/pack" -cf - programs | xz -9e > "$HERE/pi/programs.tar.xz"
  ls -l "$HERE/pi/programs.tar.xz"
fi
