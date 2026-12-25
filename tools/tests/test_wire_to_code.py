"""The debugger that joins a bus and a processor (demos/wire-to-code), packet by
packet. OpenOCD and the bus are stand-ins here; run.sh has the real ones."""

import asyncio
import os
import sys

import pytest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path.insert(0, os.path.join(ROOT, 'demos', 'wire-to-code'))
import debugger  # noqa: E402
from test_reverse import A, B, Bus, byte  # noqa: E402

LIMIT = 'c0500020'
STACK, DATA = 0x3F80, 0x240
SYMBOLS = {'__data_start': DATA, '__bss_end': DATA + 8, '__stack_top': 0x4000}


class OpenOcd:
    """A core that runs until something stops it."""

    def __init__(self, deaf=0):
        self.heard, self.deaf, self.running = [], deaf, False
        self.pc, self.memory = 0x100, bytearray(0x4000)

    async def serve(self, reader, writer):
        self.writer = writer
        while c := await reader.read(1):
            if c == b'\x03':
                self.heard.append('interrupt')
                if self.deaf:
                    self.deaf -= 1          # as OpenOCD when its keep-alive is on the way
                elif self.running:
                    self.stop('T02')
            elif c == b'$':
                p = (await reader.readuntil(b'#'))[:-1].decode()
                await reader.readexactly(2)
                writer.write(b'+')
                self.heard.append(p)
                self.answer(p)

    def stop(self, reply):
        self.running = False
        self.writer.write(debugger.packet(reply))

    def answer(self, p):
        if p == 'c':
            self.running = True
            self.writer.write(debugger.packet('O'))     # the keep-alive
        elif p == 's':
            self.pc += 2
            self.writer.write(debugger.packet('T05'))
        else:
            reply = 'OK'
            if p == 'g':
                registers = [0] * 33
                registers[2], registers[32] = STACK, self.pc
                reply = b''.join(r.to_bytes(4, 'little') for r in registers).hex()
            elif p[0] == 'm':
                address, size = (int(n, 16) for n in p[1:].split(','))
                reply = self.memory[address:address + size].hex()
            elif p.startswith('qSupported'):
                reply = 'PacketSize=4000;QStartNoAckMode+;vContSupported+;qXfer:memory-map:read-'
            self.writer.write(debugger.packet(reply))


class Gdb:
    def __init__(self, reader, writer, bus, stub, cpu):
        self.reader, self.writer = reader, writer
        self.bus, self.stub, self.cpu = bus, stub, cpu

    def tell(self, p):
        self.writer.write(debugger.packet(p))

    async def hear(self):
        while True:
            assert await asyncio.wait_for(self.reader.readuntil(b'$'), 3)
            p = (await asyncio.wait_for(self.reader.readuntil(b'#'), 3))[:-1].decode()
            await self.reader.readexactly(2)
            self.writer.write(b'+')
            if p[:1] != 'O' or p == 'OK':
                return p

    async def ask(self, p):
        self.tell(p)
        return await self.hear()

    async def names(self):
        """What GDB does when it has loaded the symbols."""
        p = await self.ask('qSymbol::')
        while p != 'OK':
            name = p[8:]
            p = await self.ask('qSymbol:%x:%s' % (SYMBOLS[bytes.fromhex(name).decode()], name))

    async def arrive(self, event):
        """The bus holds a byte."""
        await asyncio.sleep(.02)
        self.bus.pending = event
        self.stub.frozen()


def session(test, events=(), deaf=0):
    async def main():
        debugger.AGAIN = .1
        bus, cpu = Bus(events), OpenOcd(deaf)
        bus.clock, bus.call = 0, lambda command: ''
        ocd = await asyncio.start_server(cpu.serve, '127.0.0.1', 0)
        stub = debugger.Debugger(bus, ocd.sockets[0].getsockname()[1], lambda *a: None)
        server = await asyncio.start_server(stub.serve, '127.0.0.1', 0)
        reader, writer = await asyncio.open_connection(*server.sockets[0].getsockname())
        await test(Gdb(reader, writer, bus, stub, cpu))
        writer.close()
        await asyncio.sleep(.02)
    asyncio.run(main())


def test_a_byte_halts_the_processor_and_gdb_hears_of_one_stop():
    async def run(gdb):
        assert await gdb.ask('Z3,%s,1' % LIMIT) == 'OK'
        gdb.tell('c')
        await gdb.arrive(byte(A, 21, read=True))
        assert await gdb.hear() == 'T05rwatch:%s;' % LIMIT
        assert gdb.bus.pending and not gdb.cpu.running
        assert await gdb.ask('m%s,1' % LIMIT) == '15'
    session(run)


@pytest.mark.parametrize('past', ['s', 'c'])
def test_gdb_steps_past_the_watchpoint_and_the_byte_stays(past):
    """It removes the watchpoint first. On RISC-V it uses a breakpoint and `c`."""
    async def run(gdb):
        await gdb.ask('Z3,%s,1' % LIMIT)
        gdb.tell('c')
        await gdb.arrive(byte(A, 21, read=True))
        await gdb.hear()
        await gdb.ask('z3,%s,1' % LIMIT)
        heard = len(gdb.cpu.heard)
        assert await gdb.ask(past) == 'T05'
        assert gdb.bus.pending and gdb.cpu.heard[heard:] == []      # nothing moved
        assert await gdb.ask('M%s,1:50' % LIMIT) == 'OK'
        gdb.tell('c')                       # this one is meant
        await asyncio.sleep(.05)
        assert not gdb.bus.pending and gdb.cpu.running
        assert gdb.bus.history.event(0).value == 80
    session(run)


