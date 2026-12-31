#!/usr/bin/env python3
"""Tests ../pi/again.sh and ../pi/play.py without a board, on the Verilator model of the board
(fpga/acorn/build.sh sim). About a minute, with the build.

    test_again.py                 the short check, for CI
    test_again.py play [NAME...]  all recordings or these in full, each also with one planted error. All take an hour
    test_again.py programs        whether each recording loads the program that is in programs/ now

What this cannot do: load.sh, the pins of the Pi and everything with a driver of Linux need a Pi. So
the parts of again.sh around the recordings run here with small scripts in the place of those."""

import fcntl
import json
import os
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..', '..')
PLAY = os.path.join(HERE, '..', 'pi', 'play.py')
sys.path[:0] = [os.path.join(HERE, '..', 'pi'), os.path.join(ROOT, 'tools')]
import play  # noqa: E402
import replay  # noqa: E402  of fpga/acorn

SIM = os.path.join(os.environ.get('ACORN_SIM', os.path.expanduser('~/.cache/chameleon/acorn')), 'sim')
TESTS = {'cec': 'cec_rx', 'lin': 'lin_node', 'am230x': 'am230x_sensor', 'sle44xx': 'sle44xx_reader', 'ps2': 'ps2_device',
         'indep_ps2': 'ps2_device', 'i2c_break': 'i2c_break', 'uart_break': 'i2c_break'}
CEC = 5         # recordings of real devices
# A host that always says that nothing differs, and one that never answers.
FAKE = '''#!/usr/bin/env python3
import struct, sys, time
sys.path.insert(0, %r)
from play import clocks
if %r: time.sleep(600)
data = sys.stdin.buffer.read(); size, = struct.unpack_from('<H', data)
print('%%s clocks %%d wrong 0 first 0 want 000000 got 000000 entries 1 stalls 0 s 0.01' %% (data[2:2 + size].decode(), clocks(data[6 + size:])))
print('end')
'''


def ok(good, what):
    print('%s  %s' % ('ok  ' if good else 'FAIL', what), flush=True)
    if not good:
        sys.exit(1)


def rows(out, kind=None):
    return [r for r in play.lines(out) if kind in (None, r['kind'])]


def start(out, host, **env):
    os.makedirs(out, exist_ok=True)
    return subprocess.run([sys.executable, PLAY, out], env=dict(os.environ, CHAMHOST=host, **env), stdout=subprocess.PIPE, text=True)


