#!/usr/bin/env bash
# Linux pings the chip. One command, no root on most systems: the network
# device lives in a private network namespace.
#
#   demos/ping/run.sh
#
# Needs: verilator, a C++ compiler, python3, ping (iputils) and ip (iproute2).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$HERE/../.."
B="$HERE/build"
TOP=tt_um_vignesh_nagarajan_vn_chameleon

if [ "${1:-}" != inside ]; then
  mkdir -p "$B"
  if [ ! -x "$B/obj/V$TOP" ] || [ -n "$(find "$HERE/harness.cpp" "$ROOT/src/chameleon.v" -newer "$B/obj/V$TOP")" ]; then
    echo "build: verilating the chip"
    verilator --cc --exe --build -j "$(nproc)" -O3 --x-assign fast --x-initial fast \
      -Wno-fatal -Wno-lint -Wno-style -Wno-TIMESCALEMOD -Wno-MULTIDRIVEN \
      --top-module $TOP -Mdir "$B/obj" -CFLAGS "-O2" \
      "$ROOT/src/chameleon.v" "$ROOT/demos/jtag-gdb/rtl/sram_macro.v" "$HERE/harness.cpp" \
      > "$B/verilator.log" 2>&1 || { tail -40 "$B/verilator.log"; exit 1; }
  fi
  python3 "$HERE/mkload.py" > "$B/ping.load"
  # Some systems allow the namespace but no device in it, so try one.
  if unshare -rn ip tuntap add probe mode tap 2>/dev/null; then
    exec unshare -rn bash "$0" inside
  fi
  exec sudo unshare -n bash "$0" inside
fi

"$B/obj/V$TOP" "$B/ping.load" cham0 "$B/ping.pcap" > "$B/harness.log" 2>&1 &
harness=$!
trap 'kill $harness 2>/dev/null || true' EXIT
for _ in $(seq 100); do grep -q 'wired' "$B/harness.log" && break; sleep 0.1; done
ip addr add 192.168.0.1/24 dev cham0
ip link set cham0 up
# As root, ping takes a raw socket and counts an answer whose ICMP checksum is wrong. With this it
# takes a ping socket, and the kernel checks the sum first.
echo '0 0' > /proc/sys/net/ipv4/ping_group_range
fail() { cat "$B/harness.log"; echo "run.sh: FAIL, $1"; exit 1; }

echo '$ uname -sr';  uname -sr
echo '$ ping -c 5 192.168.0.2'
ping -c 5 -i 0.3 192.168.0.2 || fail 'no answer'
echo '$ ip neigh'
ip neigh show 192.168.0.2 | tee "$B/neigh.txt"
grep -q 'lladdr 02:00:00:43:48:4d' "$B/neigh.txt" || fail 'wrong MAC address'
echo '$ ping -c 3 -s 1472 -M do 192.168.0.2      # the largest frame'
ping -c 3 -i 0.5 -s 1472 -M do 192.168.0.2 || fail 'no answer to 1472 bytes'
echo '$ ping -f -c 500 -s 100 192.168.0.2        # one after the other'
ping -q -f -c 500 -s 100 192.168.0.2 | tee "$B/flood.txt"
grep -q '500 received, 0% packet loss' "$B/flood.txt" || fail 'lost packets'
echo '$ ping -c 2 192.168.0.3                    # nobody is there'
if ping -q -c 2 -W 1 192.168.0.3; then fail 'the chip answered for another address'; fi

kill $harness
wait $harness || fail 'harness'
trap - EXIT
cat "$B/harness.log"
grep -q ' 0 bad,' "$B/harness.log" && grep -q '^chip: bad_fcs 0$' "$B/harness.log" || fail 'bad frames'
echo "run.sh: PASS"
