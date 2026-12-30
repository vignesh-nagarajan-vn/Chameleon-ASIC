#!/bin/bash
# On the Raspberry Pi of a borrowed Arty (fpga/arty/README.md):
#   bash all.sh look            who is here, which tools and network ports there are. Changes nothing
#   bash all.sh load [207]      the chip into the memory of the FPGA; 207 is the second bitstream
#   bash all.sh mdio            programs/mdio/mdio_sta.cham and the real PHY
#   bash all.sh ping [WORD]     a rehearsal: 170 pings, with the controls
#   bash all.sh count           the run that counts, once per board, after its rules are public
#   bash all.sh clean           stop what is left of a run and give the network adapter back
# IFACE=name chooses the adapter, if there is more than one on USB. Results land in ~/arty-results.
set -eu
cd "$(dirname "${BASH_SOURCE[0]}")"
case "$(uname -m)" in aarch64) kind=aarch64 ;; *) kind=armhf ;; esac
[ "$(getconf LONG_BIT)" = 64 ] || kind=armhf
export ARTYHOST="$PWD/artyhost-$kind"
results=~/arty-results; mkdir -p "$results"

adapter() {   # the USB network ports that adapter.py is willing to touch
  python3 - <<'P'
import os
from adapter import refuse
for name in sorted(os.listdir('/sys/class/net')):
    why = refuse(name)
    print(name, 'ours' if why is None else 'NOT ours: ' + why)
P
}
iface() {
  local all; all=$(adapter | awk '$2 == "ours" {print $1}')
  [ -z "${IFACE:-}" ] || all=$IFACE
  [ "$(wc -w <<< "$all")" = 1 ] || { echo "set IFACE, found: ${all:-none}" >&2; exit 1; }
  echo "$all"
}
run() { sudo ARTYHOST="$ARTYHOST" python3 "$@"; }

case "${1:-}" in
  look)
    hostname; uptime; who; ls -la ~ ~/Uploads 2> /dev/null || true
    pgrep -a 'openFPGALoader|openocd|artyhost|screen|python3' || true
    lsusb || true; ip -brief link; ip route; adapter
    for tool in openFPGALoader xz ping tcpdump ethtool; do command -v $tool || echo "$tool is MISSING"; done ;;
  load)
    file=../chameleon${2:+-$2}.bit.xz
    (cd .. && grep " ${file#../}\$" SHA256SUMS | sha256sum -c --quiet)
    bash load.sh "$file"
    printf 'id\n' | sudo "$ARTYHOST" ;;
  mdio) run mdio.py "$(iface)" --out "$results/mdio.jsonl" ;;
  ping) run ping.py "$(iface)" --seed "${2:-rehearsal}" --capture "$results/rehearsal.pcap" --out "$results/rehearsal.jsonl" ;;
  count) [ ! -e "$results/count.jsonl" ] || { echo "it ran here already" >&2; exit 1; }
    run ping.py "$(iface)" --seed 20270118 --sizes 500 --scale 1 --capture "$results/count.pcap" --out "$results/count.jsonl" ;;
  clean) sudo pkill artyhost || true; sudo ip netns del chameleon 2> /dev/null || true; ip -brief link ;;
  *) sed -n '2,9s/^# \?//p' all.sh ;;
esac
