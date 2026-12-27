#!/usr/bin/env bash
# Builds the chip of the virtual board from hw/src into board/build/chip.mjs.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d "${TMPDIR:-/tmp}/chameleon-board.XXXXXXXX")
trap 'rm -rf -- "${work:?}"' EXIT
cp hw/dune-project playground/js_backend.ml board/to_js.ml board/dune "$work/"
cp -R hw/src "$work/src"
(cd "$work" && unset DUNE_BUILD_DIR && dune build --profile release ./to_js.exe)
mkdir -p board/build
"$work/_build/default/to_js.exe" > "$work/chip.mjs"
mv "$work/chip.mjs" board/build/chip.mjs
