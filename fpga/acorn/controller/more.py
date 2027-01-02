"""The runs of more.md, after the kit: shorter stops, more boards, 400 kHz, six programs at once, a long run.
Started by more.sh, as root:

    python3 more.py PLAN OUT        PLAN is a name in PLANS

Taking the pins, looking at the Pi and giving everything back are those of run.py."""

import asyncio
import json
import os
import subprocess
import sys
import time

import pi
import run


def seeds(default):
    words = os.environ.get('SEEDS')
    if not words:
        return list(default)
    first, _, last = words.partition('-')
    return list(range(int(first), int(last or first) + 1))


def rate(steps):
    """The time of a bit on the wire, measured by the chip. The EEPROM of the chip is alone on the bus."""
    from acorn import uio
    from debug import ACORN
    import drivers
    ACORN.clear()
    both = drivers.SCL, drivers.SDA
    ACORN.load(1, 'eeprom24xx/eeprom24xx.cham', 1, outs=both, ins=both, open_drain=both, room=256,
               out_right=False, in_right=False, out_base=1, in_base=1)
    steps.wires(ACORN)
    ACORN.load(3, os.path.join(steps.HERE, 'rate.cham'), 1, outs=(), ins=(uio(0),))
    ACORN.start(1)
    ACORN.start(3)
    words, said, end = [], [], time.time() + 20
    while len(words) < 64 and time.time() < end:
        p = subprocess.Popen([sys.executable, os.path.join(steps.HERE, 'i2c.py'), '/dev/i2c-%d' % steps.BUS, 'read', '50', '0', '80'],
                             stdout=subprocess.PIPE, text=True)
        while p.poll() is None or ACORN.level(3)[1]:
            if ACORN.level(3)[1]:
                words += ACORN.get(3, 1)
        said.append(p.stdout.read().strip()[:120])
    if len(words) < 64:
        raise pi.Stop('the chip sees no clock: %d words, pins %x, engine at %x. Linux says %s' % (len(words), ACORN.pins(), ACORN.pc(3), said[-2:]))
    bits = sorted(b - a & 0xFFFFFFFF for b, a in zip(words[::2], words[1::2]))
    ACORN.clear()
    return dict(middle_khz=round(60000 / bits[16], 1), fastest_khz=round(60000 / bits[0], 1))


def exam(name, brief):
    """The exam of rules.md. With `brief` the chip holds the wire only until the process has its signal."""
    def part(steps, result, out):
        import brief as short
        import who
        numbers, usual, stops = seeds(()), who.Wire, []

        class Kept(short.Brief):
            async def __aexit__(self, *_):
                stops.extend(self.stops)
                await super().__aexit__(*_)
        if brief:
            who.Wire = Kept
        began = pi.timeouts()
        try:
            rows = steps.run(numbers, os.path.join(out, name + '.jsonl'), 75)
        finally:
            who.Wire = usual
        result.step(name, seeds='%d-%d' % (numbers[0], numbers[-1]), **steps.count(rows, numbers, 5), held=short.spread(stops),
                    driver_messages=pi.timeouts() - began)
    return part


def patience(steps, result, out):
    """I2C_TIMEOUT for the exam with long stops, as `measure` leaves it."""
    asyncio.run(steps.linux('timeout', str(steps.PATIENCE * 100)))


def crowd(steps, result, out):
    import brief
    import crowd as six
    path, numbers = os.path.join(out, 'crowd.jsonl'), seeds(())
    rows, began = [], pi.timeouts()

    def say(row):
        rows.append(row)
        print(json.dumps({k: v for k, v in row.items() if k != 'rows'}), flush=True)
        with open(path, 'a') as f:
            f.write(json.dumps(row) + '\n')
    asyncio.run(six.seeds(numbers, say))
    every = [x for r in rows for x in r['rows']]
    result.step('crowd', seeds='%d-%d' % (numbers[0], numbers[-1]), stops=len(every), **{k: sum(x[k] for x in every) for k in ('pid', 'tid', 'line')},
                transfers=sum(r['transfers'] for r in rows), errors=sum(r['errors'] for r in rows), held=brief.spread([x['held'] for x in every if x.get('held')]),
                third_or_later=sum(x.get('true', {}).get('part', 0) >= 2 for x in every), driver_messages=pi.timeouts() - began)


