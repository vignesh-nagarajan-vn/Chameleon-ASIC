#!/bin/bash
# The kit of RUN.md, on the Raspberry Pi 5 of a borrowed card, with the other files of this repository:
#   bash fpga/acorn/controller/run.sh          everything, about an hour. Started again, it goes on with the exam where it stopped
#   bash fpga/acorn/controller/run.sh look     only look at the Pi. Nothing changes
#   bash fpga/acorn/controller/run.sh clean    let go of the wires and give everything back
# The result is in ~/controller, also if it stops early. Nothing is written to the flash memory of the card.
set -u
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd); cd "$here" || exit 1
out=$HOME/controller; build=$here/../build; mkdir -p "$build" "$out"
run() { sudo OTHERS="${OTHERS:-}" python3 "$here/run.py" "$@" < /dev/null; }
failed() { run failed "$out" "$1" "$2"; exit 1; }

case "${1:-}" in
  clean) run clean; exit ;;
  look) run look "$out"; exit ;;
esac
# gdb-multiarch is the only thing that may be missing. Everything else is on the image of these Pis
command -v gdb-multiarch > /dev/null || { sudo apt-get update -qq; sudo apt-get install -y -qq gdb-multiarch > /dev/null; }
run look "$out" || exit 1

sha=$(sed -n 's/^SHA=//p' ../pi/all.sh)
xz -dc ../chameleon.bit.xz > "$build/chameleon.bit" && echo "$sha  $build/chameleon.bit" | sha256sum -c --quiet || failed load "the bitstream is not the one of all.sh"
gcc -O2 -o "$build/chamhost" ../host.c || failed load "gcc cannot build host.c"
bash ../pi/load.sh "$build/chameleon.bit" > "$out/load.txt" 2>&1 || failed load "the FPGA was not loaded: $(tail -1 "$out/load.txt")"

trap 'run clean' EXIT           # says "Nothing to give back" if run.py did it already
trap 'exit 1' INT TERM HUP
run all "$out" 2>&1 | tee -a "$out/log.txt"
exit "${PIPESTATUS[0]}"
