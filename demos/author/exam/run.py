"""The scored run: GDB stops at each wrong byte, and the debugger says who computed it.

    python3 run.py [NAME...]        writes $B/answers/NAME.json for score.py
    python3 run.py --old NAME...    the same with bugs of ../../real-bugs, to try this script

The chip holds the wire at the wrong byte (bytes.json has its number). Then GDB is asked
for the call stack, and `monitor author` for the chain, as a person would type it:

    monitor author RIGHT            the right byte is known
    monitor author register RIGHT   the byte is right, and went to the wrong register (`instead`)

Nothing else goes into the answer. JOBS (2) runs at once.
"""

import json
import os
import pathlib
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
B = pathlib.Path(os.environ.get('B', HERE / 'build'))
OLD = '--old' in sys.argv
from fetch import bugs          # noqa: E402
import first                    # noqa: E402

BUGS = pathlib.Path(first.PLACE)
if OLD:
    bugs = first.fetch.bugs
    B = BUGS / 'build'
import importlib.util           # noqa: E402
sys.path.insert(0, str(BUGS))   # its run.py wants its own fetch.py
sys.modules['fetch_of_this_exam'] = sys.modules.pop('fetch')
spec = importlib.util.spec_from_file_location('first_run', BUGS / 'run.py')
session = importlib.util.module_from_spec(spec)
spec.loader.exec_module(session)
session.B = B
PORT = int(os.environ.get('PORT', 9300))

STOP = '''python
import re
class Number(gdb.Function):
    """$number(): which byte since the start of the program the chip holds now"""
    def __init__(self):
        super().__init__('number')
    def invoke(self):
        found = re.search(r'byte (\\d+)', gdb.execute('monitor here', to_string=True))
        return int(found[1]) if found else 0
Number()
end'''


def script(bug, number):
    place = session.place(bug)
    wanted = ('register 0x%02x' % bug['instead'][1]) if 'instead' in bug else '0x%02x' % bug['right']
    return ['set pagination off', 'set confirm off', 'set remotetimeout 120', 'set trust-readonly-sections on',
            'source %s' % (BUGS / 'stop.py'), *STOP.split('\n'), 'load',
            'awatch %s if $number() == %d' % (place, number), 'tbreak finished', 'continue', 'report',
            'echo @chain\\n', 'monitor author ' + wanted, 'echo @end\\n']


def number(bug):
    if not OLD:
        return json.loads((HERE / 'bytes.json').read_text())[bug['name']]['before']['byte']
    events = json.loads((HERE.parent / 'build/dev' / bug['name'] / 'trace.json').read_text())
    return max(n for n, e in enumerate(events, 1) if [e[0], *e[2:4]] == bug['at'] and not e[1] and e[4] == bug['wrong'])


def one(task):
    n, bug = task
    name, began = bug['name'], time.monotonic()
    folder = B / 'answers' / name
    elf = B / (name + '-before.elf')
    session.session(folder, elf, name, script(bug, number(bug)), PORT + 3 * n)
    said = (folder / 'gdb.txt').read_text()
    found = json.loads(re.search(r'^@@(.*)$', said, re.M)[1])
    assert found['byte'] == number(bug) and found['value'] == bug['wrong'], (name, found['byte'], found['value'])
    chain = re.search(r'^@chain\n(.*?)^@end', said, re.M | re.S)[1].strip().split('\n')
    unknown = next((row for row in chain if row.startswith('I do not know')), None)
    steps = [[*re.search(r' at ([^ ]+):(\d+), in ', row).groups(), row] for row in chain if ' at ' in row and ', in ' in row and row != unknown]
    answer = dict(name=name, stack=[[file, line] for _, file, line, _ in found['stack'] if file != '?'],
                  chain=[[file, int(line), text] for file, line, text in steps], unknown=unknown)
    (B / 'answers' / (name + '.json')).write_text(json.dumps(answer, indent=1) + '\n')
    print('run.py: %s, %.0f s, %d steps%s' % (name, time.monotonic() - began, len(steps), ', ' + unknown if unknown else ''), flush=True)
    return True


def safe(task):
    try:
        return one(task)
    except Exception as problem:    # one bug must not end the others
        print('run.py: %s: %r' % (task[1]['name'], problem), flush=True)
        return False


if __name__ == '__main__':
    names = [name for name in sys.argv[1:] if name != '--old']
    tasks = list(enumerate(bug for bug in bugs() if not names or bug['name'] in names))
    (B / 'answers').mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(int(os.environ.get('JOBS', 2))) as pool:
        sys.exit(not all(pool.map(safe, tasks)))
