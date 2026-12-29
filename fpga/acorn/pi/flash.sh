#!/bin/bash
# The chip reads the flash memory of the card, on the Raspberry Pi of a borrowed card (README.md):
#   bash fpga/acorn/pi/flash.sh       half a minute. Nothing is written to that memory
# First openFPGALoader reads 64 KB of it with a bitstream of its own. Then the build of the chip
# with that memory on its pins is loaded, and flash.py compares.
set -eu
cd "$(dirname "${BASH_SOURCE[0]}")"
SHA=ae1df612a77b4048c110d4aea4b64a4933bf33be2f62d6f9ba4ce5f88eba21f0
b=../build
mkdir -p $b
xz -dc ../chameleon-flash.bit.xz > $b/chameleon-flash.bit
echo "$SHA  $b/chameleon-flash.bit" | sha256sum -c --quiet
gcc -O2 -o $b/chamhost ../host.c
card=/sys/bus/pci/devices/0001:01:00.0
[ ! -e $card ] || echo 1 | sudo tee $card/remove > /dev/null     # as in load.sh
rm -f $b/card.bin
flock -n /dev/gpiomem0 openFPGALoader --cable libgpiod --pins 10:9:11:8 --fpga-part xc7a200tfbg484 \
  --dump-flash -o 0 --file-size 65536 $b/card.bin 2>&1 | grep "JEDEC\|Detected"
bash load.sh $b/chameleon-flash.bit > /dev/null
python3 flash.py $b/card.bin "$@"
