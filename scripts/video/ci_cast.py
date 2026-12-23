"""Turn one step of a GitHub Actions log into a recording for terminal.cjs.

    gh run view --job JOB --log > job.log
    python scripts/video/ci_cast.py job.log out.cast FIRST_LINE [LAST_LINE]

For a demo that does not run on this machine. The log has the time of every
line, so the replay is the real run. FIRST_LINE and LAST_LINE are the starts of
the first and last line to keep.
"""
import datetime
import json
import sys


def main(log, out, first, last=None):
    kept, start = [], None
    for line in open(log, encoding='utf-8', errors='replace'):
        stamp, _, text = line.rstrip('\n').split('\t', 2)[-1].lstrip('\ufeff').partition(' ')
        if start is None and not text.startswith(first):
            continue
        # Seven digits of a second in the log, six in datetime.
        now = datetime.datetime.fromisoformat(stamp[:26].rstrip('Z') + '+00:00')
        start = start or now
        kept.append([round((now - start).total_seconds(), 3), 'o', text + '\n'])
        if last and text.startswith(last):
            break
    assert kept, f'no line starts with {first!r}'
    with open(out, 'w', encoding='utf-8') as f:
        f.write(json.dumps(dict(version=2, width=120, height=30, title=first)) + '\n')
        f.writelines(json.dumps(e) + '\n' for e in kept)
    print(f'{out}: {len(kept)} lines, {kept[-1][0]:.1f} s')


if __name__ == '__main__':
    main(*sys.argv[1:])
