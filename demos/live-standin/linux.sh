#!/usr/bin/env bash
# Linux talks to a sensor that dies and comes back, and the chip answers in its place.
#
#   bash demos/live-standin/linux.sh [LOOPS]       one temperature read and one limit written in each loop
#
# Two runs: with the stand-in, and with nothing.
set -euo pipefail
export DEMO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)" KINDS='standin nothing'
exec bash "$DEMO/../live-repair/linux.sh" "${1:-1000}" "${@:2}"
