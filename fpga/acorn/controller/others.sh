#!/bin/bash
# The programs of others.py that are not on the Pi, in /tmp/chameleon-others: i2c-tools 4.4 from its source with debug
# information and nothing else changed, smbus2 and py-spy from PyPI, all with a checksum. Needs no root.
set -eu
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd); to=${1:-/tmp/chameleon-others}
mkdir -p "$to"; cd "$to"
get() { [ -e "$2" ] || curl -sfL -o "$2" "$1"; echo "$3  $2" | sha256sum -c --quiet; }
get https://mirrors.edge.kernel.org/pub/software/utils/i2c-tools/i2c-tools-4.4.tar.xz i2c-tools.tar.xz 8b15f0a880ab87280c40cfd7235cfff28134bf14d5646c07518b1ff6642a2473
[ -d i2c-tools-4.4 ] || tar xJf i2c-tools.tar.xz
make -s -C i2c-tools-4.4 CFLAGS="-O2 -g -gno-statement-frontiers -funwind-tables" USE_STATIC_LIB=1 BUILD_STATIC_LIB=1 > make.txt 2>&1
gcc -O1 -funwind-tables -shared -fPIC -o shim.so "$here/shim.c" -ldl
if [ ! -x py-spy ] || [ ! -d smbus2 ]; then
  rm -rf wheels; mkdir wheels
  printf '%s\n' "py-spy==0.4.4 --hash=sha256:b6a19affdc08b2080f1cd6a05b70865700b92b146c3423f57335e0c06866e3a0" "smbus2==0.6.1 --hash=sha256:75ec7929adccf9068c6c381f69e4f7b9ecf260fa8b04b4359506335b769d9ed5" > wanted.txt
  python3 -m pip download -q --no-deps --require-hashes -d wheels -r wanted.txt
  python3 -m zipfile -e wheels/py_spy*.whl spy; cp spy/*/scripts/py-spy py-spy; chmod +x py-spy
  python3 -m zipfile -e wheels/smbus2*.whl smbus2
fi
echo "programs of others are ready in $to"
