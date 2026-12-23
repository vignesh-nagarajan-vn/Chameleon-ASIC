#!/usr/bin/env bash
# run.sh with the unpacked Ubuntu packages on the owner's WSL installation.
export RUN="$(cd "$(dirname "$0")" && pwd)/run.sh"
exec bash "$(dirname "$0")/../breakpoints/run-local.sh" "$@"
