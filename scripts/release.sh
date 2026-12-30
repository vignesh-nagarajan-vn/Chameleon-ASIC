#!/usr/bin/env bash
# The files of a release for Zenodo, from a tag (docs/TODO.md, step 5). It uploads nothing.
#
#   scripts/release.sh TAG VERSION [--doi DOI] [--layout FILE] [--test-run RUN]
#
# writes into .bench/release/VERSION/:
#   chameleon-VERSION-source.zip   the repository at the tag, by git archive
#   chameleon-VERSION-layout.zip   the artifact tt_submission of the tag's own gds run, as GitHub keeps it
#   chameleon-writeup.pdf          docs/writeup.md at the tag, on A4
#   SHA256SUMS.txt
#
# It stops if hw/ or src/ of the tag differ from rtl-freeze-2, or if no gds run is green for exactly the
# commit of the tag. --doi puts the DOI of the new version on the first page: Zenodo shows it before you
# publish. --layout is for a machine that cannot download artifacts: a tt_submission.zip that you got from the
# page of the run. It still has to be what GitHub recorded. --test-run takes the layout of another run, only to try this script. The folder is then called
# VERSION-TEST, and nothing in it may be published.
#
# Needs git, gh (signed in), pandoc, python3 with Pillow, and Chrome or Chromium (CHROME_BIN if it is somewhere else).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
stop() { echo "release.sh: $*" >&2; exit 1; }
usage() { sed -n '4,22s/^# \?//p' "$0"; exit 2; }

[ $# -ge 2 ] || usage
tag=$1 version=$2 doi='' test_run='' given=''
shift 2
while [ $# -gt 0 ]; do
  case "$1" in
    --doi) doi=${2:?}; shift 2 ;;
    --layout) given=${2:?}; shift 2 ;;
    --test-run) test_run=${2:?}; shift 2 ;;
    *) usage ;;
  esac
done
repo=${GITHUB_REPOSITORY:-vignesh-nagarajan-vn/Chameleon-ASIC}

commit=$(git rev-parse -q --verify "refs/tags/$tag^{commit}") || stop "there is no tag $tag here (git fetch --tags)"
git rev-parse -q --verify 'refs/tags/rtl-freeze-2^{commit}' > /dev/null || stop "the tag rtl-freeze-2 is missing (git fetch --tags)"
git diff --quiet rtl-freeze-2 "$tag" -- hw src || stop "hw/ or src/ of $tag differ from rtl-freeze-2"
theirs=$(gh api "repos/$repo/commits/$tag" --jq .sha 2> /dev/null) || stop "GitHub does not have the tag $tag"
[ "$theirs" = "$commit" ] || stop "$tag is $commit here and $theirs on GitHub"
echo "$tag is $commit. hw/ and src/ are those of rtl-freeze-2"

if [ -n "$test_run" ]; then
  run=$test_run out=.bench/release/$version-TEST
  echo "TEST: the layout comes from run $run and not from a run of $tag"
else
  runs=$(gh api "repos/$repo/actions/workflows/gds.yaml/runs?head_sha=$commit&per_page=100" \
    --jq '.workflow_runs[] | [.id, .status, .conclusion // "-"] | @tsv')
  [ -n "$runs" ] || stop "no gds run for $commit. A tag that starts with harden- starts one"
  run=$(awk '$2 == "completed" && $3 == "success" { print $1; exit }' <<< "$runs")
  [ -n "$run" ] || stop "no gds run of $commit is green: $(tr '\t\n' ' ;' <<< "$runs")"
  out=.bench/release/$version
fi
jobs=$(gh api "repos/$repo/actions/runs/$run/jobs?per_page=100" --jq '.jobs[] | [.name, .conclusion // "-"] | @tsv')
for job in gds precheck gl_test; do
  grep -qx "$job"$'\tsuccess' <<< "$jobs" || stop "the job $job of run $run is not green"
done
echo "gds, precheck and gl_test of run $run are green"

[ ! -e "$out" ] || stop "$out exists. Move it away first"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/out"
git archive --format=zip --prefix="chameleon-$version/" -o "$work/out/chameleon-$version-source.zip" "$tag"

read -r id digest <<< "$(gh api "repos/$repo/actions/runs/$run/artifacts?per_page=100" \
  --jq '.artifacts[] | select(.name == "tt_submission" and .expired == false) | [.id, .digest] | @tsv')"
[ -n "${id:-}" ] || stop "run $run has no tt_submission any more"
layout=$work/out/chameleon-$version-layout.zip
if [ -n "$given" ]; then cp "$given" "$layout"
else gh api "repos/$repo/actions/artifacts/$id/zip" > "$layout" || stop "the layout of run $run did not download. See --layout"
fi
[ "sha256:$(sha256sum "$layout" | cut -d' ' -f1)" = "$digest" ] || stop "the layout is not what GitHub recorded: $digest"
python3 - "$layout" <<'PY' || stop "the layout has no GDS, or another chameleon.v than the freeze"
import subprocess, sys, zipfile
z = zipfile.ZipFile(sys.argv[1])
frozen = subprocess.run(['git', 'show', 'rtl-freeze-2:src/chameleon.v'], stdout=subprocess.PIPE, check=True).stdout
sys.exit(not (any(n.endswith('.gds') for n in z.namelist()) and z.read('src/chameleon.v') == frozen))
PY

mkdir "$work/tag"
git archive "$tag" docs | tar x -C "$work/tag"
python3 scripts/release_pdf.py "$work/tag/docs/writeup.md" "$work/out/chameleon-writeup.pdf" \
  --version "$version" --date "$(git log -1 --format=%cs "$tag")" --blob "https://github.com/$repo/blob/$tag/docs/" ${doi:+--doi "$doi"}

(cd "$work/out" && sha256sum "chameleon-$version-source.zip" "chameleon-$version-layout.zip" chameleon-writeup.pdf > SHA256SUMS.txt)
mkdir -p "$(dirname "$out")"
mv "$work/out" "$out"
cat "$out/SHA256SUMS.txt"
echo "The files are in $out. Nothing was uploaded"
