"""From a byte on a wire to the line of C, on a bus made by the I2C controller of a Raspberry Pi 5.
Started by run.sh, as root:

    python3 run.py look OUT           look at the Pi. Changes nothing but OUT/result.json
    python3 run.py all OUT            look again, then all steps of RUN.md
    python3 run.py clean              let go of the wires and give everything back, also after a kill
    python3 run.py failed OUT STEP WHY        run.sh could not load the chip

OUT/result.json always says how far it came, and why it ended there. OUT/exam.jsonl and OUT/free.jsonl
have one line for each program."""

import glob
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import traceback

import pi

EXAM, FREE = range(3001, 3201), range(3001, 3041)       # rules.md. No other exam used them
MINUTES = 75, 15
EACH = 5                                                # bytes of a program
LAST = '2027-01-08'                                     # no work on a board after this day


def seeds(name, default):
    """The test in simulation takes a few other seeds."""
    words = os.environ.get(name)
    return default if words is None else [int(w) for w in words.split()]


class Result:
    def __init__(self, out):
        self.path = os.path.join(out, 'result.json')
        os.makedirs(out, exist_ok=True)
        try:
            with open(self.path) as f:
                before = json.load(f)
        except (OSError, ValueError):
            before = {}
        self.all = dict(what='From a byte to the line of C, with the I2C controller of a Raspberry Pi 5',
                        simulation=bool(pi.TREE), started=time.strftime('%FT%TZ', time.gmtime()), finished=None,
                        stopped_at=None, why=None, steps={}, not_undone=[],
                        # A run that was broken off goes on with the seeds that are left. What it said stays here
                        earlier=before.pop('earlier', []) + ([before] if before.get('steps', {}).keys() - {'look'} else []))
        self.save()

    def save(self):
        with open(self.path + '.new', 'w') as f:
            json.dump(self.all, f, indent=1)
            f.write('\n')
        os.replace(self.path + '.new', self.path)

    def step(self, name, **facts):
        self.all['steps'][name] = facts
        self.save()
        print('%-10s %s' % (name, json.dumps(facts)), flush=True)

    def stop(self, name, why):
        self.all.update(stopped_at=name, why=why)
        self.save()
        print('\nSTOP at step "%s": %s' % (name, why), flush=True)

    def end(self):
        self.all['finished'] = time.strftime('%FT%TZ', time.gmtime())
        self.save()


def look(result):
    facts, no = pi.look()
    result.step('look', **facts, reasons=no)
    if not pi.TREE and time.strftime('%F', time.gmtime()) > LAST:
        no.append('the rules allow no run after %s' % LAST)
    if no:
        raise pi.Stop('; '.join(no))


def remove_files(before=()):
    shutil.rmtree(pi.BUILD, ignore_errors=True)
    for path in BUS_FILES:
        if path not in before and os.path.exists(path):
            os.remove(path)


BUS_FILES = '/tmp/chameleon-bus.dts', '/tmp/chameleon-bus.dtbo'         # who.py makes them


def clean(release=None):
    """The wires first. Then the programs, the overlay and the UART (pi.back)."""
    bad = []
    try:
        if release:
            release()
        else:
            host = os.environ.get('CHAMHOST', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'build', 'chamhost'))
            subprocess.run([host], input='ctrl 1\nmap fffff\ntie 0\n', text=True, stdout=subprocess.DEVNULL, timeout=20, check=True)
    except Exception as e:
        bad.append('the wires: %s' % e)
    return bad + pi.back()


