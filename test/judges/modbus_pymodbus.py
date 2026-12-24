#!/usr/bin/env python3
"""pymodbus as the judge of programs/modbus, at 19200 bit/s, 8E1.

    python3 test/judges/modbus_pymodbus.py

1. The chip is the server: pymodbus's client reads and writes registers. The
   client's bytes go onto the chip's RX pin, the chip's TX pin is read back.
2. The chip is the client: pymodbus's server answers the chip's requests.

The bytes pass between pymodbus and the pins over a pseudo-terminal, so
pymodbus sees bytes and not their timing or parity (Linux has no parity on a
pseudo-terminal). The bridge here makes the character
format and the silences, and checks them on the chip's side. The register map
behind the chip is host software, a few lines below.

Controls: a damaged byte in each direction, and a sender with one wrong word,
its CRC polynomial. SEED picks other messages.
"""

import asyncio
import logging
import os
import select
import sys
import threading
import time
import tty
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'realrate'))
from board import Board, asm, build, out, rng, ui, ROOT  # noqa: E402

import pymodbus  # noqa: E402
from pymodbus.client import ModbusSerialClient  # noqa: E402
from pymodbus.exceptions import ModbusException  # noqa: E402
from pymodbus.server import ModbusSerialServer  # noqa: E402
from pymodbus.simulator import DataType, SimData, SimDevice  # noqa: E402

BIT = 1e6 / 19200
CHAR = 11 * BIT
RX, LINE, DE = ui(0), out(0), out(1)
BUF, REPLY = 0x200, 0x280       # word addresses of the two messages
UNIT = 17
logging.getLogger('pymodbus').setLevel(logging.CRITICAL)


