"""The STM32F1 debug port through the chip pins (public draw #9): jtag.cham
drives the chain of two TAPs, boundary scan (5-bit IR) and Cortex-M3 (4-bit
IR), against a debug port model written from ARM IHI 0031 (ADIv5)."""

import cocotb

from test import reset
from draw_bench import DrawBench, rng, stack, named, refused
from draw_links import JtagLink, jtag_tap, JTAG_PINS, JTAG_CHANNELS

SIGROK_ID = 'jtag_stm32'
RATE = 24e6
IDCODE = 0x3BA00477
BYPASS, IDCODE_IR, DPACC, APACC, ABORT = 0xF, 0xE, 0xA, 0xB, 0x8
CTRL_STAT, SELECT, RDBUFF = 1, 2, 3            # A[3:2] of the debug port
CSW, TAR, DRW = 0, 1, 3                        # A[3:2] of the AHB access port
POWER = 0x50000000                             # CDBGPWRUPREQ and CSYSPWRUPREQ


def lsb(value, n):
    return [value >> k & 1 for k in range(n)]


def value(bits):
    return sum(v << k for k, v in enumerate(bits))


class Stm32:
    """Both TAPs. The M3 TAP is next to TDO, so its bits come first."""
    ir_length, ir_capture = 9, 0b00001_0001

    def __init__(self):
        self.memory, self.dp, self.ap = {}, {CTRL_STAT: 0, SELECT: 0}, {CSW: 0, TAR: 0}
        self.result, self.log = 0, []

    def reset(self):
        pass

    def capture(self, ir):
        m3 = IDCODE_IR if ir is None else ir & 0xF
        if m3 in (DPACC, APACC, ABORT):
            data = lsb(self.result << 3 | 0b010, 35)
        elif m3 == IDCODE_IR:
            data = lsb(IDCODE, 32)
        else:
            data = [0]
        return data + [0]                       # the bypass bit of the other TAP

    def update(self, ir, bits):
        m3 = ir & 0xF if ir is not None else None
        if m3 not in (DPACC, APACC):
            return
        word = value(bits[:35])
        read, where, data = word & 1, word >> 1 & 3, word >> 3
        self.log.append((m3, read, where, data))
        if m3 == DPACC:
            if read:
                self.result = self.result if where == RDBUFF else self.dp[where]
            else:
                self.dp[where] = data
                if where == CTRL_STAT:          # power is up at once
                    self.dp[where] |= (data & POWER) << 1
        elif where == DRW:
            address = self.ap[TAR]
            if read:
                self.result = self.memory.get(address, 0)
            else:
                self.memory[address] = data
            self.ap[TAR] = address + 4
        elif read:
            self.result = self.ap[where]
        else:
            self.ap[where] = data


def ir(m3):
    return ('ir', lsb(m3, 4) + [1] * 5)         # the boundary scan TAP in BYPASS


def access(read, where, data=0):
    return ('dr', lsb(data << 3 | where << 1 | read, 35) + [0])


def said(kind, read, where, data, previous):
    """The two texts of one 35-bit scan."""
    name = {0: 'Reserved', 1: 'DP CTRL/STAT', 2: 'DP SELECT', 3: 'DP RDBUFF'}[where] \
        if kind == DPACC else '{:02b}'.format(where)
    return ['New transaction: DATA: 0x%x, A: %s, RnW: %s' % (
                data, name, 'Read request' if read else 'Write request'),
            'Previous transaction result: DATA: 0x%x, ACK: OK/FAULT' % previous]


def check(samples, want):
    ann = stack([('jtag', {}), (SIGROK_ID, {})], samples, RATE, JTAG_CHANNELS)
    got = [t for _, t in named(SIGROK_ID, ann, 'command', 'warning')]
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_jtag_stm32_and_negative(dut):
    """IDCODE, power up the debug port, write two words to SRAM and read them
    back, as a debugger does."""
    b, r = DrawBench(dut, await reset(dut)), rng('stm32')
    dev = Stm32()
    cocotb.start_soon(jtag_tap(b, dev))
    link = await JtagLink(b).open(2.5)
    address, data = 0x20000000 + 4 * r.randrange(1 << 12), [r.randrange(1 << 32) for _ in range(2)]
    steps = [(DPACC, 0, CTRL_STAT, POWER), (DPACC, 0, SELECT, 0), (DPACC, 1, CTRL_STAT, 0),
             (APACC, 0, CSW, 0x23000052), (APACC, 0, TAR, address), (APACC, 0, DRW, data[0]),
             (APACC, 0, DRW, data[1]), (APACC, 0, TAR, address), (APACC, 1, DRW, 0),
             (APACC, 1, DRW, 0), (DPACC, 1, RDBUFF, 0)]
    scans = [ir(IDCODE_IR), ('dr', [0] * 33)]
    for kind, read, where, word in steps:
        scans += [ir(kind), access(read, where, word)]
    got = await link.scans(scans)
    assert value(got[1][:32]) == IDCODE
    assert dev.log == steps
    assert [dev.memory[address + 4 * k] for k in range(2)] == data
    results = [value(g[3:35]) for g in got[3::2]]
    assert all(value(g[:3]) == 0b010 for g in got[3::2])
    power = POWER | POWER << 1
    assert results == [0] * 3 + [power] * 6 + data, [hex(v) for v in results]
    want = ['IR: IDCODE', 'IDCODE: 0x3ba00477 (ARM Ltd.: JTAG-DP/JTAG-DP)']
    for (kind, read, where, word), before in zip(steps, results):
        want += ['IR: DPACC' if kind == DPACC else 'IR: APACC'] + said(kind, read, where, word,
                                                                      before)
    samples = b.samples(JTAG_PINS, RATE)
    check(samples, want)
    # The negative controls: a wrong word, and a TDO bit that is wrong on the wire.
    wrong = [t.replace('0x%x,' % data[1], '0x%x,' % (data[1] ^ 0x100)) for t in want]
    assert wrong != want
    dut._log.info(refused(check, samples, wrong))
    rise = [t for t, v in b.edges(JTAG_PINS[0]) if v][-20]
    dut._log.info(refused(check, b.samples(JTAG_PINS, RATE,
                                           flip=[(JTAG_PINS[3], rise - 0.1, rise + 0.1)]), want))
