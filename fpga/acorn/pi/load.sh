#!/bin/bash
# Load a bitstream into the FPGA of the card, on its Raspberry Pi: load.sh FILE.bit
# Nothing is written to the flash memory of the card. A power cycle brings its own image back.
set -eu
exec 9< /dev/gpiomem0
flock -n 9 || { echo "the JTAG pins are in use" >&2; exit 1; }     # chamhost takes the same lock
card=/sys/bus/pci/devices/0001:01:00.0
[ -e $card ] && echo 1 | sudo tee $card/remove > /dev/null     # or the Pi restarts when the card goes away
chip=$(gpiodetect | awk '/pinctrl-rp1/ {print $1; exit}')
[ "$(readlink -f /dev/gpiochip0)" = "/dev/$chip" ] || gpiodetect | grep -q '^gpiochip0 .*rp1' || sudo ln -sfn "/dev/$chip" /dev/gpiochip0
openFPGALoader --cable libgpiod --pins 10:9:11:8 "$1" 2>&1 | tr '\r' '\n' | grep -v '%' | tail -5
for p in 8 9 10 11; do sudo pinctrl set $p ip pd; done