class Chip:
    """programs/modbus on two engines, and the wire next to it."""

    def __init__(self, change=None):
        self.b = b = Board()
        b.drive(RX, 1)
        tx = b.load(0, 'modbus/modbus_tx.cham', BIT / 16, outs=[LINE, DE], change=change)
        b.load(1, 'modbus/modbus_rx.cham', BIT / 16, base=len(tx.words), ins=[RX])
        b.start(0, 1)
        self.post()
        b.wait_us(5 * CHAR)
        self.gap = []           # silence before each frame the chip sent, in characters
        self.quiet = b.begin    # end of the last frame on either line

    def post(self):
        self.b.put(1, [BUF])

    def hear(self, data):
        """Bytes for the chip's RX pin. Returns (status, message without CRC)."""
        levels = []
        for v in data:
            bits = [0] + [v >> k & 1 for k in range(8)]
            levels += bits + [sum(bits) % 2, 1]
        pulses = []
        for v in levels:
            if pulses and pulses[-1][0] == v:
                pulses[-1][1] += BIT
            else:
                pulses.append([v, BIT])
        self.quiet = self.b.play(RX, pulses)
        self.b.wait_us(self.quiet - self.b.us())
        got = self.b.get(1, 1, 10 * CHAR)
        if not got:
            return None, b''
        self.post()
        n = got[0] & 0xFFFF
        words = self.b.read(BUF, (n + 3) // 4)
        return got[0] >> 16, b''.join(w.to_bytes(4, 'little') for w in words)[:n - 2]

    def say(self, data):
        """The chip sends a message. Returns the bytes on its TX pin."""
        b, start = self.b, self.b.us()
        b.write(REPLY, [int.from_bytes(data[k:k + 4], 'little') for k in range(0, len(data), 4)])
        b.put(0, [REPLY | len(data) << 16])
        b.wait_us((len(data) + 10) * CHAR)
        edges, got, busy = b.edges(LINE, start), [], start
        levels = lambda t: [v for x, v in edges if x <= t][-1]  # noqa: E731
        for x, v in edges[1:]:
            if v or x < busy:
                continue
            bits = [levels(x + (k + 0.5) * BIT) for k in range(11)]
            assert bits[10] == 1 and sum(bits[1:10]) % 2 == 0, 'parity or stop bit'
            if got:
                assert x - busy < 1.5 * CHAR, 'a pause inside the frame'
            else:
                self.gap.append((x - self.quiet) / CHAR)
            busy = x + 10.9 * BIT
            got.append(sum(v << k for k, v in enumerate(bits[1:9])))
        self.quiet = busy + 0.1 * BIT
        return bytes(got)


class Port:
    """A pseudo-terminal: pymodbus opens .name, the bridge has the other end."""

    def __init__(self):
        self.fd, self.peer = os.openpty()
        tty.setraw(self.fd)
        tty.setraw(self.peer)
        self.name = os.ttyname(self.peer)

    def read(self, timeout):
        """One message: what arrives until the port is quiet for 50 ms."""
        data = b''
        while select.select([self.fd], [], [], 0.05 if data else timeout)[0]:
            data += os.read(self.fd, 512)
        return data

    def write(self, data):
        os.write(self.fd, data)


def device(regs, request):
    """The host software of the server: functions 3, 6 and 16."""
    unit, code = request[:2]
    if unit != UNIT:
        return None
    at, n = request[2] << 8 | request[3], request[4] << 8 | request[5]
    if code == 3 and at + n <= len(regs):
        return bytes([unit, code, 2 * n]) + b''.join(v.to_bytes(2, 'big') for v in regs[at:at + n])
    if code == 6:
        regs[at] = n
        return request
    if code == 16:
        regs[at:at + n] = [int.from_bytes(request[7 + 2 * k:9 + 2 * k], 'big') for k in range(n)]
        return request[:6]
    return bytes([unit, code | 0x80, 2])


def as_server():
    lines, r = [], rng('modbus server')
    poly = next(k for k, w in enumerate(asm.assemble_file(
        os.path.join(ROOT, 'programs/modbus/modbus_tx.cham'))[0].words) if w & 0xFFFF == 0xA001)

    def session(name, calls, fault=None, change=None):
        """`calls` on pymodbus's client against a fresh chip."""
        chip, port, regs = Chip(change), Port(), [r.randrange(65536) for _ in range(40)]
        stop = threading.Event()
        status = []

        def bridge():
            while not stop.is_set():
                request = port.read(0.05)
                if not request:
                    continue
                if fault == 'request':
                    request = bytes([request[0], request[1], request[2], request[3] ^ 4]) \
                        + request[4:]
                s, message = chip.hear(request)
                status.append(s)
                if s == 0 and (answer := device(regs, message)):
                    sent = chip.say(answer)
                    if fault == 'reply':
                        sent = sent[:3] + bytes([sent[3] ^ 1]) + sent[4:]
                    port.write(sent)
        thread = threading.Thread(target=bridge)
        thread.start()
        client = ModbusSerialClient(port.name, baudrate=19200,
                                    timeout=1.5 if fault or change else 20, retries=0)
        assert client.connect()
        try:
            calls(client, regs, status)
        finally:
            client.close()
            stop.set()
            thread.join()
            chip.b.close()
        assert all(g >= 3.5 for g in chip.gap), chip.gap
        return chip

    def good(client, regs, status):
        for _ in range(3):
            n = r.randrange(1, 12)
            at = r.randrange(40 - n)
            got = client.read_holding_registers(at, count=n, device_id=UNIT)
            lines.append((not got.isError() and got.registers == regs[at:at + n],
                          f'client reads {n} registers at {at}: the values of the chip'))
            value = r.randrange(65536)
            got = client.write_register(at, value, device_id=UNIT)
            lines.append((not got.isError() and regs[at] == value,
                          f'client writes {value:#06x} to register {at}'))
            values = [r.randrange(65536) for _ in range(n)]
            got = client.write_registers(at, values, device_id=UNIT)
            lines.append((not got.isError() and regs[at:at + n] == values,
                          f'client writes {n} registers at {at}'))
        got = client.read_holding_registers(35, count=20, device_id=UNIT)
        lines.append((got.isError() and got.exception_code == 2,
                      'client gets the exception for a wrong address'))
        assert set(status) == {0}, status

    def refused(text):
        def calls(client, regs, status):
            try:
                got = client.read_holding_registers(3, count=4, device_id=UNIT)
                lines.append((False, f'control: {text}: the client took {got}'))
            except ModbusException as error:
                lines.append((True, f'control: {text}: client says "{error}"'[:150]))
            if 'request' in text:
                lines.append((status == [1], f'control: {text}: chip reports status {status}'))
        return calls
    chip = session('good', good)
    lines.append((True, f'silence before a reply: {min(chip.gap):.1f} characters or more'))
    session('bad reply', refused('one bit flipped in the reply'), fault='reply')
    session('bad request', refused('one bit flipped in the request'), fault='request')
    session('bad program', refused('sender with one wrong word, the CRC polynomial'),
            change={poly: wrong(poly)})
    return lines


def wrong(k):
    words = asm.assemble_file(os.path.join(ROOT, 'programs/modbus/modbus_tx.cham'))[0].words
    return words[k] ^ 0x0800        # 0xA001 -> 0xA801


def as_client():
    lines, r, port = [], rng('modbus client'), Port()
    start = [r.randrange(65536) for _ in range(40)]
    loop = asyncio.new_event_loop()
    ready = threading.Event()

    async def serve():
        server = ModbusSerialServer(SimDevice(UNIT, simdata=[SimData(
            0, values=start, datatype=DataType.REGISTERS)]), port=port.name, baudrate=19200)
        await server.serve_forever(background=True)
        ready.set()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    asyncio.run_coroutine_threadsafe(serve(), loop).result(10)
    regs = list(start)
    chip = Chip()

    def ask(text, message, fault=False):
        """The chip sends a request and receives the answer of pymodbus."""
        sent = chip.say(bytes(message))
        if fault:
            sent = sent[:-1] + bytes([sent[-1] ^ 1])
        port.write(sent)
        answer = port.read(1.5)
        return chip.hear(answer) if answer else None

    def two(v):
        return [v >> 8, v & 255]
    for _ in range(3):
        n = r.randrange(1, 12)
        at = r.randrange(40 - n)
        got = ask('read', [UNIT, 3, *two(at), *two(n)])
        want = bytes([UNIT, 3, 2 * n]) + b''.join(v.to_bytes(2, 'big') for v in regs[at:at + n])
        lines.append((got == (0, want), f'chip reads {n} registers at {at} from the server'))
        values = [r.randrange(65536) for _ in range(n)]
        got = ask('write', [UNIT, 16, *two(at), *two(n), 2 * n, *(b for v in values for b in two(v))])
        regs[at:at + n] = values
        lines.append((got == (0, bytes([UNIT, 16, *two(at), *two(n)])),
                      f'chip writes {n} registers at {at}'))
        value = r.randrange(65536)
        regs[at] = value
        got = ask('one', [UNIT, 6, *two(at), *two(value)])
        lines.append((got == (0, bytes([UNIT, 6, *two(at), *two(value)])),
                      f'chip writes {value:#06x} to register {at}'))
    got = ask('read', [UNIT, 3, 0, 0, 0, 40])
    lines.append((got is not None and got[1][3:] == b''.join(v.to_bytes(2, 'big') for v in regs),
                  'chip reads all 40 registers back'))
    got = ask('bad', [UNIT, 6, 0, 1, 0x12, 0x34], fault=True)
    lines.append((got is None, 'control: a wrong CRC: the server does not answer'))
    got = ask('read', [UNIT, 3, 0, 1, 0, 1])
    lines.append((got == (0, bytes([UNIT, 3, 2, *two(regs[1])])),
                  'control: and register 1 has kept its value'))
    lines.append((min(chip.gap) >= 3.5, f'silence before a request: {min(chip.gap):.1f} '
                  'characters or more'))
    chip.b.close()
    loop.call_soon_threadsafe(loop.stop)
    return lines


def main():
    start = time.time()
    build()
    print('judge: pymodbus', pymodbus.__version__)
    with ThreadPoolExecutor(2) as pool:
        jobs = [pool.submit(as_server), pool.submit(as_client)]
        lines = [line for job in jobs for line in job.result()]
    for ok, text in lines:
        print('ok  ' if ok else 'FAIL', text)
    failed = sum(not ok for ok, _ in lines)
    print('FAIL' if failed else 'PASS', f'{failed} wrong, {time.time() - start:.0f} s')
    return bool(failed)


if __name__ == '__main__':
    sys.exit(main())
