#!/usr/bin/env bash
# Puts the parts of a run (parts/*.json) into one file FILE on the branch slow-wires-data, next to what is there.
set -euo pipefail
url="https://x-access-token:$GH_TOKEN@github.com/$GITHUB_REPOSITORY"
mkdir -p out
git clone -q --depth 1 -b slow-wires-data "$url" out 2>/dev/null || git init -q -b slow-wires-data out
cat parts/*.json > "out/$1"
echo "run $GITHUB_RUN_ID, commit $GITHUB_SHA" > "out/$1.txt"
cd out
git config user.name 'Vignesh Nagarajan'
git config user.email nrvignesh08@gmail.com
git add .
git commit -q -m "Results of $1" || exit 0
git push -q "$url" slow-wires-data
