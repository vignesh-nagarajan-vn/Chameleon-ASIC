"""Is it the right thread and the right line of C, for every byte of three threads on one bus?

    python3 demos/i2c-block/random/lines.py --seeds 1-60        what counts: rules.md
    python3 demos/i2c-block/random/lines.py --seeds 1001-1003   any other seed

For each seed:

  1. ../../wire-to-code/lines/randomc.py makes three random C programs. Each runs on this computer first,
     where the C compiler says on which line each call stands. That is the truth.
  2. The same three texts become three threads of one Zephyr program. Each has an EEPROM and a sensor of
     its own on the shared bus, and a random priority. The seed picks the case (polls, sleeps until an
     interrupt, DMA) and how the compiler optimizes.
  3. It runs on the microcontroller under GDB, and the debugger records every byte on the bus.
  4. Each byte is compared with the next one in the list of its thread: direction, address, value, a
     counter in the memory of that thread, and the line that made the call. The call stack is a second
     number, and the name of the thread a third.

The debugger does not know that each thread has its own devices. Only this file uses it.
"""

import argparse
import concurrent.futures
import importlib.util
import json
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO = os.path.dirname(HERE)
SINGLE = os.path.join(DEMO, '..', 'wire-to-code', 'lines')
sys.path.insert(0, DEMO)
import session                              # noqa: E402

spec = importlib.util.spec_from_file_location('single', os.path.join(SINGLE, 'lines.py'))
single = importlib.util.module_from_spec(spec)
spec.loader.exec_module(single)             # its path has randomc, too
import randomc                              # noqa: E402

CASES = 'poll', 'sleep', 'dma'
LEVELS = {'-O0': 'NO', '-Og': 'DEBUG', '-Os': 'SIZE', '-O2': 'SPEED'}
THREADS = 'abc'
BYTES = 3, 5                                # of one thread, at least and at most
OWN = r'\b([a-z]+_\d+|calls|failed|block|pointer|messages|clear|main|finished)\b'
UNKNOWN = 1 << 24                           # in an address: the chip did not see the register
RESULTS = os.path.join(HERE, 'results.json')


def setting(seed):
    """Case and optimization of a seed. 60 seeds in a row have 5 programs of each pair."""
    return CASES[(seed - 1) % 3], list(LEVELS)[(seed - 1) // 3 % 4]


def for_thread(files, k):
    """The same program with names and devices of its own."""
    renamed = {}
    for name, text in files.items():
        text = re.sub(OWN, r'\1_' + THREADS[k], text)
        text = text.replace('"parts.h"', '"parts_%s.h"' % THREADS[k])
        text = text.replace('extern const struct device i2c0;', '').replace(
            'bus = &i2c0;', 'bus = DEVICE_DT_GET(DT_NODELABEL(i2c0));')
        text = re.sub(r'(#define (?:SENSOR|EEPROM) +)(0x\w+)', lambda m: m[1] + hex(int(m[2], 16) + k), text)
        renamed['%s_%s.%s' % (name[:-2], THREADS[k], name[-1])] = text
    return renamed


def draw(folder, seed):
    """Three programs, and for each byte what this computer says."""
    sources, true = [], []
    for k, letter in enumerate(THREADS):
        place = os.path.join(folder, 'host_' + letter)
        name, entries = single.draw(place, 100000 * (k + 1) + seed, BYTES)
        files = for_thread(randomc.sources(name, False), k)
        single.write(folder, files)
        sources += [os.path.join(folder, f) for f in files if f.endswith('.c')]
        for entry in entries:
            entry['address'] += k << 16
            entry['stack'] = ['%s_%s:%s_%s.%s:%s' % (function, letter, file[:-2], letter, file[-1], line)
                              for function, file, line in (frame.split(':') for frame in entry['stack'])]
        true.append(entries)
    return sources, true


def compile_for_target(folder, case, level, sources, priorities):
    flags = single.LINES + ''.join(' -DPRIORITY_%s=%d' % pair for pair in zip('ABC', priorities))
    subprocess.run(['bash', os.path.join(DEMO, 'build.sh'), 'app', case, os.path.join(folder, 'zephyr'),
                    ';'.join(sources + [os.path.join(HERE, 'threads.c')]), '-DEXTRA_CFLAGS=' + flags,
                    '-DCONFIG_%s_OPTIMIZATIONS=y' % LEVELS[level]], check=True, capture_output=True, text=True)
    return os.path.join(folder, 'zephyr', 'zephyr', 'zephyr.elf')


def program_part(stack):
    return [frame for frame in stack if re.fullmatch(r'\w+:(app|parts)_[abc]\.[ch]:\d+', frame)]


def compare(said, entry, letter):
    """(line, stack, thread): is each of them right?"""
    named = re.match(r'Thread %s (waits|holds|makes|runs)' % letter, said['who']) is not None
    same = said['address'] == entry['address'] or (
        said['address'] & UNKNOWN and said['address'] >> 16 & 0xff == entry['address'] >> 16)
    if not same or any(said[key] != entry[key] for key in ('kind', 'value')) or \
            said['calls']['calls_' + letter] != entry['calls']:
        return False, False, named
    calls = program_part(said['stack'])
    return calls[-1:] == entry['stack'][-1:], calls == entry['stack'], named


def run(seed, port, keep=False):
    began = time.time()
    case, level = setting(seed)
    folder = os.path.join(session.BUILD, 'random', str(seed))
    shutil.rmtree(folder, ignore_errors=True)
    pick = random.Random('threads %d' % seed)
    priorities = [pick.choice([4, 5, 5, 5, 6]) for _ in THREADS]
    result = dict(seed=seed, began=time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime()), case=case, level=level, priorities=priorities,
                  line=0, stack=0, thread=0, named_wrong=0, refused=0, no_register=0, back=0, wrong=[])
    sources, true = draw(folder, seed)
    result['bytes'] = sum(map(len, true))
    back_thread = pick.randrange(3)
    back = pick.choice(true[back_thread])['address']
    said = []
    try:
        elf = compile_for_target(folder, case, level, sources, priorities)
        said = session.said(session.debug(folder, elf, os.path.join(HERE, 'lines.gdb'), port,
                                          'set $back = 0x%x' % (0xC0000000 + back), limit=3600))
        wire = sorted((single.sigrok(folder)))
        if wire != sorted(entry['value'] for entries in true for entry in entries):
            result['error'] = 'sigrok reads other bytes than the programs send'
    except Exception as error:
        result['error'] = '%s: %s' % (type(error).__name__, (getattr(error, 'stdout', None) or str(error))[-600:])
    at = sorted((s for s in said if s['what'] == 'byte'), key=lambda s: s['byte'])
    place, last = [0] * 3, None
    for s in at:
        k = (s['address'] >> 16 & 0xff) - (0x50 if s['address'] >> 16 & 0xf0 == 0x50 else 0x48)
        entry = true[k][place[k]] if 0 <= k < 3 and place[k] < len(true[k]) else None
        if not entry:
            result['error'] = 'byte %d is one too many' % s['byte']
            continue
        place[k] += 1
        line, stack, thread = compare(s, entry, THREADS[k])
        result['line'] += line
        result['no_register'] += bool(s['address'] & UNKNOWN)
        result['stack'] += stack
        result['thread'] += thread
        sure = re.match(r'Thread \w+ (?!.*not sure)', s['who']) is not None
        result['refused'] += not sure
        result['named_wrong'] += sure and not thread
        if s['address'] == back:
            last = s['byte']
        if not (line and stack and thread):
            result['wrong'].append([s, entry])
    if sum(place) < result['bytes'] and 'error' not in result:
        result['error'] = '%d bytes are missing' % (result['bytes'] - sum(place))
    stop = next((s for s in said if s['what'] == 'back'), None)
    result['back'] = int(bool(stop and stop['byte'] == last))
    with open(os.path.join(folder, 'bench.log')) as f:
        text = f.read()
    halts = [float(ms) for ms in re.findall(r'the processor halted after ([\d.]+) ms', text)]
    result['halts'], result['slowest_halt_ms'] = len(halts), max(halts, default=0)
    result['states'] = {word: text.count('. %s.' % word) for word in ('It sleeps', 'It runs', 'It was interrupted')}
    result['seconds'] = round(time.time() - began)
    with open(os.path.join(folder, 'result.json'), 'w') as f:
        json.dump(result, f, indent=1)
    if not keep and 'error' not in result:
        shutil.rmtree(os.path.join(folder, 'zephyr'))
    return result


