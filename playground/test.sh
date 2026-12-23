#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if ! command -v node >/dev/null && [[ -x "$HOME/asic/g5/bin/node" ]]; then
  export PATH="$HOME/asic/g5/bin:$PATH"
fi
playground/.build/fuzz 1 500 > playground/.build/fuzz.mjs
node playground/.build/fuzz.mjs
PYTHONPATH=tools python3 playground/test_chip.py playground/.build/replay
PYTHONPATH=tools python3 playground/test_trace.py
PYTHONPATH=tools:playground python3 playground/test_examples.py
node playground/test_hero.mjs
