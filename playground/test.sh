#!/usr/bin/env bash
# Every check of the playground, after playground/build.sh. The checks do not
# depend on each other, so JOBS of them (4) run at the same time. Each writes a
# log to playground/.build, and the logs are printed in order.
set -euo pipefail
cd "$(dirname "$0")/.."
if ! command -v node >/dev/null && [[ -x "$HOME/asic/g5/bin/node" ]]; then
  export PATH="$HOME/asic/g5/bin:$PATH"
fi
export PYTHONPATH=tools:playground

fuzz() {
  playground/.build/fuzz 1 500 > playground/.build/fuzz.mjs
  node playground/.build/fuzz.mjs
}
chip() { python3 playground/test_chip.py playground/.build/replay; }
trace() { python3 playground/test_trace.py; }
examples() { python3 playground/test_examples.py; }
hero() { node playground/test_hero.mjs; }
opening() { node playground/test_code.mjs; node scripts/video/minute.cjs check; }
assembler() { python3 playground/test_asm.py; }
editor() { python3 playground/test_try.py; }
replays() { python3 playground/test_replays.py; }
exam() { python3 playground/asm_exam.py playground/dist/asm.mjs; }
invent() { python3 playground/test_invent.py; }
translate() { python3 playground/test_translate.py; }
devices() { node playground/test_devices.mjs; }
die() { node playground/test_die.mjs; }
# The finished site, from the files that build.sh made: links, title case, search, frame, notes.
site() {
  python3 playground/site.py playground/.build/site
  python3 playground/test_site.py playground/.build/site
}
# The virtual board. The workflow `virtual board` has the long checks and the page in a browser.
board() {
  if [ -d playground/dist/board ]; then node board/test_chip.mjs playground/dist/board 1
  else echo "skipped: the site was built without the virtual board"; fi
}

names=(fuzz chip trace examples opening hero assembler editor replays exam invent translate devices die site board)
pids=()
for name in "${names[@]}"; do
  while (( $(jobs -rp | wc -l) >= ${JOBS:-4} )); do sleep .2; done
  bash -euo pipefail -c "$(declare -f "$name"); $name" > "playground/.build/test_$name.log" 2>&1 &
  pids+=($!)
done
failed=()
for k in "${!names[@]}"; do
  wait "${pids[$k]}" || failed+=("${names[$k]}")
  echo "== ${names[$k]}"
  cat "playground/.build/test_${names[$k]}.log"
done
if (( ${#failed[@]} )); then echo "FAILED: ${failed[*]}"; exit 1; fi