@pytest.mark.parametrize('deaf', [0, 1, 3])
def test_an_interrupt_that_openocd_misses_is_repeated(deaf):
    async def run(gdb):
        await gdb.ask('Z2,%s,1' % LIMIT)
        gdb.tell('c')
        await gdb.arrive(byte(A, 21))
        assert await gdb.hear() == 'T05watch:%s;' % LIMIT
        await asyncio.sleep(.3)             # and not once more
        assert gdb.cpu.heard.count('interrupt') == deaf + 1
    session(run, deaf=deaf)


def test_a_breakpoint_wins_and_the_byte_comes_next():
    async def run(gdb):
        await gdb.ask('Z3,%s,1' % LIMIT)
        gdb.tell('c')
        await asyncio.sleep(.02)
        gdb.cpu.stop('T05')                 # an ordinary breakpoint ...
        gdb.bus.pending = byte(A, 21, read=True)
        assert await gdb.hear() == 'T05'
        assert gdb.bus.pending
        assert await gdb.ask('c') == 'T05rwatch:%s;' % LIMIT
    session(run)


def test_ctrl_c_is_not_taken_for_a_byte():
    async def run(gdb):
        gdb.tell('c')
        await asyncio.sleep(.02)
        gdb.writer.write(b'\x03')
        assert await gdb.hear() == 'T02'
    session(run)


def test_the_past_has_its_own_registers_and_memory():
    async def run(gdb):
        assert bytes.fromhex(await gdb.ask('qRcmd,' + b'record writes'.hex())).startswith(b'GDB has no symbols')
        await gdb.names()
        await gdb.ask('qRcmd,' + b'record writes'.hex())
        await gdb.ask('Z3,%s,1' % LIMIT)
        gdb.tell('c')
        for pc, value in ((0x200, 80), (0x300, 21)):            # two writes, only recorded
            await gdb.arrive(byte(B, 7, read=True))             # not a write: passes
            assert not gdb.bus.pending
            gdb.cpu.pc, gdb.cpu.memory[DATA], gdb.cpu.memory[STACK] = pc, value, value + 1
            await gdb.arrive(byte(A, value))
            await asyncio.sleep(.1)
            assert not gdb.bus.pending and gdb.cpu.running
        gdb.cpu.pc, gdb.cpu.memory[DATA] = 0x400, 99
        await gdb.arrive(byte(A, 21, read=True))
        assert (await gdb.hear()).startswith('T05rwatch')
        assert await gdb.ask('m240,1') == '63'
        await gdb.ask('z3,%s,1' % LIMIT)
        await gdb.ask('s')
        await gdb.ask('Z2,%s,1' % LIMIT)
        assert await gdb.ask('bc') == 'T05watch:%s;' % LIMIT
        assert (await gdb.ask('g'))[32 * 8:] == '00030000'
        assert await gdb.ask('p20') == '00030000'
        assert await gdb.ask('m240,1') == '15' and await gdb.ask('m3f80,1') == '16'
        assert await gdb.ask('m1000,4') == 'E01'                # never recorded
        assert await gdb.ask('m100,4') == '00000000'            # code, which does not change
        assert (await gdb.ask('M240,1:00')).startswith('E.')
        assert await gdb.ask('bs') == 'T05'                     # a read, not recorded
        assert await gdb.ask('p20') == '000048c0' and await gdb.ask('p2') == 'xxxxxxxx'
        assert await gdb.ask('m240,1') == 'E01'
        assert await gdb.ask('bc') == 'T05watch:%s;' % LIMIT
        assert (await gdb.ask('P20=00000000')).startswith('E.')
        assert gdb.bus.pending                                  # and the live byte still waits
    session(run)


def test_only_what_it_can_do_is_offered():
    async def run(gdb):
        offered = (await gdb.ask('qSupported:multiprocess+')).split(';')
        assert not [f for f in offered if f.startswith(('QStartNoAck', 'vCont'))]
        assert {'ReverseContinue+', 'ReverseStep+', 'PacketSize=4000'} <= set(offered)
        assert await gdb.ask('vCont?') == ''
    session(run)


def test_a_binary_write_on_the_wire():
    async def run(gdb):
        await gdb.ask('Z3,%s,1' % LIMIT)
        gdb.tell('c')
        await gdb.arrive(byte(A, 21, read=True))
        await gdb.hear()
        for sent, value in ((b'P', 80), (b'}\x03', 0x23), (b'}\x5d', 0x7D)):
            body = b'X%s,1:' % LIMIT.encode() + sent
            gdb.writer.write(b'$' + body + b'#%02x' % (sum(body) & 255))
            assert await gdb.hear() == 'OK' and gdb.bus.pending.value == value
    session(run)
