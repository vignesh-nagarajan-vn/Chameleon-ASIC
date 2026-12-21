#!/usr/bin/env bash
# G5 spike (H3): build bench.ml natively and with js_of_ocaml against a copy
# of hw/src (never edited), then run both. Usage: bash build.sh [clocks]
set -euo pipefail
source ~/asic/env.sh
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$HERE/../../.."
W="$HOME/g5work/h3"
rm -rf "$W"; mkdir -p "$W"
cp -r "$ROOT/hw/src" "$W/hw_src"
cp -r "$HERE/bench" "$W/bench"
echo '(lang dune 3.17)' > "$W/dune-project"
cd "$W"
export PATH="$PATH:$HOME/asic/g5/bin"
export DUNE_BUILD_DIR="$W/_build"
time dune build ./bench/bench.exe ./bench/bench.bc.js ./bench/bench.bc.wasm.js 2>&1 | tail -20
ls -la _build/default/bench/bench.bc.js
N="${1:-200000}"
echo "native:"; ./_build/default/bench/bench.exe "$N"
echo "node:";   "$HOME/asic/g5/bin/node" --version; "$HOME/asic/g5/bin/node" _build/default/bench/bench.bc.js "$((N / 10))"
echo "node (wasm_of_ocaml):"; "$HOME/asic/g5/bin/node" _build/default/bench/bench.bc.wasm.js "$((N / 2))"
