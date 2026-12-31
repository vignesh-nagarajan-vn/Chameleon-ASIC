#!/bin/bash
# The second run of part C (README.md), on the Raspberry Pi of the card, with the chip loaded.
# It keeps its output in ~/keep. Started again, it goes on where it stopped. About 20 minutes.
cd "$(dirname "${BASH_SOURCE[0]}")/../pi" || exit 1
out=~/keep; mkdir -p "$out"
trap 'bash all.sh clean' EXIT
date -u +%FT%TZ >> "$out/times.txt"
left=$(for s in $(seq 601 800); do grep -qs "\"seed\": $s," "$out/c.jsonl" || echo $s; done)
[ -z "$left" ] || sudo KEEP=1 python3 who.py $left 2>> "$out/c.err" < /dev/null | tee -a "$out/c.log" | grep --line-buffered '^{' >> "$out/c.jsonl"
date -u +%FT%TZ >> "$out/times.txt"
echo done >> "$out/times.txt"