def report(results):
    """The table, in text and for README.md (page.py)."""
    rows = []
    for name, some in [(case, [r for r in results if r['case'] == case]) for case in CASES] + \
            [(level, [r for r in results if r['level'] == level]) for level in LEVELS]:
        if some:
            total = {key: sum(r[key] for r in some) for key in ('bytes', 'line', 'stack', 'thread', 'named_wrong',
                                                                'refused', 'no_register', 'back')}
            rows.append(dict(total, name=name, programs=len(some)))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--seeds', type=single.seeds, default=single.seeds('1-60'))
    parser.add_argument('--jobs', type=int, default=2)
    parser.add_argument('--port', type=int, default=9500)
    parser.add_argument('--keep', action='store_true', help='keep the folders of the builds')
    parser.add_argument('--save', nargs='?', const=RESULTS, help='add the results to this file, or to results.json')
    options = parser.parse_args()
    subprocess.run(['bash', os.path.join(DEMO, 'build.sh')], check=True)
    ports, free = threading.local(), [options.port + 5 * k for k in range(options.jobs)]
    lock, results = threading.Lock(), []
    if options.save and os.path.exists(options.save):    # other seeds stay
        with open(options.save) as f:
            results = [r for r in json.load(f) if r['seed'] not in options.seeds]

    def one(seed):
        if not hasattr(ports, 'mine'):
            ports.mine = free.pop()
        r = run(seed, ports.mine, options.keep)
        print('seed %d %s %s: %d of %d lines, %d stacks, %d threads, %d named wrong, back %d, halt %.2f ms, %d s%s' % (
            seed, r['case'], r['level'], r['line'], r['bytes'], r['stack'], r['thread'], r['named_wrong'], r['back'],
            r['slowest_halt_ms'], r['seconds'], '  ' + r['error'] if 'error' in r else ''), flush=True)
        with lock:
            results.append(r)
            if options.save:
                with open(options.save, 'w') as f:
                    json.dump(sorted(results, key=lambda r: r['seed']), f, indent=1)
                    f.write('\n')
        return r
    with concurrent.futures.ThreadPoolExecutor(options.jobs) as pool:
        list(pool.map(one, options.seeds))
    for row in report(results):
        print('%(name)-6s %(programs)d programs: %(line)d of %(bytes)d lines, %(stack)d call stacks, %(thread)d threads, '
              '%(named_wrong)d named wrong, %(refused)d refused, %(no_register)d without a register, %(back)d stops backwards' % row)
    return any('error' in r or r['line'] < r['bytes'] for r in results)


if __name__ == '__main__':
    sys.exit(main())
