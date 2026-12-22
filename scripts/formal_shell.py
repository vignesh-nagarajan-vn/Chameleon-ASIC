"""The chip without its engine core, for the proof in formal/shell.

    python scripts/formal_shell.py formal/build              # needs OCaml
    python scripts/formal_shell.py formal/build SPLIT_DIR    # from a split

Writes chip_shell.v, and the split chip it comes from as split_shell.v and
split_core.v; formal/split proves that these two are src/chameleon.v.

Starts from the split chip of scripts/mutate_chip.py: the same Hardcaml
source, with the engine core as an instance. This script takes the instance
out and turns its connections into ports named c_<port>, so that a proof
sees every command the shell gives the core and is free to choose every
answer. The SRAM macro is only wired to the core, so it goes too. hw/ is not
changed.
"""
import os
import re
import shutil
import sys
import tempfile


# Tied off in the chip, or part of the core's own memory path.
SKIP = re.compile(r'clock$|clear$|lane[01]_|pmem_')


def open_core(shell):
    inst = re.search(r'\n    chameleon_engine_core\n\s+the_chameleon_engine_core\n\s+\((.*?)\);',
                     shell, re.S)
    sram = re.search(r'\n    RM_IHPSG13_1P_1024x32_c2_bm_bist\n.*?\);', shell, re.S)
    width = {m[2]: int(m[1] or 0) + 1 for m in
             re.finditer(r'\n    (?:wire|reg) (?:\[(\d+):0\] )?(_\d+);', shell)}
    ports, decls, body = [], [], []
    for name, net in re.findall(r'\.(\w+)\((\w+(?:\[\d+:\d+\])?)\)', inst[1]):
        slice_ = re.fullmatch(r'(\w+)\[(\d+):(\d+)\]', net)
        if slice_:                          # the core drives it
            n = int(slice_[2]) - int(slice_[3]) + 1
            decls.append(f'    input [{n - 1}:0] c_{name};')
            body.append(f'    assign {net} = c_{name};')
        elif SKIP.match(name):
            continue
        else:                               # the shell drives it
            decls.append(f'    output [{width[net] - 1}:0] c_{name};')
            body.append(f'    assign c_{name} = {net};')
        ports.append(f'    c_{name},')
    out = shell.replace(sram[0], '').replace(inst[0], '\n' + '\n'.join(body))
    head = 'module tt_um_vignesh_nagarajan_vn_chameleon ('
    assert out.count(head) == 1
    out = out.replace(head, 'module chip_shell (\n' + '\n'.join(ports))
    return out.replace('\n);\n', '\n);\n' + '\n'.join(decls) + '\n', 1)


def main():
    build, *folder = sys.argv[1:]
    with tempfile.TemporaryDirectory() as tmp:
        if not folder:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import mutate_chip              # which imports this module
            mutate_chip.split(tmp)
            folder = [tmp]
        for name in ('shell', 'core'):
            shutil.copy(os.path.join(folder[0], name + '.v'),
                        os.path.join(build, f'split_{name}.v'))
        text = open(os.path.join(folder[0], 'shell.v')).read()
    with open(os.path.join(build, 'chip_shell.v'), 'w') as f:
        f.write(open_core(text))


if __name__ == '__main__':
    main()
