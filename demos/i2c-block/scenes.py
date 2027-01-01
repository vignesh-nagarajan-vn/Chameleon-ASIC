"""The scenes: a story, its controls, and two transfers that nobody waits for. Builds, runs and judges them.

    python3 demos/i2c-block/scenes.py [--save] [--again] [SCENE...]

A scene fails if anything that JUDGES asks for is not so. --save writes scenes.json for page.py.
--again only judges what the last run has left in build/.
"""

import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import session                              # noqa: E402

PROGRAMS = os.path.join(HERE, 'zephyr', 'programs')
RESULTS = os.path.join(HERE, 'scenes.json')


def line(program, text):
    with open(os.path.join(PROGRAMS, program)) as f:
        found = [n for n, code in enumerate(f, 1) if text in code]
    assert len(found) == 1, text
    return found[0]


LOG = 'log_reading:%d' % line('story.c', 'LOG + entry, degrees[0]')
STORE = 'store_limit:%d' % line('story.c', 'LIMIT, degrees);')


def last(said, what):
    return next((s for s in reversed(said) if s['what'] == what), None)


def verdict(said, what='back'):
    """The last line of `monitor who`."""
    return last(said, what)['who'].splitlines()[-1] if last(said, what) else ''


def owner(byte):
    """Which thread of story.c sends this byte? Every place on the bus belongs to one of them, by the source."""
    kind, address = byte[0], int(byte[1], 16)
    if address >> 16 == 0x51:
        return 'counter_thread'
    if address >> 8 == 0x4803 or address == 0x500020 and kind == 'read':
        return 'control_thread'
    if address == 0x500020:                 # written by control_thread at first, and then by the bug
        return None
    return 'logger_thread'


def names(folder):
    """(right, wrong): the threads that the debugger named, over all bytes of the session."""
    with open(os.path.join(folder, 'bench.log')) as f:
        found = re.findall(r'^bench: (read|write) (0x\w+): Thread (\w+) ', f.read(), re.M)
    found = [(owner(byte), byte[2]) for byte in found if owner(byte)]
    right = sum(a == b for a, b in found)
    return dict(what='names', right=right, wrong=len(found) - right)


def story(said, waits):
    back = last(said, 'back')
    return {
        'the limit on the wire was wrong': last(said, 'end')['function'] == 'limit_is_wrong',
        'GDB went back to the byte that broke it': bool(back) and 'write 0x500020, 21' in back['here'],
        'logger_thread is named': verdict(said).startswith('Thread logger_thread ' + waits),
        'its stack has the line of the bug, %s' % LOG: bool(back) and LOG in back['stack'] and
        back['stack'][-2].startswith('logger:'),
        'no byte of the session got a wrong thread': last(said, 'names')['right'] > 5 and
        last(said, 'names')['wrong'] == 0,
        'it %s' % ('runs the transfer itself' if waits == 'holds' else 'sleeps in its call'):
        verdict(said).endswith('It runs.' if waits == 'holds' else 'It sleeps.'),
    }


def fixed(said):
    return {'the repaired program reads the limit eight times and ends well':
            last(said, 'end')['function'] == 'all_is_well' and last(said, 'end')['limit'] == 80}


def let_go(said):
    """The debugger lets a byte go, and holds the next one until the processor has halted. So it is still right
    if the next byte belongs to the same transfer. The story's own byte can be right by luck, too."""
    right, wrong = last(said, 'names')['right'], last(said, 'names')['wrong']
    return {'the wrong byte is still seen': 'write 0x500020, 21' in last(said, 'back')['here'],
            'without the hold, most bytes of the session get a wrong thread, here %d of %d' % (wrong, right + wrong):
            wrong > right}


def callback(said):
    return {'GDB stopped at a byte of it': 'write 0x510022' in last(said, 'stop')['here'],
            'the debugger says that no thread waits': verdict(said, 'stop').startswith('No thread waits'),
            'the line that started it is not on the stack':
            not any(s.startswith('sender:') for s in last(said, 'stop')['stack'])}


