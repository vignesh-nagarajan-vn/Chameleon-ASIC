"""The page's translator against tools/chameleon/protogen/translate.py: the same bits in
the same frames, and the same words for the chip. Then the chip in JavaScript runs some.

    python3 playground/test_translate.py [COUNT [RUN [KEY]]]
"""
import json
import shutil
import subprocess
import sys

from chameleon.protogen import sheet as sheets, translate
from test_invent import words


def main(count=300, runs=16, key='pairs'):
    out = subprocess.run([shutil.which('node'), 'playground/translate_check.mjs', 'playground/dist', key,
                          str(count), str(runs)], check=True, capture_output=True, text=True).stdout
    rows, refused, ran = [json.loads(line) for line in out.splitlines()], 0, 0
    assert len(rows) == count
    for n, row in enumerate(rows, 1):
        a, b = translate.pair(key, n)
        said = [sheets.host_words(b, *f) for f in translate.carried(a, b, *words(a, row['words']))]
        assert row['said'] == said, (n, row['said'], said)
        try:
            built = translate.build(a, b)
        except translate.DoesNotFit as e:
            assert row['refused'].split(':')[0] == str(e).split(':')[0], (n, row.get('refused'), e)
            refused += 1
            continue
        assert 'refused' not in row, (n, row['refused'])
        assert [[x, list(w)] for x, w in built.writes] == row['writes'], (n, 'other words')
        if 'right' in row:
            assert row['right'], (n, 'the wire')
            ran += 1
    print('PASS %d translators: the page makes them as Python does (%d refused by both), and its chip runs %d of them' % (
        count, refused, ran))


if __name__ == '__main__':
    main(*map(int, sys.argv[1:3]), *sys.argv[3:4])
