#!/bin/bash
# The chip learns protocols that your word invents, on the Raspberry Pi of a borrowed card (README.md):
#   bash fpga/acorn/pi/learn.sh WORD [HOW MANY]      about two minutes for ten
# It puts the bitstream of the results into the FPGA, not into the flash memory of the card.
set -eu
cd "$(dirname "${BASH_SOURCE[0]}")"
[ $# -ge 1 ] || { echo "learn.sh WORD [HOW MANY]: any word, it is the seed of the protocols" >&2; exit 1; }
SHA=bf8c8df85e557a40efa758ea40f940b9ee6a68c58f3743c77fe7fac3395c4d99
b=../build
mkdir -p $b
xz -dc ../chameleon.bit.xz > $b/chameleon.bit
echo "$SHA  $b/chameleon.bit" | sha256sum -c --quiet
gcc -O2 -o $b/chamhost ../host.c
gcc -O2 -pthread -o $b/wave wave.c
bash load.sh $b/chameleon.bit > /dev/null
sudo python3 learn.py "$1" 1 "${2:-10}"
