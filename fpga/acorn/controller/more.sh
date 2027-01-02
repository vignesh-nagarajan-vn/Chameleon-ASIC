#!/bin/bash
# The runs of more.md on the Raspberry Pi 5 of a borrowed card, one plan at a time:
#   SEEDS=4001-4200 bash fpga/acorn/controller/more.sh short        the result is in ~/controller-short
#   bash fpga/acorn/controller/run.sh clean                         let go of the wires and give everything back
set -u
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd); cd "$here" || exit 1
plan=$1; out=$HOME/controller-$plan${NAME:+-$NAME}; build=$here/../build; mkdir -p "$build" "$out"
command -v gdb-multiarch > /dev/null || { sudo apt-get update -qq; sudo apt-get install -y -qq gdb-multiarch > /dev/null; }
sudo OTHERS="${OTHERS:-}" python3 run.py look "$out" < /dev/null || exit 1
sha=$(sed -n 's/^SHA=//p' ../pi/all.sh)
xz -dc ../chameleon.bit.xz > "$build/chameleon.bit" && echo "$sha  $build/chameleon.bit" | sha256sum -c --quiet || exit 1
gcc -O2 -o "$build/chamhost" ../host.c || exit 1
bash ../pi/load.sh "$build/chameleon.bit" > "$out/load.txt" 2>&1 || { tail -1 "$out/load.txt"; exit 1; }
case $plan in tools | python) bash others.sh || exit 1 ;; esac
trap 'sudo python3 run.py clean < /dev/null' EXIT
trap 'exit 1' INT TERM HUP
git -C "$here" rev-parse HEAD > "$out/commit.txt"
sudo OTHERS="${OTHERS:-}" SEEDS="${SEEDS:-}" SECONDS_LONG="${SECONDS_LONG:-10800}" HOW_MANY="${HOW_MANY:-}" python3 more.py "$plan" "$out" < /dev/null 2>&1 | tee -a "$out/log.txt"
exit "${PIPESTATUS[0]}"