def steady(steps, result, out):
    """The debugger sits in the bus and stops nothing. Two programs write and read as fast as they can."""
    import who
    seconds, began = int(os.environ.get('SECONDS_LONG', 3 * 3600)), pi.timeouts()
    program = os.path.join(pi.BUILD, 'steady')
    subprocess.run(['gcc', '-O2', '-w', '-o', program, os.path.join(steps.HERE, 'steady.c')], check=True)

    async def all_of_it():
        async with who.Wire() as wire:
            await steps.quiet(wire)
            wire.erase(bytes(k * 167 + 13 & 255 for k in range(256)))
            files = [open(os.path.join(out, 'steady-%d.txt' % k), 'w') for k in range(2)]
            running = [subprocess.Popen([program, who.DEVICE, str(2 + k), str(seconds)], stdout=f, stderr=f) for k, f in enumerate(files)]
            seen = 0
            while any(p.poll() is None for p in running):
                await asyncio.sleep(1)
                if wire.pump.done():
                    wire.pump.result()
                past = wire.bus.history
                seen = past.end
            return [p.returncode for p in running], seen
    codes, seen = asyncio.run(all_of_it())
    last = []
    for k in range(2):
        with open(os.path.join(out, 'steady-%d.txt' % k)) as f:
            last.append(json.loads([row for row in f if row.startswith('{')][-1]))
    result.step('steady', seconds=seconds, ended=codes, bytes_in_the_trace=seen, **{k: sum(x[k] for x in last) for k in ('transfers', 'bytes', 'failed', 'wrong')},
                driver_messages=pi.timeouts() - began)


def written(name, kind):
    """A plan of others.py: each answer goes to the file at once."""
    def part(steps, result, out):
        import brief
        import others
        rows, began = [], pi.timeouts()

        def say(row):
            rows.append(row)
            short = {k: v for k, v in row.items() if k not in ('said', 'true')}
            print(json.dumps(short if row.get('stack') or row.get('functions') else row), flush=True)
            with open(os.path.join(out, name + '.jsonl'), 'a') as f:
                f.write(json.dumps(row) + '\n')
        import limits
        ask = limits.limits if name == 'limits' else getattr(others, name)
        asyncio.run(ask(say, seeds(()) if kind is None else int(os.environ.get('HOW_MANY') or kind)))
        keys = dict(kernel=('asker', 'functions'), limits=('server_named', 'client_named', 'line_said')).get(name, ('pid', 'line', 'stack'))
        facts = {k: sum(bool(r.get(k)) for r in rows) for k in keys}
        result.step(name, asked=len(rows), programs=len({r['name'] for r in rows}), **facts,
                    held=brief.spread([r['said']['held'] for r in rows if r.get('said', {}).get('held')]), driver_messages=pi.timeouts() - began)
    return part


PLANS = dict(
    tools=(100, [written('tools', 60)]),
    python=(100, [written('python', None)]),
    kernel=(100, [written('kernel', 5)]),
    limits=(100, [written('limits', 5)]),
    repeat=(100, [patience, exam('repeat', False)]),       # as Part 1, on another board
    short=(100, [exam('short', True)]),                     # the driver's own timeout of 1 s
    fast=(400, [exam('fast', True)]),
    crowd=(100, [crowd]),
    steady=(100, [steady]),
)


def main(plan, out):
    khz, parts = PLANS[plan]
    pi.SOURCE = pi.SOURCE.replace('<100000>', '<%d000>' % khz)
    result = run.Result(out)
    result.all['what'] = 'More runs on the I2C controller of a Raspberry Pi 5: ' + plan
    result.all['board'] = os.uname()[1]

    def middle(steps, result):
        result.step('rate', set_khz=khz, **rate(steps))
        for part in parts:
            result.at = plan
            part(steps, result, out)
    return run.everything(result, middle)


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:]))
