#!/bin/bash
# Load a bitstream into the FPGA of the Arty, over the USB cable to its Raspberry Pi: load.sh FILE.bit
# Only the memory of the FPGA is written. A power cycle brings the board's own image back.
set -eu
who
if pgrep -a 'openFPGALoader|openocd|artyhost|vivado|xc3sprog' ; then
  echo "somebody uses the board" >&2; exit 1
fi
case "$1" in *.xz) xz -dc "$1" > /tmp/chameleon-arty.bit; set -- /tmp/chameleon-arty.bit ;; esac
openFPGALoader -b arty "$1" 2>&1 | tr '\r' '\n' | grep -av '%' | tail -5
rm -f /tmp/chameleon-arty.bit
