#!/usr/bin/env python3
"""Which lane features each program in programs/ uses, read from the machine.

    python scripts/lane_matrix.py            write docs/lane-matrix.md and the figure
    python scripts/lane_matrix.py --check    fail if the committed files are stale

Two sources, none typed here:
- the LANE instructions (and other uses of the lane) in the assembled words;
- the lane registers the chip tests write. Each test in test/test_*_chip.py is
  run without a simulator up to the point where its engines are running, and
  the host writes it makes are recorded, decoded from the SPI frames.

A new program shows up by itself. A program that uses a lane but has no chip
test is an error, because its registers would be unknown.
"""

import argparse
import asyncio
import glob
import importlib
import inspect
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / 'test'), str(ROOT / 'tools'), str(ROOT / 'scripts' / 'figures')]
sys.dont_write_bytecode = True

from chameleon import asm, host, isa  # noqa: E402

TABLE = ROOT / 'docs' / 'lane-matrix.md'
FIGURE = ROOT / 'docs' / 'images' / 'lane-matrix.svg'
COLUMNS = ['Lane', 'Path', 'Codec', 'Differential', 'Stuffing', 'CRC bits', 'CRC preset',
           'DPLL', 'Sync', 'Line states', 'Arm', 'Idle']

# MODE bits (architecture.md 4.2) and status bits (4.3).
TX_EN, RX_EN, CRC_TX, CRC_RX, STUFF, DIFF, SYNC = 1, 2, 4, 8, 0x10, 0x80, 0x100
CODECS = ('NRZ', 'NRZI', 'Manchester', 'Manchester')
STUFF_KINDS = ('ones', 'zeros', 'equal', 'equal')
RX_IDLE = 5
FAILED = []     # tests whose configuration could not be read


# The lane registers, from the chip tests.

class Running(BaseException):
    """The test's engines run: its configuration is complete."""


class Anything:
    """Stands in for `dut`, tasks and simulator triggers."""
    def __getattr__(self, _):
        return Anything()

    def __call__(self, *_, **__):
        return Anything()

    def __int__(self):
        return 0

    __index__ = __int__


class Recorder:
    """Test.Spi without a chip: keeps what the host writes."""
    def __init__(self):
        self.ui, self.started, self.regs = 0, False, {}

    def _pin(self, _pin, _level):
        pass

    def _step(self):
        if self.started:
            raise Running

    async def write(self, addr, words):
        starts = [host.engine_addr(e, host.CONTROL) for e in range(4)]
        if addr in starts:
            self.started |= bool(words[0] & host.CTRL_START)
        elif addr in [host.engine_addr(e, host.TX_FIFO) for e in range(4)]:
            self._step()
        else:
            self.regs.update((addr + k, word) for k, word in enumerate(words))

    async def xfer(self, frame):
        words = [int.from_bytes(bytes(frame[i:i + 4]), 'big') for i in range(3, len(frame), 4)]
        if frame[0] == host.CMD_WRITE:
            await self.write(frame[1] << 8 | frame[2], words)
        return [0] * len(frame)

    async def read(self, addr, count=1):
        self._step()
        return [self.regs.get(addr + k, 0) for k in range(count)]


def dry_run(module, func):
    """(registers, [(path, Program)]) of one test, or None if it is not a
    test of a committed program."""
    recorder, loaded = Recorder(), []

    async def reset(_dut):
        return recorder

    async def pause(*_, **__):
        recorder._step()

    def start_soon(coroutine):
        if inspect.iscoroutine(coroutine):
            coroutine.close()
        return Anything()

    def assemble_file(path, base=0):
        programs = assemble_file.real(path, base)
        loaded.extend((Path(path).resolve(), p) for p in programs)
        return programs

    assemble_file.real = asm.assemble_file
    fakes = {'reset': reset, 'ClockCycles': pause, 'FallingEdge': pause, 'RisingEdge': pause,
             'Timer': pause, 'with_timeout': pause}
    if not hasattr(module, 'reset'):
        return None
    # The shared benches in test/ wait with their own imports of the triggers.
    here = str(ROOT / 'test')
    saved = [(m, name, getattr(m, name)) for m in list(sys.modules.values())
             if os.path.dirname(getattr(m, '__file__', None) or '') == here
             for name in fakes if hasattr(m, name)]
    cocotb = module.cocotb
    saved.append((cocotb.utils, 'get_sim_time', cocotb.utils.get_sim_time))
    fakes['get_sim_time'] = lambda *_, **__: 0
    saved_start, cocotb.start_soon, asm.assemble_file = cocotb.start_soon, start_soon, assemble_file
    for owner, name, _ in saved:
        setattr(owner, name, fakes[name])
    try:
        asyncio.run(asyncio.wait_for(func(Anything()), 20))
    except Running:
        pass
    except Exception as error:      # the stand-ins cannot carry it to its start
        FAILED.append(f'{module.__name__}.{func.__name__}: {error!r}')
        return None
    finally:
        for owner, name, real in saved:
            setattr(owner, name, real)
        cocotb.start_soon, asm.assemble_file = saved_start, assemble_file.real
    return (recorder.regs, loaded) if recorder.started else None


