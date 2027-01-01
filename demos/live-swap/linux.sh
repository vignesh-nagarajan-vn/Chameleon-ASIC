#!/usr/bin/env bash
# Linux talks to a sensor through the chip, and the engine gets another program again and again.
#
#   bash demos/live-swap/linux.sh [LOOPS]       one temperature read and one limit written in each loop
#
# SWAPS (1000) is how often the program changes.
set -euo pipefail
export DEMO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)" KINDS=1
exec bash "$DEMO/../live-repair/linux.sh" "${1:-900}" "${@:2}"
