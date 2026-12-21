#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
root=$PWD
top=tt_um_vignesh_nagarajan_vn_chameleon
final="${BUILD:-$HOME/build/chameleon}/runs/wokwi/final"
pdk="${PDK:-ihp-sg13cmos5l}"
cell=${pdk#ihp-}
lib="$PDK_ROOT/$pdk/libs.ref/${cell}_stdcell/lib/${cell}_stdcell_typ_1p20V_25C.lib"
mkdir -p "$HOME/.cache/chameleon"
work=$(mktemp -d "$HOME/.cache/chameleon/eqy.XXXXXXXX")
echo "EQY work directory $work"
cd "$work"
ln -s "$root/src" .
ln -s "$lib" cells.lib
# Remove unconnected physical cells. Retain all timing and clock buffers.
sed -E "/^ ${cell}_(antennanp|decap|fill|tap)[_0-9]* .*;$/d" "$final/nl/$top.nl.v" > routed.v
meta=("$final"/../*-yosys-synthesis/"$top.nl.v.json")
if [[ ${#meta[@]} -ne 1 || ! -f ${meta[0]} ]]; then
    echo "Need the matching Yosys synthesis JSON from $final/.." >&2
    exit 1
fi
for side in gold gate; do
    if [[ $side == gold ]]; then
        read_cmd="read_verilog src/chameleon.v"
    else
        read_cmd="read_liberty -ignore_miss_func -ignore_miss_dir cells.lib; read_verilog routed.v"
    fi
    yosys -ql "$side.log" -p "
        read_verilog src/sram_bb.v
        $read_cmd
        hierarchy -check -top $top
        proc; flatten; opt
        expose -evert t:RM_IHPSG13_1P_1024x32_c2_bm_bist
        opt; techmap; opt; dffunmap; opt_clean
        check -assert
        write_json $side.json
    "
done

# Simplify Boolean equations before final merging. Plain opt_merge misses
# registers with equivalent but structurally different inputs.
mv gold.json rtl.json
yosys -ql simplify.log -p 'read_json rtl.json; abc; opt_merge; opt_dff -nodffe; opt_clean; check -assert; write_json gold.json'
python "$root/eqy/state.py" "${meta[0]}"
status=0
eqy -k -j "${EQY_JOBS:-1}" -d prove "$root/eqy/chip.eqy" >eqy.log 2>&1 || status=$?
tail -10 eqy.log
[[ -s prove/partition.list ]] || exit 1
while read -r _ partition _; do
    result=$(cat "prove/strategies/$partition/proof/status" 2>/dev/null || echo MISSING)
    printf '%s\t%s\n' "$partition" "$result"
    [[ "$result" == PASS ]] || status=1
done <prove/partition.list >partitions.tsv
cat partitions.tsv
exit "$status"