def configurations():
    """{program path: [lane register dicts, one per test and lane]}."""
    found = {}
    for path in sorted(glob.glob(str(ROOT / 'test' / 'test_*_chip.py'))) + [
            str(ROOT / 'test' / 'test.py')]:
        module = importlib.import_module(Path(path).stem)
        for test in list(vars(module).values()):
            func = getattr(test, 'func', None)
            if func is None or getattr(func, '__module__', None) != module.__name__:
                continue
            for regs, loaded in filter(None, [dry_run(module, func)]):
                for source, program in loaded:
                    lanes = {}
                    for lane in (0, 1):
                        base = host.lane_addr(lane, 0)
                        lanes[lane] = {a - base: w for a, w in regs.items()
                                       if base <= a < base + host.LANE_REGS}
                    # Only programs the test really wrote to program memory.
                    if all(regs.get(program.base + k) == w
                           for k, w in enumerate(program.words)):
                        found.setdefault(source, []).append(lanes)
    return found


# The features, from the words and the registers.

def instructions(path):
    """Decoded instructions of a file, `.word` data left out."""
    lines = path.read_text().split('\n')
    out = []
    for program in asm.assemble_file(str(path)):
        for word, line in zip(program.words, program.src_lines):
            if '.word' not in lines[line - 1].split(';')[0].split():
                out.append(isa.decode(word))
    return out


def features(path, configs):
    """{column: set of values}, empty for a program that uses no lane."""
    code = instructions(path)
    subs = [(isa.LANE_SUBS[d['sub']], d['arg']) for d in code if d['name'] == 'lane']
    if not subs:
        return {}
    if path not in configs:
        raise SystemExit(f'{path.relative_to(ROOT)} uses a lane, but no chip test '
                         'gave its registers. Tests not read:\n' + '\n'.join(FAILED))
    used = {c: set() for c in COLUMNS}
    lanes = {arg & 1 for sub, arg in subs if sub == 'sel'} or {0}
    modes = [arg for sub, arg in subs if sub == 'mode']
    used['Lane'] = {str(lane) for lane in lanes}
    resets = {arg >> 2 & 1 for sub, arg in subs if sub == 'crc reset'}
    crc = any(m & (CRC_TX | CRC_RX) for m in modes)
    status = {d['idx'] for d in code if d['name'] in ('jmp', 'call', 'ret')
              and isa.CONDS[d['cond']] in ('lane', '!lane')}
    status |= {d['arg'] & 7 for d in code if d['name'] == 'wait'
               and isa.WAIT_SRCS[d['src']] == 'lane'}
    for sub, arg in subs:
        if sub == 'line' and arg & 3:
            used['Line states'].add(isa.LANE_LINE[arg & 3].replace('se0', 'SE0'))
        elif sub == 'rx arm':
            used['Arm'].add('yes')
    for mode in modes:
        used['Path'] |= {name for bit, name in ((TX_EN, 'TX'), (RX_EN, 'RX')) if mode & bit}
        used['Codec'].add(CODECS[mode >> 5 & 3])
        if mode & DIFF:
            used['Differential'].add('yes')
    if crc:
        used['CRC preset'] = {'AB'[p] for p in resets or {0}}
    if RX_IDLE in status:
        used['Idle'].add('status')
    for config in configs[path]:
        for lane in lanes:
            regs = config[lane]
            ctrl = regs.get(host.L_CTRL, 0)
            if any(m & STUFF for m in modes) and ctrl >> 8 & 15:
                used['Stuffing'].add(f'{ctrl >> 8 & 15} {STUFF_KINDS[ctrl >> 12 & 3]}')
            if crc:
                widths = {0: ctrl & 31, 1: regs.get(host.L_CRC_CTRL_B, 0) & 31}
                used['CRC bits'] |= {str(widths[p] or 32) for p in resets or {0}}
            if any(m & RX_EN for m in modes):
                # Below LDIV 4.0 only the hard sync moves the phase (V-35).
                tracks = regs.get(host.L_DIV, 0x200) >= 0x400
                used['DPLL'].add('tracks' if tracks else 'hard sync')
            if any(m & SYNC for m in modes):
                used['Sync'].add(f'{bin(regs.get(host.L_SYNC, 0) >> 16).count("1")} bits')
            if ctrl >> 16 & 255:
                used['Idle'].add(f'{ctrl >> 16 & 255} bits')
    return used