def rtio(said):
    return {'GDB stopped at a byte of it': 'write 0x510022' in last(said, 'stop')['here'],
            'the debugger says that a worker of Zephyr waits, and not who asked':
            verdict(said, 'stop').startswith('No thread that asked'),
            'the line that started it is not on the stack':
            not any(s.startswith('sender:') for s in last(said, 'stop')['stack'])}


def late(said):
    first, second = last(said, 'first'), last(said, 'second')
    held = re.search(r'been held for ([\d.]+) ms', last(said, 'too long')['patience'])
    return {'the debugger knows when the stop gets longer than the 24 ms of the controller':
            bool(held) and float(held[1]) > 24 and 'too long' in last(said, 'too long')['patience'],
            'control_thread is named': verdict(said, 'first').startswith('Thread control_thread waits'),
            'its stack has the line that stores the limit, %s' % STORE: STORE in first['stack'],
            'the bus works again, and the next stop is right, too': bool(second) and 'write 0x500020, 21' in
            second['here'] and LOG in second['stack']}


FIXED = '-DEXTRA_CFLAGS=-gno-statement-frontiers -DFIXED'
# name: (case, program, settings, GDB script, let go?, judge)
SCENES = {
    'story': ('sleep', 'story.c', [], 'story.gdb', False, lambda s: story(s, 'waits')),
    'story-poll': ('poll', 'story.c', [], 'story.gdb', False, lambda s: story(s, 'holds')),
    'story-dma': ('dma', 'story.c', [], 'story.gdb', False, lambda s: story(s, 'waits')),
    'fixed': ('sleep', 'story.c', [FIXED], 'story.gdb', False, fixed),
    'let-go': ('sleep', 'story.c', [], 'story.gdb', True, let_go),
    'late': ('sleep', 'story.c', [], 'late.gdb', False, late),
    'callback': ('dma', 'callback.c', ['-DCONFIG_I2C_CALLBACK=y'], 'callback.gdb', False, callback),
    'rtio': ('sleep', 'rtio.c', ['-DCONFIG_I2C_RTIO=y'], 'callback.gdb', False, rtio),
}
PLAIN = '-DEXTRA_CFLAGS=-gno-statement-frontiers'


def main(words):
    save, again = '--save' in words, '--again' in words
    wanted = [w for w in words if w[:2] != '--'] or list(SCENES)
    subprocess.run(['bash', os.path.join(HERE, 'build.sh')], check=True)
    found, bad = {}, 0
    if os.path.exists(RESULTS):
        with open(RESULTS) as f:
            found = json.load(f)
    for name in wanted:
        case, program, settings, script, loose, judge = SCENES[name]
        folder = os.path.join(session.BUILD, 'scenes', name)
        if again:
            with open(os.path.join(folder, 'gdb.log')) as f:
                said = session.said(f.read())
        else:
            subprocess.run(['bash', os.path.join(HERE, 'build.sh'), 'app', case, folder,
                            os.path.join('programs', program),
                            *([] if any('EXTRA_CFLAGS' in s for s in settings) else [PLAIN]), *settings], check=True)
            said = session.said(session.debug(folder, os.path.join(folder, 'zephyr', 'zephyr.elf'),
                                              os.path.join(HERE, script), int(os.environ.get('PORT', 9540)),
                                              let_go=loose, limit=3000))
        said.append(names(folder))
        try:
            checks = judge(said)
        except TypeError:                   # the session ended early
            checks = {'the session got to its end': False}
        print('%s (%s)' % (name, case))
        for text, right in checks.items():
            print('  %s %s' % ('yes' if right else 'NO ', text))
            bad += not right
        sys.stdout.flush()
        found[name] = dict(case=case, checks=checks)
        if save:
            with open(RESULTS, 'w') as f:
                json.dump(found, f, indent=1)
                f.write('\n')
    print('%d scenes, %s' % (len(wanted), 'all as expected' if not bad else '%d checks failed' % bad))
    return bad


if __name__ == '__main__':
    sys.exit(bool(main(sys.argv[1:])))