def kit(steps, result):
    """The steps of rules.md behind the wires."""
    result.at = 'measure'
    said, began = [], pi.timeouts()
    rows = steps.asyncio.run(steps.measure(lambda row: (said.append(row), print(json.dumps(row), flush=True))))
    first = {k: v for row in said for k, v in row.items() if k in ('direct', 'plain')}
    words, no = steps.verdict(first, rows)
    result.step('measure', **first, summary=words, rows=rows, driver_messages=pi.timeouts() - began)
    if no:
        raise pi.Stop(no)

    out, each = os.path.dirname(result.path), int(os.environ.setdefault('HOW', str(EACH)))
    for at, name, default, minutes, free in (('exam', 'SEEDS', EXAM, MINUTES[0], False), ('free', 'FREE', FREE, MINUTES[1], True)):
        result.at = at
        began, want = pi.timeouts(), seeds(name, default)
        rows = steps.run(want, os.path.join(out, at + '.jsonl'), minutes * steps.SLOW, free)
        result.step(at, **steps.count(rows, want, each), driver_messages=pi.timeouts() - began)
    result.at = 'thermostat'
    result.step('thermostat', **steps.thermostat())


def everything(result, middle=None):
    """One step after the other. Every way out goes through the end of this function."""
    at, steps, before = 'look', None, [p for p in BUS_FILES if os.path.exists(p)]
    try:
        look(result)
        at = 'chip'
        import steps                            # opens the JTAG pins, and the chip answers
        result.step('chip', answers=True)
        at = 'wires'
        os.makedirs(pi.BUILD, exist_ok=True)
        at = 'bus'
        began = pi.timeouts()
        number = pi.take()
        steps.prepare(number)
        result.step('bus', number=number, driver=pi.DRIVER, overlay=pi.OVERLAY, pins={str(k): v for k, v in pi.pins().items()})
        at = 'wires'
        result.step('wires', **steps.which())
        at = 'rise'
        result.step('rise', **steps.rise())

        result.at = None
        (middle or kit)(steps, result)
        at = 'done'
    except pi.Stop as e:
        at = getattr(result, 'at', None) or at
        result.stop(at, str(e))
    except (KeyboardInterrupt, SystemExit):
        at = getattr(result, 'at', None) or at
        result.stop(at, 'somebody broke it off')
    except BaseException as e:
        traceback.print_exc()
        at = getattr(result, 'at', None) or at
        result.stop(at, '%s: %s' % (type(e).__name__, e))
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    chip = sys.modules.get('debug')
    chip = chip and getattr(chip, 'ACORN', None)
    bad = clean(steps.release if steps and chip.p.poll() is None else None) if at != 'look' else []
    if chip and chip.p.poll() is None:
        chip.close()
    remove_files(before)
    result.all['not_undone'] = bad
    result.end()
    print('Everything is given back' if not bad else 'NOT given back: %s' % '; '.join(bad), flush=True)
    print('Result: %s' % result.path, flush=True)
    return at != 'done' or bool(bad)


def main(what, *words):
    if what == 'clean':
        for path in glob.glob('/proc/[0-9]*/cmdline'):      # a run.py that still works, or hangs
            try:
                with open(path) as f:
                    line, pid = f.read().split('\0'), int(path.split('/')[2])
                with open('/proc/%d/environ' % pid) as f:
                    same = not pi.TREE or 'CHAMELEON_TREE=' + pi.TREE in f.read().split('\0')      # two tests at once
                if same and pid != os.getpid() and ' '.join(line[:3]).startswith('python3 more.py' if line[1] == 'more.py' else '%s %s/run.py all' % (line[0], os.path.dirname(os.path.abspath(__file__)))):
                    os.kill(pid, signal.SIGTERM)
                    pi.wait_for(lambda: not os.path.exists('/proc/%d' % pid), 60)
            except (OSError, ValueError):
                pass
        if not pi.journal():
            print('Nothing to give back')
            return 0
        bad = clean()
        remove_files()
        print('Everything is given back' if not bad else 'NOT given back: %s' % '; '.join(bad))
        return bool(bad)
    result = Result(words[0])
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    if what == 'all':
        return everything(result)
    try:
        if what == 'failed':
            raise pi.Stop(words[2])
        look(result)
    except pi.Stop as e:
        result.stop(words[1] if what == 'failed' else 'look', str(e))
        result.end()
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:]))
