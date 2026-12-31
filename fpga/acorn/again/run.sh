#!/bin/bash
# The run of README.md, on the Raspberry Pi of the card. Each part keeps its output in ~/again.
#   bash fpga/acorn/again/run.sh       about half an hour. Started again, it goes on with C where it stopped
cd "$(dirname "${BASH_SOURCE[0]}")/../pi" || exit 1
out=~/again; mkdir -p "$out"
trap 'bash all.sh clean' EXIT
date -u +%FT%TZ >> "$out/times.txt"
if [ ! -s "$out/a.txt" ]; then
  timeout 900 bash all.sh > "$out/a.txt" 2> "$out/a.err" < /dev/null
fi
if [ ! -s "$out/b.jsonl" ]; then
  for n in 1 2 3 4 5 6 7 8 9 10; do
    sudo SEED=again$n timeout 90 python3 debug.py i2c history 2>> "$out/b.err" < /dev/null
    sudo SEED=again$n timeout 90 python3 drivers.py humidity 2>> "$out/b.err" < /dev/null
  done | tee -a "$out/b.log" | grep --line-buffered '^{' >> "$out/b.jsonl"
  bash all.sh clean
fi
left=$(for s in $(seq 401 600); do grep -qs "\"seed\": $s," "$out/c.jsonl" || echo $s; done)
if [ -n "$left" ]; then
  sudo python3 who.py $left 2>> "$out/c.err" < /dev/null | tee -a "$out/c.log" | grep --line-buffered '^{' >> "$out/c.jsonl"
fi
date -u +%FT%TZ >> "$out/times.txt"
echo done >> "$out/times.txt"