def executable(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write(text)
    os.chmod(path, 0o755)
    return path


def short(every, tmp):
    names = sorted((n for n in every if n.startswith('test-')), key=lambda n: len(every[n]))
    one = names[0]
    out = os.path.join(tmp, 'a')
    run = start(out, SIM, ONLY='^%s$' % one, CONTROLS='2')
    row, = rows(out, 'recording')
    ok(run.returncode == 0 and row['pass'] and row['clocks'] == play.clocks(every[one]),
       '%s: %d clocks on the simulated board, none differs' % (one, row['clocks']))
    ok(len(rows(out, 'control')) == 4 and all(r['found'] for r in rows(out, 'control')), '4 of 4 planted errors reported at their clock')
    ok(not rows(out, 'end')[0]['counts'], 'a run with fewer recordings does not count')

    # The same recording with one wrong bit, as if the board were wrong.
    packs = os.path.join(tmp, 'packs')
    os.makedirs(packs)
    changed, clock, length, bit = replay.plant(every[one], random.Random('a wrong board'))
    judged = json.load(open(os.path.join(play.PACKS, 'tests.json')))
    with play.lzma.open(os.path.join(packs, 'one.xz'), 'wb', preset=0) as f:
        f.write(replay.pack(one, changed))
    json.dump({one: judged[one]}, open(os.path.join(packs, 'one.json'), 'w'))
    with open(os.path.join(packs, 'SHA256SUMS'), 'w') as f:
        f.write(subprocess.run(['sha256sum', 'one.xz', 'one.json'], cwd=packs, stdout=subprocess.PIPE, text=True, check=True).stdout)
    out = os.path.join(tmp, 'b')
    run = start(out, SIM, PACKS=packs, CONTROLS='0')
    row, = rows(out, 'recording')
    ok(run.returncode == 1 and not row['pass'] and row['wrong'] == length and row['first'] == clock,
       'a wrong bit in a recording is a difference, at clock %d' % clock)
    with open(os.path.join(packs, 'one.xz'), 'ab') as f:
        f.write(b'x')
    ok('SHA256SUMS' in subprocess.run([sys.executable, PLAY, out], env=dict(os.environ, PACKS=packs), stderr=subprocess.PIPE, text=True).stderr,
       'a damaged file is refused')

    # A board that sees nothing must not get a result that counts.
    pi = os.path.join(HERE, '..', 'pi')
    blind = executable(os.path.join(tmp, 'blind'), FAKE % (pi, False))
    out = os.path.join(tmp, 'c')
    run = start(out, blind)
    end, = rows(out, 'end')
    ok(run.returncode == 1 and not end['counts'] and len(rows(out, 'recording')) == 13 and len(rows(out, 'control')) == 40,
       'a host that always says "nothing differs" misses 40 planted errors, and its 13 recordings do not count')
    size = os.path.getsize(os.path.join(out, 'results.jsonl'))
    start(out, blind)
    ok(size == os.path.getsize(os.path.join(out, 'results.jsonl')), 'a run that reached its end is not repeated')
    silent = executable(os.path.join(tmp, 'silent'), FAKE % (pi, True))
    out = os.path.join(tmp, 'd')
    run = start(out, silent, LIMIT='1', ONLY='ps2', CONTROLS='1')
    ok(run.returncode == 1 and len(rows(out, 'recording')) == 2 and 'no answer' in rows(out, 'recording')[0]['said'],
       'a host that hangs is stopped, and the next recording follows')


LIVE = '''#!/bin/bash
cd "$(dirname "$0")"
mkdir -p ~/again; echo start >> ~/again/times.txt; echo live >> %(log)s
trap 'bash ../pi/all.sh clean' EXIT
[ ! -e %(slow)s ] || sleep 600
echo "13 of 14 passed" > ~/again/a.txt
echo '{"test": "humidity", "result": "pass"}' > ~/again/b.jsonl
echo done >> ~/again/times.txt
'''


def script(tmp):
    """again.sh in a copy of the folders, with other scripts in the place of what needs a Pi."""
    acorn, log, slow = os.path.join(tmp, 'fpga', 'acorn'), os.path.join(tmp, 'log'), os.path.join(tmp, 'slow')
    shutil.copytree(os.path.join(HERE, '..', 'pi'), os.path.join(tmp, 'fpga', 'debugger', 'pi'))
    os.makedirs(acorn)
    for name in 'replay.py', 'chameleon.bit.xz', 'host.c':
        shutil.copy(os.path.join(play.ACORN, name), acorn)
    executable(os.path.join(acorn, 'again', 'run.sh'), LIVE % dict(log=log, slow=slow))
    sha = next(x for x in open(os.path.join(play.ACORN, 'pi', 'all.sh')) if x.startswith('SHA='))
    executable(os.path.join(acorn, 'pi', 'all.sh'), '%s[ "$1" = clean ] && echo clean >> %s\n' % (sha, log))
    executable(os.path.join(acorn, 'pi', 'load.sh'), 'echo load >> %s\n' % log)
    tools, home = os.path.join(tmp, 'bin'), os.path.join(tmp, 'home')
    os.makedirs(home)
    blind = executable(os.path.join(tmp, 'blind'), FAKE % (os.path.join(HERE, '..', 'pi'), False))
    board = '#!/bin/bash\nif [ $# = 0 ]; then echo "43484131 00000000"; else exec %s; fi\n' % blind
    executable(os.path.join(tmp, 'board'), board)
    executable(os.path.join(tools, 'gcc'), '#!/bin/bash\ncp %s "$3"\n' % os.path.join(tmp, 'board'))
    executable(os.path.join(tools, 'sudo'), '#!/bin/bash\nexec "$@"\n')
    env = dict(os.environ, HOME=home, PATH=tools + ':' + os.environ['PATH'], PACKS=os.path.abspath(play.PACKS))
    env.pop('CHAMHOST', None)
    env.pop('OUT', None)
    command, out = ['bash', os.path.join(tmp, 'fpga', 'debugger', 'pi', 'again.sh')], os.path.join(home, 'debug-results', 'again')
    said = lambda: open(log).read().split()

    # The first start is stopped by hand while the live tests hang.
    open(slow, 'w').close()
    run = subprocess.Popen(command, env=env, stdout=subprocess.PIPE, text=True)
    until = time.time() + 20
    while not os.path.exists(log) and time.time() < until:
        time.sleep(.1)
    run.send_signal(signal.SIGTERM)
    run.communicate(timeout=30)
    ok(said()[0] == 'live' and said()[-1] == 'clean' and 'load' not in said() and not rows(out), 'stopped by hand, it lets go of the wires')
    os.remove(log)
    run = subprocess.run(command, env=dict(env, LIVE_MINUTES='0'), stdout=subprocess.PIPE, text=True, timeout=60)
    ok(said().count('load') == 1 and 'broke off' in run.stdout and len(rows(out, 'recording')) == 13 and said()[-1] == 'clean',
       'live tests over their time are stopped, and the recordings follow')
    os.remove(slow)

    # Ctrl+C in a terminal, and a signal to the script alone, while a recording plays and never ends.
    host = executable(os.path.join(tmp, 'gcc-hangs'), '#!/bin/bash\nif [ $# = 0 ]; then echo "43484131 00000000"; else exec sleep 987; fi\n')
    executable(os.path.join(tools, 'gcc'), '#!/bin/bash\ncp %s "$3"\n' % host)
    for how in 'Ctrl+C in a terminal', 'SIGTERM to the script':
        shutil.rmtree(out)
        os.remove(log)
        control = how.startswith('Ctrl')
        master, slave = os.openpty()
        run = subprocess.Popen(['setsid', '-c'] * control + command, env=dict(env, LIVE='no'), stdin=slave, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        until = time.time() + 20
        while not rows(out, 'start') and time.time() < until:
            time.sleep(.1)
        time.sleep(1)
        begin = time.time()
        os.write(master, b'\x03') if control else run.send_signal(signal.SIGTERM)
        run.wait(timeout=60)
        os.close(master)
        os.close(slave)
        left = subprocess.run(['pgrep', '-f', 'sleep 987'], stdout=subprocess.PIPE).stdout
        ok(time.time() - begin < 5 and not left and said()[-1] == 'clean' and not rows(out, 'end'),
           '%s stops a recording within %.1f s, leaves no process and lets go of the wires' % (how, time.time() - begin))
    executable(os.path.join(tools, 'gcc'), '#!/bin/bash\ncp %s "$3"\n' % os.path.join(tmp, 'board'))

    shutil.rmtree(out)
    os.remove(log)
    run = subprocess.run(command, env=env, stdout=subprocess.PIPE, text=True, timeout=60)
    ok(said().count('live') == 1 and '13 of 14' in run.stdout and os.path.exists(os.path.join(out, 'live', 'a.txt')), 'the next start runs them, and keeps their files')
    ok(len(run.stdout.splitlines()) <= 30, 'it prints %d lines' % len(run.stdout.splitlines()))
    ok(rows(out, 'start')[0]['bitstream'] == sha.split('=')[1].strip(), 'the bitstream is the one of all.sh, %s' % sha[4:12])
    run = subprocess.run(command, env=env, stdout=subprocess.PIPE, text=True, timeout=60)
    ok(said().count('live') == 1 and len(rows(out, 'start')) == 1, 'started once more, it repeats nothing')
    shutil.rmtree(os.path.join(home, 'again'))
    executable(os.path.join(acorn, 'again', 'keep.sh'), '#!/bin/bash\n')
    subprocess.run(command, env=env, stdout=subprocess.PIPE, text=True, timeout=60)
    ok(said().count('live') == 2, 'without a result in the repository the live tests run, whatever scripts are there')
    shutil.rmtree(os.path.join(home, 'again'))
    shutil.copy(os.path.join(play.ACORN, 'again', 'RESULTS.md'), os.path.join(acorn, 'again'))
    run = subprocess.run(command, env=env, stdout=subprocess.PIPE, text=True, timeout=60)
    ok(said().count('live') == 2 and 'the repository has a result (acorn/again/RESULTS.md)' in run.stdout,
       'with the published results of fpga/acorn/again they do not run')
    os.makedirs(os.path.join(tmp, 'fpga', 'debugger', 'build', 'run'))
    with open(os.path.join(tmp, 'fpga', 'debugger', 'build', 'run', 'lock'), 'w') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        run = subprocess.run(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
        ok(run.returncode == 1 and 'still running' in run.stderr, 'while all.sh runs it does not start')


def host_words(entries):
    """[(address, [words])]: what the host wrote to the chip over SPI in a recording."""
    frames, bits, was = [], None, 0
    for j in range(0, len(entries), 9):
        csn, sck, mosi = (entries[j + 3] >> k & 1 for k in (7, 6, 5))
        if csn:
            if bits and len(bits) >= 56 and int(bits[:8], 2) == 1:
                frames.append((int(bits[8:24], 2), [int(bits[k:k + 32], 2) for k in range(24, len(bits) - 31, 32)]))
            bits = ''
        elif sck and not was and bits is not None:
            bits += str(mosi)
        was = sck
    return frames


def programs(every, folder=os.path.join(ROOT, 'programs')):
    """The recording is of the program as it is in the folder: its words, for some start address, are in it."""
    from chameleon import asm
    result = {}
    for name, entries in every.items():
        program = TESTS[name[len('test-test_'):-len('_chip')]] if name.startswith('test-') else 'cec_rx'
        path, = [os.path.join(top, program + '.cham') for top, _, files in os.walk(folder) if program + '.cham' in files]
        source = open(path).read()
        size = len(asm.assemble_one(source).words)
        result[name] = program, any(asm.assemble_one(source, base=address).words == words
                                    for address, words in host_words(entries) if len(words) == size and address + size <= 1024)
    return result


def slow_clock(tmp):
    """chamhost gives up after a time that is right for a board. The simulated one is slower, so for
    long recordings its clock runs at a hundredth of the speed."""
    source, library = os.path.join(tmp, 'slow.c'), os.path.join(tmp, 'slow.so')
    with open(source, 'w') as f:
        f.write('#define _GNU_SOURCE\n#include <time.h>\n#include <sys/syscall.h>\n#include <unistd.h>\n'
                'int clock_gettime(clockid_t c, struct timespec *t) {\n'
                '  long r = syscall(SYS_clock_gettime, c, t), n = (t->tv_sec %% 1000000 * 1000000000L + t->tv_nsec) / 100;\n'
                '  t->tv_sec = n / 1000000000L; t->tv_nsec = n %% 1000000000L; return r;\n}\n'.replace('%%', '%'))
    subprocess.run(['gcc', '-O2', '-shared', '-fPIC', '-o', library, source], check=True)
    os.environ.update(LD_PRELOAD=library, LIMIT='1000000')


def in_full(every, names, tmp):
    slow_clock(tmp)
    play.HOST = SIM
    total, log = 0, open(os.devnull, 'w')
    for name in names or sorted(every, key=lambda n: play.clocks(every[n])):
        begin = time.time()
        row = play.play(name, every[name], log)
        total += row['clocks']
        ok(row['wrong'] == 0 and row['clocks'] == play.clocks(every[name]), '%s: %d clocks, none differs (%.0f s)' % (name, row['clocks'], time.time() - begin))
        changed, clock, length, bit = replay.plant(every[name], random.Random(name))
        row = play.play(name, changed, log)
        ok(row.get('first') == clock and row['wrong'] == length, '    bit %d wrong for %d clocks from clock %d: reported there' % (bit, length, clock))
    print('%d clocks compared without an error in them' % total)


def unplayed(tmp):
    """The recordings without the published result, or play.py would say that the replay is done."""
    packs = os.path.join(tmp, 'unplayed')
    os.makedirs(packs)
    for line in open(os.path.join(play.PACKS, 'SHA256SUMS')):
        shutil.copy(os.path.join(play.PACKS, line.split()[1]), packs)
    shutil.copy(os.path.join(play.PACKS, 'SHA256SUMS'), packs)
    return packs


def main(args):
    every = play.recordings()
    if args[:1] == ['programs']:
        found = programs(every, *args[1:])
        for name, (program, same) in found.items():
            print('%-60s %s %s' % (name, program, 'the same' if same else 'ANOTHER'))
        return not all(same for _, same in found.values())
    ok({n for n in every if n.startswith('test-')} == {'test-test_%s_chip' % t for t in TESTS}
       and sum(n.startswith('recording-cec-') for n in every) == CEC and len(every) == play.RECORDINGS,
       '13 recordings, all passed by their bench, %d clocks, and the files are the ones of SHA256SUMS' % sum(map(play.clocks, every.values())))
    if not os.environ.get('ACORN_SIM') or not os.path.exists(SIM):
        subprocess.run([os.path.join(ROOT, 'fpga', 'acorn', 'build.sh'), 'sim'], check=True, stdout=subprocess.DEVNULL)
    if args[:1] == ['play']:
        with tempfile.TemporaryDirectory() as tmp:
            in_full(every, args[1:], tmp)
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        published = [r for r in play.lines(play.PACKS) if r['kind'] == 'end' and r['whole']]
        said = start(os.path.join(tmp, 'published'), '/bin/false').stdout
        ok(not published or 'done already: ' + published[0]['text'] in said, 'a replay with a published result is not repeated')
        os.environ['PACKS'] = play.PACKS = unplayed(tmp)
        short(every, tmp)
        script(os.path.join(tmp, 'pi'))
    print('all good')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
