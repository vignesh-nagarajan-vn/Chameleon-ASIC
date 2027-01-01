#!/usr/bin/env bash
# Builds the board of this demo into build/: the one of demos/real-bugs, with one more
# device, and Zephyr's I2C driver below the programs. Nothing of the other demos changes.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
B="${B:-$HERE/build}"
BUGS="$HERE/../real-bugs"
mkdir -p "$B"
# The Zephyr checkout, Hazard3 and its list of files come from there, with one small program
[ -d "$BUGS/build/zephyr-src/drivers" ] && [ -x "$BUGS/build/obj/Vw2c_top" ] || CASES=pcf8563 bash "$BUGS/build.sh"
if [ ! -x "$B/obj/Vw2c_top" ] || [ "$BUGS/devices.h" -nt "$B/obj/Vw2c_top" ] || [ "$HERE/build.sh" -nt "$B/obj/Vw2c_top" ]; then
  echo "build: the board with the device of the random programs"
  # 256 registers at 0x50. Register n starts with 37 n + 11, as in random/host.c
  python3 - "$BUGS/devices.h" "$B/devices.h" <<'PY'
import sys
text = open(sys.argv[1]).read()
mark = 'static const std::map<std::string, Entry> TABLE = {\n'
assert text.count(mark) == 1
start = ', '.join('{%d, %d}' % (n, (37 * n + 11) & 255) for n in range(256))
text = text.replace(mark, mark + '  {"author", {0x50, {%s}, {}}},\n  {"yours", yours()},\n' % start)
# The device of ../your-driver: its address and its registers come from the environment
text = text.replace(mark, '''static Entry yours() {
  const char *said = getenv("YOURS");             // ADDRESS, then REGISTER=VALUE, all in hexadecimal
  Entry e{0x50, {}, {}, {}};
  std::istringstream words(said ? said : "50");
  std::string word;
  words >> word;
  e.address = std::stoi(word, nullptr, 16);
  while (words >> word) e.start[std::stoi(word, nullptr, 16)] = std::stoi(word.substr(word.find('=') + 1), nullptr, 16);
  return e;
}

''' + mark)
text = '#include <cstdlib>\n#include <sstream>\n' + text
open(sys.argv[2], 'w').write(text.replace('"../wrong-bytes/models.h"', '"models.h"'))
PY
  ROOT="$HERE/../.." H2="$HERE/../jtag-gdb" W2C="$HERE/../wire-to-code" HZ="${HAZARD3:-$BUGS/build/hazard3}" D="$HZ/hdl/debug"
  verilator --cc --exe --build -j "$(nproc)" -O3 --x-assign fast --x-initial fast \
    -Wno-fatal -Wno-lint -Wno-style -Wno-TIMESCALEMOD -Wno-MULTIDRIVEN \
    --top-module w2c_top -Mdir "$B/obj" -I"$HZ/hdl" -CFLAGS "-O3 -I$B -I$HERE/../wrong-bytes -I$H2" "$BUGS/build/open.vlt" \
    "$ROOT/src/chameleon.v" "$H2/rtl/sram_macro.v" "$W2C/rtl/ahb_ram.v" "$BUGS/build/hazard3_soc.v" \
    "$W2C/rtl/w2c_top.v" $(sed -n "s|^file |$HZ/hdl/|p" "$HZ/hdl/hazard3.f") \
    "$D/dm/hazard3_dm.v" "$D/dtm/hazard3_jtag_dtm.v" "$D/dtm/hazard3_jtag_dtm_core.v" \
    "$D/cdc/hazard3_apb_async_bridge.v" "$D/cdc/hazard3_reset_sync.v" "$D/cdc/hazard3_sync_1bit.v" \
    "$BUGS/build/harness.cpp" > "$B/verilator.log" 2>&1 || { tail -n 40 "$B/verilator.log"; exit 1; }
fi
