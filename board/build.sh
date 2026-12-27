#!/usr/bin/env bash
# Builds the chip of the virtual board from hw/src into board/build/chip.mjs, and
# board/build/readers, which turns data sheets into circuits that read them (protocols.py).
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d "${TMPDIR:-/tmp}/chameleon-board.XXXXXXXX")
trap 'rm -rf -- "${work:?}"' EXIT
mkdir "$work/js" "$work/readers"
cp hw/dune-project "$work/"
cp playground/js_backend.ml "$work/js/"; cp board/to_js.ml "$work/js/"
cp playground/js_backend.ml "$work/readers/"; cp board/readers.ml "$work/readers/"
cp -R hw/src "$work/src"
cp -R judge/src "$work/judge"
printf '(executable (name to_js) (libraries chameleon_hw hardcaml))\n' > "$work/js/dune"
printf '(executable (name readers) (libraries core hardcaml judge) (preprocess (pps ppx_jane)))\n' > "$work/readers/dune"
(cd "$work" && unset DUNE_BUILD_DIR && dune build --profile release ./js/to_js.exe ./readers/readers.exe)
mkdir -p board/build
"$work/_build/default/js/to_js.exe" > "$work/chip.mjs"
mv "$work/chip.mjs" board/build/chip.mjs
install -m 755 "$work/_build/default/readers/readers.exe" board/build/readers
