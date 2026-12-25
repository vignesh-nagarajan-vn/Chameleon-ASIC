"""ARM ETM v3 instruction trace over UART through the chip pins (public draw
#44): sent by the chip as the target and received by it as the probe.
UartLink runs uart_tx and uart_rx."""

import cocotb

from test import reset
from draw_bench import DrawBench, UART_RX, rng, stack, named, refused, uart_options
from draw_trace import BAUD, RATE, sent, received

SIGROK_ID = 'arm_etmv3'


class Trace:
    """Builds packets (ETMv3 architecture, chapter 7) for a processor in Thumb
    state, and the lines that a decoder must show for them."""

    def __init__(self):
        self.data, self.want, self.pc = [], [], 0

    def sync(self, pc):
        """A-sync, then I-sync: tracing starts at `pc`."""
        self.data += [0] * 5 + [0x80] + [0x08, 0x21] + list((pc | 1).to_bytes(4, 'little'))
        self.want += [('trace', 'Synchronization'),
                      ('trace', 'I-Sync: Tracing enabled, PC 0x%08x, thumb state' % pc)]
        self.pc = pc

    def steps(self, count):
        for _ in range(count):
            self.want.append(('pc', 'PC 0x%08x' % self.pc))
            self.pc += 2

    def executed(self, count, skipped=0):
        """P-header, format 1: up to 15 instructions done, then 0 or 1 not."""
        self.data.append(0x80 | skipped << 6 | count << 2)
        self.steps(count + skipped)
        self.want.append(('execution', '%d instructions executed' % count + (
            ', 1 skipped due to condition codes' if skipped else '')))

    def pair(self, first, second):
        """P-header, format 2: two instructions, each done (0) or not (1)."""
        self.data.append(0x82 | first << 3 | second << 2)
        self.steps(2)
        self.want.append(('execution', 'Instruction 1 %s, instruction 2 %s' % tuple(
            ('executed', 'skipped')[v] for v in (first, second))))

    def branch(self, target, exception=None):
        """Alternative encoding: 6 address bits, then 7 for each byte. Only
        the bytes up to the last bit that changed."""
        changed, value, out = (target ^ self.pc) >> 7, target >> 7, [target & 0x7E | 1]
        while changed or (exception is not None and len(out) < 2):
            out[-1] |= 0x80
            out.append(value & 0x3F if changed < 0x40 else value & 0x7F)
            value, changed = value >> 7 if changed >= 0x40 else value >> 6, changed >> (
                7 if changed >= 0x40 else 6)
        text = 'Branch to 0x%08x' % target
        if exception is not None:
            out[-1] |= 0x40                    # exception bytes follow
            out.append(exception << 1)
            text += ', exception ' + {15: 'SysTick', 11: 'SVC'}[exception]
        self.data += out
        self.want.append(('branch' if exception is None else 'exception', text))
        self.pc = target

    def leave(self):
        self.data.append(0x76)
        self.want.append(('exception', 'Exception exit'))


def program(r):
    t, start = Trace(), 0x0800_0000 | r.randrange(0x4000) * 2
    t.sync(start)
    t.executed(r.randrange(1, 15))
    t.branch(start ^ r.randrange(1, 31) * 2)          # one byte
    t.pair(r.randrange(2), r.randrange(2))
    t.branch(start ^ 0x1000 ^ r.randrange(32) * 2)    # two bytes
    t.executed(r.randrange(1, 8), 1)
    t.branch(start ^ 0x100, exception=r.choice([11, 15]))
    t.executed(3)
    t.leave()
    t.branch(start ^ 0x10000)                         # three bytes
    t.executed(2)
    return t.data, t.want


def check(samples, want):
    got = named(SIGROK_ID, stack([('uart', uart_options(BAUD)), (SIGROK_ID, {'objdump': ''})],
                                 samples, RATE, {'rx': 0}))
    assert got == want, (got, want)


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_arm_etmv3_target_and_negative(dut):
    b, (data, want) = DrawBench(dut, await reset(dut)), program(rng('target'))
    samples = await sent(b, data)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + [('execution', '3 instructions executed')]))


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_arm_etmv3_probe_and_negative(dut):
    b, (data, want) = DrawBench(dut, await reset(dut)), program(rng('probe'))
    check(await received(b, data), want)
    fall = [t for t, v in b.edges(UART_RX, b.begin) if not v][0]
    at = fall + (12 * 11 + 3) * 1e6 / BAUD            # bit 2 of the first P-header
    dut._log.info(refused(check, b.samples((UART_RX,), RATE, flip=[(UART_RX, at, at + 4)]), want))
