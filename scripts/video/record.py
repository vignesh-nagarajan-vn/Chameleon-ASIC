"""Run a command and save its terminal output with timestamps (asciicast v2).

    python scripts/video/record.py out.cast -- command args...

The recording is the real run: every line keeps the time it was printed.
"""
import json
import os
import pty
import sys
import time


def main():
    out, sep, cmd = sys.argv[1], sys.argv[2], sys.argv[3:]
    assert sep == '--' and cmd, __doc__
    start = time.time()
    events = []

    def read(fd):
        data = os.read(fd, 4096)
        events.append([round(time.time() - start, 3), 'o', data.decode('utf-8', 'replace')])
        return data
    status = pty.spawn(cmd, read)
    header = dict(version=2, width=120, height=30, timestamp=int(start),
                  title=' '.join(cmd))
    with open(out, 'w', encoding='utf-8') as f:
        for item in [header] + events:
            f.write(json.dumps(item) + '\n')
    code = os.waitstatus_to_exitcode(status)
    print(f'{out}: {len(events)} events, {time.time() - start:.1f} s, exit {code}')
    return code


if __name__ == '__main__':
    sys.exit(main())
