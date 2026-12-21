#!/usr/bin/env bash
# Run the unmodified H1 bench on the tagged submission or a matching local build.
# See docs/usb-gate-checks.md for artifact paths and example commands.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
root=$PWD
mode=${1:-gl}
group=${2:-short}
artifact=$root/runs/usb-freeze
helpers=${USB_SDF_TOOLS:-$root/scripts}
if [[ $helpers != /* ]]; then helpers=$root/$helpers; fi
jobs=${USB_JOBS:-1}
if [[ ! $jobs =~ ^[1-9][0-9]*$ ]]; then
  echo "USB_JOBS must be a positive integer" >&2
  exit 2
fi
design=tt_um_vignesh_nagarajan_vn_chameleon
revision=${USB_REVISION:-freeze}
case $revision in
  freeze)
    final=$root/runs/usb-gds-logs/runs/wokwi/final
    nl=$artifact/tt_submission/$design.v
    rtl=$artifact/src
    grep -q a690066ad607c8ac69ffcc8ba19299d99a861d6f "$artifact/tt_submission/commit_id.json"
    ;;
  branch)
    final=${BUILD:-$HOME/build/chameleon}/runs/wokwi/final
    nl=$final/nl/$design.nl.v
    rtl=$root/src
    cmp "$rtl/chameleon.v" "${BUILD:-$HOME/build/chameleon}/src/chameleon.v"
    ;;
  *) echo "Choose USB_REVISION=freeze or branch" >&2; exit 2 ;;
esac
host=(chip_receives_host_setup chip_rejects_bad_host_crc host_receives_chip_data
      shared_pair_both_ways host_rejects_glitched_chip_packet host_times_out_on_a_silent_bus)
crc=chip_refuses_bad_crc_and_repeats_a_lost_reply
nak=chip_naks_and_stalls
case $group in
  short) tests=("${host[@]}" "$crc" "$nak") ;;
  host) tests=("${host[@]}") ;;
  nak) tests=("$nak") ;;
  crc) tests=("$crc") ;;
  enum) tests=(chip_enumerates_as_keyboard) ;;
  *)
    if [[ " ${host[*]} " != *" $group "* || ! $group =~ ^[a-z_]+$ ]]; then
      echo "Choose short, host, nak, crc, enum or a host test name" >&2
      exit 2
    fi
    tests=("$group") ;;
esac

mkdir -p "$root/runs/gl-usb"
work=$(mktemp -d "$root/runs/gl-usb/$revision-$mode-$group.XXXXXXXX")
echo "Log and results: $work"
sha256sum "$nl" "$rtl/chameleon.v" | tee "$work/inputs.txt"

# Keep test imports and relative firmware paths intact in a scratch tree.
export PYTHONDONTWRITEBYTECODE=1
mkdir -p "$work/demos/usb/sim"
ln -s "$root"/{test,tools,programs} "$work/"
ln -s "$root"/demos/usb/{firmware,usbsim} "$work/demos/usb/"
cp demos/usb/sim/{*.py,Makefile} "$work/demos/usb/sim/"
cd "$work/demos/usb/sim"
sources=("$root"/test/sram_model/RM_IHPSG13_1P_{1024x32_c2,core_behavioral}_bm_bist.v)
case $mode in
  rtl) export GATES=no; sources+=("$rtl"/{chameleon,sram_bb}.v) ;;
  gl|sdf)
    cell=${PDK#ihp-}
    lib=$PDK_ROOT/$PDK/libs.ref
    sources+=("$lib/${cell}_io/verilog/${cell}_io.v"
              "$lib/${cell}_stdcell/verilog/${cell}_udp.v")
    stdcell=$lib/${cell}_stdcell/verilog/${cell}_stdcell.v
    export GATES=yes COMPILE_ARGS=-DGL_TEST
    if [[ $mode == sdf ]]; then
      if [[ ! -f $helpers/sdf_prepare.py || ! -f $helpers/sdf_run.py ]]; then
        echo "Set USB_SDF_TOOLS to the SDF scripts directory. See docs/usb-gate-checks.md." >&2
        exit 2
      fi
      corner=nom_slow_1p08V_125C
      sdf=$final/sdf/$corner/${design}__${corner}.sdf
      cmp "$nl" "$final/nl/$design.nl.v"
      sha256sum "$sdf" | tee -a "$work/inputs.txt"
      cp "$root/test/tb.v" .
      python "$helpers/sdf_prepare.py" "$nl" "$sdf" "$stdcell" cells.v | tee "$work/delays.log"
      sources+=("$PWD/cells.v" "$PWD/gate_level_netlist.v" "$PWD/tb.v")
      export COMPILE_ARGS="-DGL_TEST -gspecify"
    else
      sources+=("$stdcell" "$nl")
    fi
    ;;
  *) echo "Choose rtl, gl or sdf" >&2; exit 2 ;;
esac
if [[ $mode != sdf ]]; then sources+=("$root/test/tb.v"); fi
# Use the Makefile's flags plus cocotb's timescale file. Suppress dumpvars.
args=(SIM=icarus WAVES=0 "SIM_BUILD=$work/build" "VERILOG_SOURCES=${sources[*]}")
binary=$work/build/sim.vvp
make -s "${args[@]}" "$binary"
if [[ $mode == sdf ]]; then
  mkdir -p sim_build
  ln -s "$work/build" sim_build/gl
  PYTHONPATH="$helpers" python -c 'from sdf_run import check_delays; check_delays()' | tee -a "$work/delays.log"
fi

# Each worker reads the same compiled binary and writes a separate log and XML.
simulate() {
  local out=$1 status=0 filter
  shift
  filter=$(IFS='|'; printf '%s' "$*")
  mkdir -p "$out"
  { time make -s -o "$binary" "${args[@]}" "COCOTB_TEST_FILTER='$filter'" \
      "COCOTB_RESULTS_FILE=$out/results.xml" "$out/results.xml"; } >"$out/sim.log" 2>&1 || status=$?
  tail -25 "$out/sim.log"
  if ((status)); then return "$status"; fi
  if grep -iE 'timing violation|SDF ERROR|SDF WARNING' "$out/sim.log"; then return 1; fi
  python - "$out/results.xml" "$@" <<'PY'
import sys
import xml.etree.ElementTree as ET

cases = ET.parse(sys.argv[1]).findall(".//testcase")
names = sorted(c.get("name") for c in cases)
bad = any(c.find(tag) is not None for c in cases for tag in ("skipped", "error", "failure"))
if bad or names != sorted(sys.argv[2:]):
    sys.exit(f"Expected {sys.argv[2:]} to pass, see {sys.argv[1]}")
PY
}

if ((jobs == 1)); then
  simulate "$work" "${tests[@]}"
else
  failed=0
  active=0
  for name in "${tests[@]}"; do
    if ((active == jobs)); then
      wait -n || failed=1
      active=$((active - 1))
    fi
    simulate "$work/$name" "$name" &
    active=$((active + 1))
  done
  while ((active)); do
    wait -n || failed=1
    active=$((active - 1))
  done
  exit "$failed"
fi
