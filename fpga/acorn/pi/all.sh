#!/bin/bash
# Everything at once, on the Raspberry Pi of a borrowed card (fpga/acorn/README.md, "Run it yourself"):
#   bash fpga/acorn/pi/all.sh          about three minutes. The last line says how many tests passed
#   bash fpga/acorn/pi/all.sh clean    only let go of the wires and stop what is left of a run
# It puts the bitstream of this repository into the FPGA, not into the flash memory of the card.
set -u
cd "$(dirname "${BASH_SOURCE[0]}")"
SHA=bf8c8df85e557a40efa758ea40f940b9ee6a68c58f3743c77fe7fac3395c4d99
mkdir -p ../build
host=../build/chamhost

# The wires first. A transfer of Linux that waits for the clock line cannot be stopped.
clean() {
  sudo pkill -f 'python3 (who|drivers|debug|sealed).py'; sleep 1
  sudo pkill -x chamhost; sleep .3
  printf 'ctrl 1\nmap fffff\ntie 0\n' | timeout 5 "$host" > /dev/null
  sudo pkill -f chameleon-lines; sleep .5
  while sudo dtoverlay -l | grep -q chameleon; do sudo dtoverlay -r || break; done
}
[ "${1:-}" != clean ] || { clean; exit; }

set -e
for tool in openFPGALoader gpiodetect pinctrl gcc xz; do
  command -v $tool > /dev/null || { echo "$tool is missing" >&2; exit 1; }
done
command -v gdb-multiarch > /dev/null || sudo apt-get install -y -qq gdb-multiarch > /dev/null
xz -dc ../chameleon.bit.xz > ../build/chameleon.bit
echo "$SHA  ../build/chameleon.bit" | sha256sum -c --quiet
gcc -O2 -o "$host" ../host.c
echo "Loading the chip into the FPGA"
bash load.sh ../build/chameleon.bit

out=$(mktemp)
trap 'clean; rm -f "$out"' EXIT
set +e
echo "The self-test for the fabricated chip"
python3 selftest.py | tail -1 | tee -a "$out"
echo "Nine drivers of Linux"
sudo python3 drivers.py 2> /dev/null | grep '^{' | tee -a "$out"
echo "GDB on a live bus"
sudo timeout 90 python3 debug.py i2c history serial 2> /dev/null | grep '^{' | tee -a "$out"
echo "GDB from the wire to a process of Linux"
sudo timeout 90 python3 who.py thermostat 2> /dev/null < /dev/null | sed -n '/^--- GDB/,$p' | tee -a "$out"
echo "$(grep -c '"result": "pass"\|SELF-TEST PASS' "$out") of 14 passed"
