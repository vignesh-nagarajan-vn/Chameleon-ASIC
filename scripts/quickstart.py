"""Chameleon in under a minute, with the Python standard library only.

    python3 scripts/quickstart.py

Assembles two protocol programs, runs them on the golden model and decodes
the pins. The judge of the Ethernet frame is zlib, which knows nothing about
Chameleon. This is the Python model, not the RTL: scripts/check.sh compares
the two on every clock.
"""
import os
import sys
import time
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from chameleon import asm, host, model, sim  # noqa: E402

CLOCK_HZ = 60_000_000


def program(name):
    return asm.assemble_file(os.path.join(ROOT, 'programs', name))[0]


def wave(levels, step):
    return ''.join('#' if v else '_' for v in levels[::step])


def uart(text, baud=1_000_000):
    """Send text with uart_tx, sample the pin at mid bit, return (text, line)."""
    prog = program('uart_tx/uart_tx.cham')
    m = model.Model()
    # Two ticks per bit; an engine has one instruction slot every 4 clocks.
    m.load_program(0, prog, start=True, div=round(CLOCK_HZ / (8 * baud) * 256),
                   pull_bits=8, out_right=1)
    todo = list(text.encode())

    def feed(mm):
        while todo and mm.host_push(0, todo[0]):
            todo.pop(0)
    bit = CLOCK_HZ // baud
    line = sim.run(m, (len(text) + 2) * 11 * bit, on_clock=feed).pin(0, 0)
    out, at = bytearray(), line.index(1)
    while 0 in line[at:]:
        at = line.index(0, at) + bit // 2           # middle of the start bit
        bits = [line[at + bit * (k + 1)] for k in range(9)]
        if not bits[8]:
            raise ValueError('no stop bit')
        out.append(sum(b << k for k, b in enumerate(bits[:8])))
        at += 9 * bit
    return out.decode(), line[line.index(0, line.index(1)):]


def ethernet():
    """Run the 10BASE-T transmitter; return the bytes after the SFD."""
    prog = program('10base_t/eth10_tx.cham')
    m = model.Model()
    regs = [(host.L_DIV, 3 * 256), (host.L_CTRL, host.lane_ctrl(32))]
    regs += host.lane_crc_preset('a', 32, 0x04C11DB7, 0xFFFFFFFF, 0xFFFFFFFF, 0)
    for reg, value in regs:
        m.lane_cfg(0, reg, value)
    m.load_program(0, prog, start=True)
    m.host_push(0, 0)                               # any word sends the frame
    line = []
    for _ in range(12_000):
        line.append(m.lanes[0].tx_p - m.lanes[0].tx_n)
        m.step()
    # Manchester (IEEE 802.3): 50 ns half bits, a 1 is low then high.
    at, bits = line.index(-1), []
    while (line[at + 1], line[at + 4]) in ((-1, 1), (1, -1)):
        bits.append(int(line[at + 1] < 0))
        at += 6
    data = bytes(sum(b << k for k, b in enumerate(bits[i:i + 8]))
                 for i in range(0, len(bits) - 7, 8))
    if data[:8] != b'\x55' * 7 + b'\xd5':
        raise ValueError('no preamble')
    return data[8:]


def fcs_ok(frame):
    return zlib.crc32(frame[:-4]) == int.from_bytes(frame[-4:], 'little')


def main():
    start = time.time()
    failed = []

    def check(label, ok):
        print(f"   {'ok  ' if ok else 'FAIL'} {label}")
        if not ok:
            failed.append(label)

    print('1. UART at 1 Mbit/s: a program of '
          f"{len(program('uart_tx/uart_tx.cham').words)} words")
    text, line = uart('Chameleon')
    print('   pin, first two bytes: ' + wave(line[:20 * 60], 20))
    check(f'the pin decodes as 8N1: {text!r}', text == 'Chameleon')

    print('2. 10BASE-T Ethernet at 10 Mbit/s: the same engines, another program')
    frame = ethernet()
    print(f"   {len(frame)} bytes: {frame[:14].hex(' ')} ... FCS {frame[-4:].hex(' ')}")
    check('zlib accepts the frame check sequence', fcs_ok(frame))
    bad = bytes([frame[0] ^ 1]) + frame[1:]
    check('zlib rejects the same frame with one bit flipped', not fcs_ok(bad))

    print(f'{"FAILED" if failed else "All checks passed"} in {time.time() - start:.1f} s, '
          'standard library only.')
    print('Next: docs/evidence.md lists every claim and what its check does not cover;')
    print('scripts/check.sh runs the RTL against this model.')
    return bool(failed)


if __name__ == '__main__':
    sys.exit(main())
