"""Modbus RTU client and server through the Tiny Tapeout pins (sealed
list #18). 8E1 at 937.5 kbit/s, which is 49 times 19200 bit/s, with the
silences of the standard counted in characters."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'modbus'
FOLDER = os.path.join(ROOT, 'programs', 'modbus')
BIT = 64                       # clocks: 16 ticks of one slot (DIV = 1.0)
CHAR = 11 * BIT
TX, RX = 0, 1                  # engines
TX_BASE, RX_BASE = 0x000, 0x040
TX_BUF, RX_BUF = 0x100, 0x140  # 64 words for each of two frames

CRC_BAD, PARITY, STOP, GAP, SHORT = 1, 2, 4, 8, 16


def crc16(data):
    """Modbus over Serial Line V1.02, section 6.2.2: bytes low, high."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = crc >> 1 ^ (0xA001 if crc & 1 else 0)
    return [crc & 0xFF, crc >> 8]


def pack(data):
    return [int.from_bytes(bytes(data[k:k + 4]), 'little') for k in range(0, len(data), 4)]


class Bench:
    def __init__(self, dut):
        self.dut = dut
        self.samples = []      # bit 0: ui_in[0] (chip RX), bit 1: chip TX, bit 2: DE

    async def start(self, engines):
        dut = self.dut
        self.spi = spi = await reset(dut)
        spi._pin(0, 1)
        await spi.write(host.xbar_in_addr(RX), [host.input_selects([host.in_pin_ui(0)])])
        for e, name, base in ((TX, 'modbus_tx.cham', TX_BASE),
                              (RX, 'modbus_rx.cham', RX_BASE)):
            if e not in engines:
                continue
            prog = asm.assemble_file(os.path.join(FOLDER, name), base)[0]
            await spi.write(prog.base, prog.words)
            await spi.write(host.engine_addr(e, host.CFG0),
                            host.cfg_words(prog.config(), 0x100))
            await spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_START])
        await ClockCycles(dut.clk, 60)
        self.recorder = cocotb.start_soon(self._record())
        self.buffers = []
        self.next_buffer = 0

    async def _record(self):
        while True:
            await FallingEdge(self.dut.clk)
            # Bit by bit: MISO is X while the host interface reads ahead into
            # a memory word nothing has written.
            out = self.dut.uo_out.value
            self.samples.append(self.spi.ui & 1 | int(out[0]) << 1 | int(out[1]) << 2)

    async def send(self, data, slot=0):
        """Chip: queue one frame; the engine adds the CRC."""
        addr = TX_BUF + 32 * slot
        await self.spi.write(addr, pack(data))
        await self.spi.write(host.engine_addr(TX, host.TX_FIFO), [addr | len(data) << 16])

    async def post(self):
        """Chip: give the receiver an empty buffer."""
        addr = RX_BUF + 64 * self.next_buffer
        self.next_buffer ^= 1
        self.buffers.append(addr)
        await self.spi.write(host.engine_addr(RX, host.TX_FIFO), [addr])

    async def receive(self):
        """Chip: wait for a frame; (status, bytes)."""
        for _ in range(40):
            level = await self.spi.read(host.engine_addr(RX, host.FIFO_STATUS))
            if level[0] >> 2 & 3:
                break
        else:
            raise AssertionError('no frame')
        word = (await self.spi.read(host.engine_addr(RX, host.RX_FIFO)))[0]
        n, status = word & 0xFFFF, word >> 16
        words = await self.spi.read(self.buffers.pop(0), (n + 3) // 4)
        return status, list(b''.join(w.to_bytes(4, 'little') for w in words)[:n])

    async def drive(self, data, scale=1.0, bad_parity=None, bad_stop=None,
                    gap_after=None, gap=0.0, silence=3.5):
        """The other device sends `data` on ui_in[0]. `gap` characters of
        silence follow byte number `gap_after`; `silence` follows the last."""
        at = done = 0.0
        for n, byte in enumerate(data):
            bits = [0] + [byte >> k & 1 for k in range(8)]
            bits += [sum(bits) % 2 ^ (n == bad_parity), int(n != bad_stop)]
            idle = silence if n == len(data) - 1 else gap if n == gap_after else 0
            for level, length in [(b, 1) for b in bits] + [(1, 11 * idle)]:
                self.spi._pin(0, level)
                at += length * BIT * scale
                clocks = round(at - done)
                done += clocks
                if clocks:
                    await ClockCycles(self.dut.clk, clocks)

    def annotations(self, client_bit, server_bit):
        """sigrok: uart, then modbus. Returns {'cs': [...], 'sc': [...]} with
        the texts of each direction, and the UART errors."""
        cls = oracle.get_decoder(SIGROK_ID)
        uart = oracle.decode('uart', self.samples, CLOCK_HZ,
                             {'rx': server_bit, 'tx': client_bit},
                             {'baudrate': CLOCK_HZ / BIT, 'parity': 'even'})
        texts = {'cs': [], 'sc': []}
        for _, _, (ann, text) in oracle.decode_stacked(SIGROK_ID, uart, annotations=True):
            name = cls.annotations[ann][0]
            if name[:2] in texts:
                texts[name[:2]].append((name[3:], text[0]))
        errors = [d for _, _, d in uart
                  if d[0] in ('PARITYBIT ERROR', 'PARITY ERROR', 'INVALID STOPBIT',
                              'INVALID STARTBIT')
                  or d[0] == 'FRAME' and not d[2][1]]
        return texts, errors


def characters(line):
    """(start, byte, parity ok, stop) of every 8E1 character on a line, by
    mid-bit sampling."""
    out, k = [], 1
    while k < len(line):
        if line[k - 1] and not line[k]:
            bits = [line[min(k + BIT * n + BIT // 2, len(line) - 1)] for n in range(11)]
            assert bits[0] == 0, 'glitch'
            out.append((k, sum(b << i for i, b in enumerate(bits[1:9])),
                        sum(bits[1:10]) % 2 == 0, bits[10]))
            k += 10 * BIT + BIT // 2
        k += 1
    return out


def frames(samples):
    """The chip's frames: characters grouped by silence, with every rule of
    the standard checked. Returns the bytes of each frame."""
    line = [s >> 1 & 1 for s in samples]
    enable = [s >> 2 & 1 for s in samples]
    groups = []
    for start, byte, parity, stop in characters(line):
        assert parity and stop, 'character format'
        idle = start - groups[-1][-1][0] - CHAR if groups else None
        assert idle is None or idle >= 0
        if idle is None or idle > 1.5 * CHAR:
            assert idle is None or idle >= 3.5 * CHAR, idle / CHAR
            groups.append([])
        groups[-1].append((start, byte))
    # Driver enable: from before the first start bit to after the last stop.
    up = [k for k in range(1, len(enable)) if enable[k] > enable[k - 1]]
    down = [k for k in range(1, len(enable)) if enable[k] < enable[k - 1]]
    assert len(up) == len(down) == len(groups)
    for u, d, group in zip(up, down, groups):
        assert u <= group[0][0] - BIT // 2
        assert 0 <= d - (group[-1][0] + CHAR) <= BIT, 'enable held too long or short'
    # Bit edges sit on the bit grid of their character.
    for group in groups:
        for start, _ in group:
            for k in range(start + 1, start + CHAR):
                if line[k] != line[k - 1]:
                    assert abs((k - start + BIT // 2) % BIT - BIT // 2) <= 1
    return [[b for _, b in g] for g in groups]


@cocotb.test(skip=oracle is None)
async def chip_modbus_client_and_server(dut):
    """The chip as client reads two registers; then the chip as server
    answers a write and a request it must refuse. The same two programs run
    in both roles."""
    b = Bench(dut)
    await b.start((TX, RX))

    # Client: read holding registers 0x006B and 0x006C of server 0x11.
    request, reply = [0x11, 3, 0, 0x6B, 0, 2], [0x11, 3, 4, 0xAE, 0x41, 0x56, 0x52]
    await b.post()
    await b.send(request)
    await ClockCycles(dut.clk, 9 * CHAR + 4 * CHAR)
    await b.drive(reply + crc16(reply))
    assert await b.receive() == (0, reply + crc16(reply))
    assert frames(b.samples) == [request + crc16(request)]
    texts, errors = b.annotations(client_bit=1, server_bit=0)
    assert not errors
    assert texts['cs'] == [('server-id', 'Slave ID: 17'),
                           ('function', 'Function 3: Read Holding Registers'),
                           ('address', 'Start at address 0x6B / 30108'),
                           ('length', 'Read 2 units of data'),
                           ('crc', 'CRC correct')]
    assert texts['sc'] == [('server-id', 'Slave ID: 17'),
                           ('function', 'Function 3: Read Holding Registers'),
                           ('length', 'Byte count: 4'),
                           ('data', '0xAE41 / 44609'), ('data', '0x5652 / 22098'),
                           ('crc', 'CRC correct')]

    # Server 5: a write to register 0x10 is echoed, coils do not exist.
    b.samples.clear()
    registers = {}
    want = []
    for query in ([5, 6, 0, 0x10, 0xBE, 0xEF], [5, 1, 0, 0, 0, 8]):
        await b.post()
        await ClockCycles(dut.clk, BIT)          # the buffer comes a bit ahead
        await b.drive(query + crc16(query))
        status, got = await b.receive()
        assert (status, got) == (0, query + crc16(query))
        if got[1] == 6:
            registers[got[2] << 8 | got[3]] = got[4] << 8 | got[5]
            answer = got[:-2]
        else:
            answer = [got[0], got[1] | 0x80, 1]    # illegal function
        want.append(answer + crc16(answer))
        await b.send(answer)
        await ClockCycles(dut.clk, len(want[-1]) * CHAR + 4 * CHAR)
    assert registers == {0x10: 0xBEEF}
    assert frames(b.samples) == want
    texts, errors = b.annotations(client_bit=0, server_bit=1)
    assert not errors
    assert texts['sc'] == [('server-id', 'Slave ID: 5'),
                           ('function', 'Function 6: Write Single Register'),
                           ('address', 'Address 0x10 / 30016'),
                           ('data', 'Register Value 0xBEEF / 48879'),
                           ('crc', 'CRC correct'),
                           ('server-id', 'Slave ID: 5'),
                           ('function', 'Error for function 1: Read Coils'),
                           ('data', 'Error 1: Illegal Function'),
                           ('crc', 'CRC correct')]
    assert [t for t in texts['cs'] if t[0] == 'crc'] == [('crc', 'CRC correct')] * 2


@cocotb.test(skip=oracle is None)
async def chip_modbus_tx_queued_negative(dut):
    """Two frames queued together keep 3.5 characters apart. Then one bit of
    the recorded line is flipped: sigrok and the parity check report it."""
    b = Bench(dut)
    await b.start((TX,))
    rng = random.Random(18)
    values = [rng.randrange(0x10000) for _ in range(2)]
    first = [rng.randrange(1, 248), 16, 0, rng.randrange(256), 0, 2, 4]
    for v in values:
        first += [v >> 8, v & 0xFF]
    second = [rng.randrange(1, 248), 7]          # an odd word and a short frame
    await b.spi.write(TX_BUF, pack(first))
    await b.spi.write(TX_BUF + 32, pack(second))
    await b.spi.write(host.engine_addr(TX, host.TX_FIFO),
                      [TX_BUF | len(first) << 16, (TX_BUF + 32) | len(second) << 16])
    await ClockCycles(dut.clk, 23 * CHAR)
    b.recorder.cancel()
    assert frames(b.samples) == [first + crc16(first), second + crc16(second)]
    texts, errors = b.annotations(client_bit=1, server_bit=0)
    assert not errors
    data = [('data', 'Value 0x%X' % v) for v in first[7:]]
    assert texts['cs'] == [('server-id', 'Slave ID: %d' % first[0]),
                           ('function', 'Function 16: Write Multiple Registers'),
                           ('address', 'Start at address 0x%X / %d' % (first[3], 30001 + first[3])),
                           ('length', 'Write 2 Registers'), ('length', 'Byte count: 4'),
                           *data, ('crc', 'CRC correct'),
                           ('server-id', 'Slave ID: %d' % second[0]),
                           ('function', 'Function 7: Read Exception Status'),
                           ('crc', 'CRC correct')]

    start = characters([s >> 1 & 1 for s in b.samples])[8][0]
    for k in range(start + 3 * BIT, start + 4 * BIT):   # data bit 2 of byte 8
        b.samples[k] ^= 2
    texts, errors = b.annotations(client_bit=1, server_bit=0)
    assert errors, 'sigrok saw no parity error'
    assert any(kind == 'error' and text.startswith('CRC should be')
               for kind, text in texts['cs']), texts['cs']
    try:
        frames(b.samples)
    except AssertionError:
        pass
    else:
        assert False, 'the frame check passed a flipped bit'


@cocotb.test(skip=oracle is None)
async def chip_modbus_rx_negative(dut):
    """Every kind of bad frame gets its status bit, and the good frame right
    behind it (3.5 characters, 2% fast or slow) is read. sigrok sees the same
    bad CRC and parity."""
    b = Bench(dut)
    await b.start((RX,))
    await b.post()
    rng = random.Random(81)

    def message():
        data = [rng.randrange(1, 248), 6] + [rng.randrange(256) for _ in range(4)]
        return data + crc16(data)

    await ClockCycles(dut.clk, 4 * CHAR)         # the first silent interval
    flipped = message()
    flipped[4] ^= 0x20
    cases = [(flipped, {}, CRC_BAD),
             (message(), {'scale': 1.02}, 0),
             (message(), {'bad_parity': 3}, PARITY),
             (message(), {'scale': 0.98, 'gap_after': 2, 'gap': 1.4}, 0),
             (message(), {'gap_after': 4, 'gap': 2.0}, GAP),
             (message()[:3], {}, SHORT | CRC_BAD),
             (message(), {'bad_stop': 7}, STOP),
             (message(), {}, 0)]
    got = []

    async def host_side():
        await b.post()
        for k in range(len(cases)):
            got.append(await b.receive())
            if k < len(cases) - 2:
                await b.post()

    reader = cocotb.start_soon(host_side())
    for data, faults, _ in cases:
        await b.drive(data, **faults)
    await reader
    assert [(s, d) for s, d in got] == [(s, d) for d, _, s in cases], got

    texts, errors = b.annotations(client_bit=0, server_bit=1)
    verdicts = [t for t in texts['cs'] if t[0] in ('crc', 'error')]
    assert [v[0] for v in verdicts[:3]] == ['error', 'crc', 'crc'], verdicts
    assert verdicts[0][1].startswith('CRC should be')
    assert errors, 'sigrok saw no parity or stop bit error'
