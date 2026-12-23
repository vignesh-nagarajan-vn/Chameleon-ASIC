#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if ! command -v node >/dev/null && [[ -x "$HOME/asic/g5/bin/node" ]]; then
  export PATH="$HOME/asic/g5/bin:$PATH"
fi
PYTHONPATH=tools python3 playground/test_trace.py
PYTHONPATH=tools:playground python3 playground/test_examples.py
node playground/test_hero.mjs