def ordered(values):
    return sorted(values, key=lambda v: (not v[:1].isdigit(), int(v) if v.isdigit() else 0, v))


def rows():
    configs = configurations()
    out = []
    for path in sorted((ROOT / 'programs').glob('*/*.cham')):
        if not path.parent.name.startswith('_'):
            out.append((path, features(path, configs)))
    return out


def markdown(table):
    using = [f for _, f in table if f]
    lines = [
        '# Lane reuse', '',
        'Generated by `python scripts/lane_matrix.py`. Do not edit.', '',
        'Each row is one program in [programs/](../programs/). The instructions come from its',
        'assembled words. The register values come from the host writes of its chip tests.',
        'An empty row is a program that uses no lane: the engine does all the work.', '',
        f'{len(using)} of {len(table)} programs use a lane.', '',
        '![Lane features used by each program that has a lane](images/lane-matrix.svg)', '',
        '| Protocol | Program | ' + ' | '.join(COLUMNS) + ' |',
        '| --- | --- |' + ' --- |' * len(COLUMNS)]
    for path, used in table:
        cells = [', '.join(ordered(used.get(c, ()))) for c in COLUMNS]
        lines.append(f'| [{path.parent.name}](../programs/{path.parent.name}/) | `{path.stem}` | '
                     + ' | '.join(cells) + ' |')
    lines += [
        '| | **Programs using it** | ' + ' | '.join(
            str(sum(bool(f[c]) for f in using)) for c in COLUMNS) + ' |', '',
        'Column meanings, from [architecture.md](architecture.md) section 4:', '',
        '- **Path**: which half of the lane `MODE` turns on.',
        '- **Stuffing**: the run length and the kind of bit that is counted.',
        '- **CRC bits**: the CRC widths used. **CRC preset**: the register sets the program picks.',
        '- **DPLL**: clock recovery. `tracks` follows every edge near a bit boundary. `hard sync`',
        '  means a bit period below 4 clocks, where only an edge on an idle line sets the phase.',
        '  With `IDLE_BITS` 0 the line always counts as idle, so every edge does (`eth10_rx`).',
        '- **Sync**: the number of bits in the start pattern.',
        '- **Line states**: levels the program forces on the line.',
        '- **Arm**: `lane rx arm` starts a reception.',
        '- **Idle**: the `RX_IDLE` status or its bit count.', '']
    return '\n'.join(lines)


def svg(table):
    from art import Figure, BLUE, TEAL
    left, width, top, step = 188, 49, 112, 27
    total, table = len(table), [row for row in table if row[1]]
    fig = Figure('Lane features by program',
                 f'{len(table)} of {total} programs use a lane   ·   from the assembled words '
                 'and the register writes', top + step * len(table) + 20)
    for k, column in enumerate(COLUMNS):
        words = {'Differential': ['Differ-', 'ential']}.get(column, column.split())
        for n, word in enumerate(words):
            fig.label(left + width * k + width / 2 - 1, top - 10 - 14 * (len(words) - 1 - n), word,
                      size=12, anchor='middle', bold=True)
    for r, (path, used) in enumerate(table):
        y = top + step * r
        fig.label(24, y + 17, path.stem, size=13)
        for k, column in enumerate(COLUMNS):
            values = ordered(used.get(column, ()))
            fig.box(left + width * k, y, width - 2, step - 2,
                    (BLUE if k % 2 else TEAL) if values else '#eff3f7')
            text = ' '.join(values).replace('Manchester', 'Manch.')
            parts = [text]
            if len(text) > 7:
                middle = min((i for i, c in enumerate(text) if c == ' '),
                             key=lambda i: abs(i - len(text) / 2), default=len(text))
                parts = [text[:middle], text[middle + 1:]]
            parts = [p for p in parts if p and p != 'yes']
            x = left + width * k + width / 2 - 1
            for n, part in enumerate(parts):
                fig.label(x, y + (17 if len(parts) == 1 else 11 + 11 * n), part, 'white',
                          12 if len(parts) == 1 else 10, 'middle')
            if values == ['yes']:
                fig.line(f'M{x - 5:g} {y + 13} l4 4 l7 -8', 'white')
    return '\n'.join(fig.parts + ['</svg>', ''])


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    table = rows()
    stale = []
    for path, text in ((TABLE, markdown(table)), (FIGURE, svg(table))):
        if not args.check:
            path.write_text(text)
        elif not path.exists() or path.read_text() != text:
            stale.append(str(path.relative_to(ROOT)))
    if stale:
        sys.exit('stale: ' + ', '.join(stale) + '. Run python scripts/lane_matrix.py')


if __name__ == '__main__':
    main()
