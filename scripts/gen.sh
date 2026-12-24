#!/usr/bin/env bash
# Builds the Hardcaml project and regenerates src/chameleon.v.
# --check: fail if the committed src/chameleon.v differs from a fresh build.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

if ! command -v dune > /dev/null; then
  echo "scripts/gen.sh: dune (OCaml) is not installed. Only a change in hw/ needs it." >&2
  echo "For the checks without OCaml: CHAMELEON_NO_OCAML=1 bash scripts/check.sh" >&2
  exit 1
fi

(cd hw && dune build 2>&1)
out="$(mktemp)"
(cd hw && dune exec --no-print-directory ./bin/generate.exe) > "$out"

if [ "${1:-}" = "--check" ]; then
  if ! cmp -s "$out" src/chameleon.v; then
    echo "src/chameleon.v is stale: run scripts/gen.sh and commit the result" >&2
    diff -u src/chameleon.v "$out" | head -40 >&2 || true
    rm -f "$out"
    exit 1
  fi
  echo "src/chameleon.v is up to date"
else
  mv "$out" src/chameleon.v
  echo "wrote src/chameleon.v ($(wc -l < src/chameleon.v) lines)"
fi
rm -f "$out"
