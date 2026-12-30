#!/usr/bin/env bash
# The chip at work, from the layout to the website and the film: make.sh DATA
# DATA keeps the inputs and the simulations, about 1 GB. With 4 cores it takes about 20 minutes.
set -euo pipefail
cd "$(dirname "$0")/../.."
data=$1
mkdir -p "$data"
if [[ ! -s $data/layout.def ]]; then
  git fetch -q origin live-die-data
  git archive FETCH_HEAD | tar -x -C "$data"
  (cd "$data" && xz -dk layout.def.xz netlist.v.xz && sed -n '3s/  .*/  layout.def/p; 2s/  .*/  netlist.v/p' source.txt | sha256sum -c)
fi
# The cells of the PDK, at the version that made the layout
pdk=https://raw.githubusercontent.com/IHP-GmbH/IHP-Open-PDK/$(sed -n 's/^pdk //p' "$data/source.txt")/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell
[[ -s $data/cells.lef ]] || curl -fsS "$pdk/lef/sg13cmos5l_stdcell.lef" -o "$data/cells.lef"
for f in sg13cmos5l_stdcell.v sg13cmos5l_udp.v; do
  [[ -s $data/$f ]] || curl -fsS "$pdk/verilog/$f" -o "$data/$f"
done
python3 scripts/livedie/make.py "$data"
scripts/livedie/site.sh "$data/site"
SITE="$data/site" node scripts/livedie/film.cjs "$data/film"
python3 scripts/livedie/flash.py "$data/film"
node playground/test_die.mjs
