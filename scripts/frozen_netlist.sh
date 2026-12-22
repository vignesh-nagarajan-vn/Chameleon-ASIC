#!/usr/bin/env bash
# Fetches the routed netlist of the frozen commit into out/ (CI only).
#
#   scripts/frozen_netlist.sh        # needs gh, GH_TOKEN, GITHUB_REPOSITORY
#
# The netlist comes from a gds run on the commit tagged rtl-freeze-2 whose
# gds and precheck jobs passed. The gate-level job of that run may still be
# going: the workflows that call this script run those tests themselves.
# Stops if hw/ or src/ differ from the tag. Prints the PDK version last.
set -euo pipefail
git diff --exit-code --stat rtl-freeze-2 -- hw src >&2
frozen=$(git rev-parse 'rtl-freeze-2^{commit}')
api=repos/$GITHUB_REPOSITORY/actions
run=
for r in $(gh api "$api/workflows/gds.yaml/runs?head_sha=$frozen" --jq '.workflow_runs[].id'); do
    good=$(gh api "$api/runs/$r/jobs" --jq \
        '[.jobs[] | select((.name == "gds" or .name == "precheck") and .conclusion == "success")] | length')
    if [ "$good" = 2 ]; then run=$r; break; fi
done
test -n "$run" || { echo "no gds run with a passing precheck on $frozen" >&2; exit 1; }
gh run download "$run" -R "$GITHUB_REPOSITORY" -n GDS_logs -D logs >&2
gh run download "$run" -R "$GITHUB_REPOSITORY" -n tt_submission -D sub >&2
cmp src/chameleon.v sub/src/chameleon.v >&2
mkdir -p out
cp logs/runs/wokwi/final/nl/tt_um_vignesh_nagarajan_vn_chameleon.nl.v out/gate_level_netlist.v
{ echo "gds run $run"; sha256sum out/gate_level_netlist.v; } > out/source.txt
cat out/source.txt >&2
python3 -c "import json; print(json.load(open('sub/tt_submission/pdk.json'))['PDK_VERSION'])"
