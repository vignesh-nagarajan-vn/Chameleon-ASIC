#!/usr/bin/env bash
# The routes (DEF) and the netlist of the frozen layout, packed into DIR. Needs gh, GH_TOKEN and
# GITHUB_REPOSITORY, and a network that reaches GitHub's artifacts.
#   scripts/livedie/fetch.sh DIR
set -euo pipefail
dir=$1; mkdir -p "$dir"
pdk=$(bash scripts/frozen_netlist.sh)
top=tt_um_vignesh_nagarajan_vn_chameleon
final=logs/runs/wokwi/final
ls -la $final $final/def $final/nl $final/lef 2> /dev/null || true
xz -T0 -9 -c $final/def/$top.def > "$dir/layout.def.xz"
xz -T0 -9 -c out/gate_level_netlist.v > "$dir/netlist.v.xz"
{ cat out/source.txt; (cd $final/def && sha256sum $top.def); echo "pdk $pdk"; } > "$dir/source.txt"
cat "$dir/source.txt"; ls -la "$dir"
