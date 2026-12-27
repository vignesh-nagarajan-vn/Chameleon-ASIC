#!/usr/bin/env python3
"""Does the chip speak every protocol that the board's page offers?

    python3 board/check_protocols.py FLASH [NAME...] [--part 3/8] [--jobs 4] [--out rows.json]
    python3 board/check_protocols.py merge PART...

MicroPython loads one program after the other, 12 on one board. The circuits for all 12
listen to the same pin all the time. For each protocol the circuit has to read the frames
that the script sent and no error, and the chip's own receiver has to read them too. A frame
that one of the other 11 circuits accepts is counted, but it is not wrong: two protocols can
be alike. Then the first program runs again with the pin at 0 V: nobody may read anything. FLASH: a flash image of check.py --keep.
Without a name: ten protocols that exist, and the numbers 1 to 1000.
"""
import argparse
import concurrent.futures
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check                                                                              # noqa: E402
import protocols                                                                          # noqa: E402

GROUP = 12


def script(about):
    return check.block(2).rsplit('\n', 2)[0] + '\n' + about['code']


def session(flash, files, abouts, broken=None):
    """What the console said for each script, and all that each circuit read."""
    options = ['--flash', flash, '--reader', ','.join(files)] + (['--stuck', broken] if broken else [])
    with tempfile.TemporaryDirectory() as folder:
        report = os.path.join(folder, 'report.json')
        port = check.Port(*options, '--report', report)
        try:
            port.wait('>>> $', 600)
            said = [port.enter(script(a), 1200) for a in abouts]
        finally:
            port.close()
        with open(report, encoding='utf-8') as f:
            return said, json.load(f)['header']['readers']


def group(job):
    flash, folder, abouts = job
    files = [os.path.join(folder, a['name'] + '.mjs') for a in abouts]
    said, readers = session(flash, files, abouts)
    rows = []
    for k, (a, text) in enumerate(zip(abouts, said)):
        wrong, want = [], a['frames']
        heard = [f['values'] for f in readers[k] if f['ok']]
        if not any(heard[i:i + len(want)] == want for i in range(len(heard))):
            wrong.append('its circuit reads %s, not %s' % (heard[:9], want))
        verdicts = re.findall(r'^its own receiver reads.* (PASS|FAIL)', text, re.M)
        if verdicts != ['PASS'] * len(want):
            wrong.append('the chip: %s' % (verdicts or text.strip().split('\n')[-1]))
        rows.append(dict(name=a['name'], wrong=wrong, others=max(0, len(heard) - len(want))))
    said, readers = session(flash, files[:1], abouts[:1], 'uio0=0')
    noticed = not any(f['ok'] for f in readers[0]) and said[0].count(' FAIL') == len(abouts[0]['frames'])
    return rows, noticed


def report(whole):
    rows, bad = whole['rows'], [r for r in whole['rows'] if r['wrong']]
    for r in bad:
        print('WRONG', r['name'], '; '.join(r['wrong'])[:400])
    for r in rows:
        if r['others']:
            print('the circuit for %s also accepts %d frames of other protocols' % (r['name'], r['others']))
    print('%d protocols loaded by MicroPython, %d read by their circuit and by the chip, %d refused by the compiler. '
          'Broken pin noticed %d of %d times' % (len(rows), len(rows) - len(bad), whole['refused'], whole['noticed'], whole['broken']))
    return bool(bad) or whole['noticed'] != whole['broken']


def main():
    p = argparse.ArgumentParser()
    p.add_argument('flash')
    p.add_argument('names', nargs='*')
    p.add_argument('--part', default='1/1')
    p.add_argument('--jobs', type=int, default=os.cpu_count())
    p.add_argument('--out')
    o = p.parse_args()
    if o.flash == 'merge':
        parts = [json.load(open(f, encoding='utf-8')) for f in o.names]
        whole = {k: sum((q[k] for q in parts), type(parts[0][k])()) for k in parts[0]}
        return report(whole)
    part, parts = map(int, o.part.split('/'))
    names = (o.names or list(protocols.KNOWN) + [str(n) for n in range(1, 1001)])[part - 1::parts]
    with tempfile.TemporaryDirectory() as folder, concurrent.futures.ThreadPoolExecutor(o.jobs) as pool:
        protocols.main(folder, *names)
        abouts = []
        for n in names:
            with open(os.path.join(folder, n + '.mjs'), encoding='utf-8') as f:
                abouts.append(json.loads(re.search(r'^export const about=(.*);$', f.read(), re.M)[1]))
        spoken = [a for a in abouts if 'refused' not in a]
        jobs = [(o.flash, folder, spoken[i:i + GROUP]) for i in range(0, len(spoken), GROUP)]
        whole = dict(rows=[], refused=len(abouts) - len(spoken), broken=len(jobs), noticed=0)
        for rows, noticed in pool.map(group, jobs):
            whole['rows'] += rows
            whole['noticed'] += noticed
            print(len(whole['rows']), 'done,', sum(bool(r['wrong']) for r in whole['rows']), 'wrong', flush=True)
    if o.out:
        with open(o.out, 'w', encoding='utf-8') as f:
            json.dump(whole, f, indent=0)
    return report(whole)


if __name__ == '__main__':
    sys.exit(main())
