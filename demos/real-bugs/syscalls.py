"""The headers zephyr/syscalls/*.h. A Zephyr build generates them. Without user
mode each call goes straight to its implementation, and so it does here.

    python3 syscalls.py ZEPHYR_INCLUDE OUTPUT_FOLDER"""

import pathlib
import re
import sys

ROW = re.compile(r'^[ \t]*#[ \t]*(?:if|elif|else|endif)(?:[^\n]*\\\n)*[^\n]*'       # the same conditions
                 r'|^__syscall\s+([^;(]*?)(\w+)\(([^;]*?)\);', re.M | re.S)


def header(text):
    text = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    out = []
    for row in ROW.finditer(text):
        kind, name, arguments = row.groups()
        if not name:
            out.append(row[0] + '\n')
            continue
        arguments = ' '.join(arguments.split())
        names = [] if arguments == 'void' else [re.search(r'\w+$', a)[0] for a in arguments.split(',')]
        out.append('extern %sz_impl_%s(%s);\nstatic inline %s%s(%s)\n{\n\t%sz_impl_%s(%s);\n}\n' % (
            kind, name, arguments, kind, name, arguments, '' if kind.split() == ['void'] else 'return ', name, ', '.join(names)))
    return ''.join(out[1:-1])           # without the guard of the header


if __name__ == '__main__':
    include, output = map(pathlib.Path, sys.argv[1:])
    output.mkdir(parents=True, exist_ok=True)
    for source in [*(include / 'zephyr/drivers').glob('*.h'), include / 'zephyr/sys/clock.h']:
        if '#include <zephyr/syscalls/%s>' % source.name in source.read_text():
            (output / source.name).write_text(header(source.read_text()))
