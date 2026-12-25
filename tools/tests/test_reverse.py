"""GDB's reverse commands on a bus (demos/breakpoints): the history, the stub
packet by packet, a real GDB if there is one, and how the bench fills the
history. The bus is a stand-in here; run.sh has the chip."""

import asyncio
import os
import random
import shutil
import sys
import time

import pytest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path.insert(0, os.path.join(ROOT, 'demos', 'breakpoints'))
import bench as i2c  # noqa: E402
from gdbstub import PAST, Stub  # noqa: E402
from history import KEEP, Gap, History  # noqa: E402

from chameleon import asm, host, wirebreak  # noqa: E402

A, B = 0x500020, 0x480000


def byte(address, value, read=False, original=None):
    b = i2c.Byte(address >> 16, read, address & 0xFF if address >> 16 == 0x50 else 0,
                 address & 0xFF, value, 0)
    b.original = value if original is None else original
    assert b.address == address
    return b


# The history ----------------------------------------------------------------

@pytest.mark.parametrize('seed', range(20))
def test_values_are_what_a_walk_from_the_start_finds(seed):
    """Against a list that keeps everything and searches it from the end."""
    rng, history, every = random.Random(seed), History(keep=40), []
    places = [A, A + 1, B, B + 1]
    for _ in range(rng.randrange(1, 150)):
        kind = rng.random()
        if kind < .05:
            event = Gap()
        else:
            event = byte(rng.choice(places), rng.randrange(256), rng.random() < .5)
        if kind > .97:
            sure = rng.randrange(len(every) + 1)
            history.lost_since(sure)
            del every[max(sure, history.first):]
            event = Gap()
        else:
            history.add(event)
        every.append(event)
        assert history.end == len(every) and history.end - history.first <= 40
    for n in range(history.first, history.end + 1):
        for place in places:
            want = None
            for event in every[:n]:
                if isinstance(event, Gap):
                    want = None
                elif event.address == place:
                    want = event.value
            assert history.value(place, n) == want
        assert history.number(n) == n + 1 - sum(isinstance(e, Gap) for e in every[:n])


# The stub, packet by packet --------------------------------------------------

class Bus:
    """A bus whose traffic comes from the test."""

    def __init__(self, events, live=None):
        self.history, self.pending, self.released = History(), live, 0
        self.watches, self.stepping = [], None
        for event in events:
            self.history.add(event)

    def step(self, on):
        self.stepping = on

    def set_watches(self, wanted):
        self.watches = wanted
        return True

    def look(self, address):
        if self.pending and self.pending.address == address:
            return self.pending.value
        return self.history.value(address, self.history.end)

    def change(self, address, data):
        if not self.pending or self.pending.address != address:
            return False
        self.pending.value = data[0]
        return True

    def release(self):
        self.released += 1
        if self.pending:
            self.history.add(self.pending)
        self.pending = None

    def monitor(self, command):
        return ''


class Gdb:
    """Speaks packets. `ask` gives the answer; what the stub prints before it
    is in `said`."""

    def __init__(self, reader, writer, bus, stub):
        self.reader, self.writer, self.bus, self.stub = reader, writer, bus, stub
        self.said = []

    def give(self, packet):
        self.writer.write(b'$%s#%02x' % (packet.encode(), sum(packet.encode()) & 255))

    async def answer(self):
        while True:
            raw = await asyncio.wait_for(self.reader.readuntil(b'#'), 5)
            await self.reader.readexactly(2)
            self.writer.write(b'+')
            text = raw.lstrip(b'+')[1:-1].decode()
            if not text.startswith('O') or text == 'OK':
                return text
            self.said.append(bytes.fromhex(text[1:]).decode())

    async def ask(self, packet):
        self.give(packet)
        return await self.answer()

    async def talk(self, steps):
        for packet, want in steps:
            assert await self.ask(packet) == want, packet

    async def pc(self):
        return int.from_bytes(bytes.fromhex((await self.ask('g'))[64:72]), 'little')

    async def monitor(self, command):
        return bytes.fromhex(await self.ask('qRcmd,' + command.encode().hex())).decode()


def session(bus, test):
    async def main():
        stub = Stub(bus, lambda text: None)
        server = await asyncio.start_server(stub.serve, '127.0.0.1', 0)
        gdb = Gdb(*await asyncio.open_connection(*server.sockets[0].getsockname()), bus, stub)
        await test(gdb)
        gdb.writer.close()
        server.close()
        for _ in range(100):                    # whatever happened, it lets go
            if stub.writer is None:
                break
            await asyncio.sleep(.01)
        assert stub.at is None and bus.stepping is False and not bus.watches
        assert bus.pending is None
    asyncio.run(main())


def traffic():
    """80 is written, read, overwritten with 21 and read again."""
    return [byte(A, 80), byte(B, 7, True), byte(A, 80, True), byte(A, 21), byte(B, 8, True)], \
        byte(A, 21, True)


END, BEGIN = 'T05replaylog:end;', 'T05replaylog:begin;'


def test_back_to_the_write_and_forward_to_the_live_byte():
    async def test(gdb):
        assert 'ReverseContinue+;ReverseStep+' in await gdb.ask('qSupported:swbreak+')
        await gdb.talk([('Z2,500020,1', 'OK'), ('m500020,1', '15'),
                        ('bc', 'T05watch:500020;')])
        assert await gdb.pc() == A and 'the past' in gdb.said[0]
        assert await gdb.monitor('here') == 'in the past, byte 4 of 6: write 0x500020, 21\n'
        # Taken back: the value from before. Nothing can be written.
        await gdb.talk([('m500020,1', '50'), ('m480000,1', '07'), ('M500020,1:50', PAST)])
        # Forward, the same write is on the wire again, and then the live byte.
        await gdb.talk([('c', 'T05watch:500020;'), ('m500020,1', '15')])
        assert (await gdb.monitor('here')).startswith('in the past, byte 4')
        await gdb.talk([('c', END), ('m500020,1', '15'), ('M500020,1:50', 'OK')])
        assert gdb.bus.pending.value == 80 and not gdb.bus.released and gdb.bus.stepping
        assert await gdb.monitor('here') == \
            'on the live bus, byte 6 of 6: read 0x500020, 80 (GDB changed it, 21 came)\n'
        gdb.give('c')
        await asyncio.sleep(.05)
        assert gdb.bus.released == 1 and gdb.bus.stepping is False
        # The change is in the history now, with what came.
        assert '80 (GDB changed it, 21 came)' in gdb.stub.tell('history 0x500020')
    session(Bus(*traffic()), test)


def test_one_byte_at_a_time_and_the_start_of_history():
    async def test(gdb):
        for n, address, value in ((4, B, '08'), (3, A, '15'), (2, A, '50'), (1, B, '07'), (0, A, '50')):
            assert await gdb.ask('bs') == 'T05' and gdb.stub.at == (n, False)
            assert await gdb.pc() == address
            await gdb.talk([('m%x,1' % address, value)])
        await gdb.talk([('m480000,1', 'E01')])      # not seen yet at that moment
        for packet in 'bs', 'bc':
            assert await gdb.ask(packet) == BEGIN and await gdb.pc() == A
        for n in range(1, 5):
            assert await gdb.ask('s') == 'T05' and gdb.stub.at == (n, False)
        assert await gdb.ask('s') == END and gdb.stub.at is None and not gdb.bus.released
        assert len(gdb.said) == 1
    session(Bus(*traffic()), test)


def test_no_match_goes_to_the_start_and_back():
    async def test(gdb):
        await gdb.talk([('Z2,490000,1', 'OK'), ('bc', BEGIN)])
        assert gdb.stub.at == (0, True)
        await gdb.talk([('m500020,1', 'E01'), ('c', END), ('m500020,1', '15')])
    session(Bus(*traffic()), test)


def test_an_empty_history():
    async def test(gdb):
        await gdb.talk([('bc', BEGIN), ('bs', BEGIN), ('m500020,1', '15'), ('M500020,1:50', 'OK')])
        assert gdb.stub.at is None and not gdb.said
    session(Bus([], byte(A, 21, True)), test)


def test_the_oldest_bytes_go_when_the_history_is_full():
    """At its real size. GDB sends a packet again after two seconds."""
    extra = 1000
    events = [byte(A, 80), byte(B, 7, True)] + \
        [byte(0x480001, n & 255, True) for n in range(KEEP + extra - 2)]

    async def test(gdb):
        start = time.monotonic()
        history = gdb.bus.history
        assert (history.first, history.end) == (extra, KEEP + extra)
        # The write of A is gone: no stop at it, but its value is still known.
        await gdb.talk([('Z2,500020,1', 'OK'), ('bc', BEGIN)])
        assert gdb.stub.at == (extra, False)
        await gdb.talk([('m500020,1', '50'), ('m480000,1', '07'), ('bs', BEGIN), ('bc', BEGIN)])
        here = await gdb.monitor('here')
        assert f'byte {extra + 1} of {KEEP + extra + 1}' in here, here
        assert await gdb.ask('s') == 'T05' and gdb.stub.at == (extra + 1, False)
        await gdb.talk([('m480001,1', '%02x' % (extra - 1 & 255)), ('c', END), ('m500020,1', '15')])
        assert not gdb.bus.released
        assert time.monotonic() - start < 2
    session(Bus(events, byte(A, 21, True)), test)


def test_a_gap_stops_every_move_and_hides_older_values():
    events, live = traffic()

    async def test(gdb):
        await gdb.talk([('m480000,1', 'E01'),           # B was only seen before the gap
                        ('Z2,500020,1', 'OK'), ('bc', 'T05')])
        assert 'a gap' in gdb.said[-1] and await gdb.pc() == 0
        assert 'a gap' in await gdb.monitor('here')
        await gdb.talk([('bc', 'T05watch:500020;')])
        assert 'byte 4 of 6' in await gdb.monitor('here')
        await gdb.talk([('c', 'T05watch:500020;'), ('c', 'T05'), ('c', END)])
        await gdb.talk([('bs', 'T05'), ('m500020,1', 'E01'), ('bs', 'T05'), ('m480000,1', '08'),
                        ('s', 'T05'), ('s', END)])
        assert sum('a gap' in text for text in gdb.said) == 4
    session(Bus(events + [Gap()], live), test)


def test_the_live_bus_stops_on_a_byte_while_gdb_is_in_the_past():
    async def test(gdb):
        await gdb.talk([('m500020,1', '15'), ('bs', 'T05'), ('Z3,480000,1', 'OK')])
        gdb.bus.pending = byte(B, 9, True)
        gdb.stub.frozen()
        await gdb.talk([('m480000,1', '08'), ('bs', 'T05')])    # nothing changes here
        assert gdb.bus.pending and not gdb.bus.released
        await gdb.talk([('c', 'T05rwatch:480000;'), ('m480000,1', '08'),
                        ('c', END), ('m480000,1', '09')])
        # The end of the past is always said. The watchpoint comes with the next move.
        assert gdb.stub.at is None and not gdb.bus.released
        await gdb.talk([('c', 'T05rwatch:480000;')])
        assert gdb.bus.pending.shown and not gdb.bus.released
    session(Bus(traffic()[0]), test)


@pytest.mark.parametrize('left', ['D', 'k', None])
def test_leaving_in_the_past_frees_the_bus(left):
    async def test(gdb):
        await gdb.talk([('Z2,500020,1', 'OK'), ('bc', 'T05watch:500020;')])
        assert gdb.bus.pending and not gdb.bus.released
        if left:
            gdb.give(left)
    bus = Bus(*traffic())
    session(bus, test)
    assert bus.released and bus.history.end == 6


def test_a_write_is_never_passed_without_gdb_hearing_of_it():
    """GDB ignores a `watch` whose value did not change since it last looked.
    So the reply names every watched write whose effect a move has added to or
    taken from what GDB can read."""
    rng = random.Random(1)

    async def test(gdb):
        await gdb.ask('Z2,500020,1')
        value = await gdb.ask('m500020,1')
        for _ in range(400):
            packet = rng.choice(['bc', 'bs', 's', 'c'])
            if packet in 'cs' and not gdb.stub.at:
                continue
            answer, now = await gdb.ask(packet), await gdb.ask('m500020,1')
            if now != value and 'watch' not in answer:
                here = gdb.stub.here()              # only a read may show a new value
                assert here.read or 'replaylog' in answer, (packet, answer)
            value = now
    events = [byte(A, rng.randrange(4)) if rng.random() < .5 else byte(B, 1, True) for _ in range(30)]
    session(Bus(events, byte(B, 1, True)), test)


def test_two_kinds_of_watchpoint_on_one_address():
    async def test(gdb):
        await gdb.talk([('Z3,500020,1', 'OK'), ('Z2,500020,1', 'OK'), ('z3,500020,1', 'OK'),
                        ('bc', 'T05watch:500020;')])
        assert gdb.bus.watches == [(A, False)]
    session(Bus(*traffic()), test)


def test_awatch_names_the_write_that_made_the_change():
    """Not the next byte at the address, where GDB would see the change late."""
    events = [byte(A, 7), byte(A, 7, True), byte(A, 8), byte(A, 8, True)]

    async def test(gdb):
        hit = 'T05awatch:500020;'
        await gdb.talk([('Z4,500020,1', 'OK'), ('m500020,1', '09')])
        for place, value in ((4, True), '08'), ((3, False), '08'), ((2, True), '07'), \
                ((1, False), '07'):
            await gdb.talk([('bc', hit), ('m500020,1', value)])
            assert gdb.stub.at == place
        for place, value in ((2, False), '08'), ((3, False), '08'):
            await gdb.talk([('c', hit), ('m500020,1', value)])
            assert gdb.stub.at == place
        await gdb.talk([('c', END), ('m500020,1', '09'), ('c', hit)])
        assert gdb.stub.at is None and not gdb.bus.released
    session(Bus(events, byte(A, 9)), test)


@pytest.mark.parametrize('undone', [False, True])
@pytest.mark.parametrize('move', 'cs')
def test_gdb_hears_that_the_past_ended_before_the_live_byte_goes(move, undone):
    """GDB passes over a watchpoint with a false condition by itself. So every
    way forward says the end once, with the byte still there."""
    async def test(gdb):
        await gdb.talk([('Z4,500020,1', 'OK'), ('m500020,1', '09'),
                        ('bc' if undone else 'bs', 'T05awatch:500020;')])
        if undone:
            await gdb.talk([('bc', 'T05awatch:500020;')])
        for _ in range(9):
            answer = await gdb.ask(move)
            assert not gdb.bus.released
            if answer == END:
                break
            assert answer == 'T05awatch:500020;'
        assert answer == END and await gdb.ask('m500020,1') == '09'
        await gdb.talk([(move, 'T05awatch:500020;')])
        gdb.give(move)
        while not gdb.bus.released:
            await asyncio.sleep(0)
    session(Bus([byte(A, 7), byte(A, 8)], byte(A, 9)), test)


def test_a_step_does_the_last_write_again_before_the_live_byte():
    async def test(gdb):
        await gdb.talk([('Z2,500020,1', 'OK'), ('bc', 'T05watch:500020;'), ('m500020,1', '07')])
        await gdb.talk([('s', 'T05watch:500020;'), ('m500020,1', '08'), ('s', END)])
        assert not gdb.bus.released and gdb.bus.pending.shown
    session(Bus([byte(A, 7), byte(A, 8)], byte(B, 9, True)), test)


def test_a_step_past_a_write_that_changed_nothing_is_not_a_stop_at_it():
    async def test(gdb):
        await gdb.talk([('Z4,500020,1', 'OK'), ('bs', 'T05'), ('bs', 'T05awatch:500020;'),
                        ('bs', 'T05'), ('bs', 'T05awatch:500020;'), ('bs', BEGIN)])
        await gdb.talk([('bc', 'T05awatch:500020;'), ('s', 'T05awatch:500020;')])
        await gdb.talk([('s', 'T05awatch:500020;'), ('bc', 'T05awatch:500020;'),
                        ('s', 'T05')])
    session(Bus([byte(A, 7), byte(B, 1, True), byte(A, 7), byte(B, 2, True)],
                byte(B, 3, True)), test)


@pytest.mark.parametrize('watched', [False, True])
def test_ctrl_c_waits_for_the_next_byte(watched):
    async def test(gdb):
        assert await gdb.ask('Z3,500020,1') == 'OK' if watched else True
        gdb.give('c')
        await asyncio.sleep(.02)
        gdb.writer.write(b'\x03')
        await asyncio.sleep(.02)
        assert gdb.bus.stepping
        gdb.bus.pending = byte(A, 5, True)
        gdb.stub.frozen()
        assert await gdb.answer() == 'T02'          # so GDB stops, whatever it watches
        assert await gdb.pc() == A and gdb.bus.pending.shown is not watched
        await asyncio.sleep(.4)                     # one answer, not two
        assert await gdb.ask('?') == 'T05'
        if watched:
            assert await gdb.ask('c') == 'T05rwatch:500020;' and gdb.bus.pending
        # On a quiet bus the answer comes too. Then nothing is on the wire.
        gdb.give('c')
        await asyncio.sleep(.02)
        gdb.writer.write(b'\x03')
        assert await gdb.answer() == 'T02' and await gdb.pc() == 0
        gdb.give('c')
        await asyncio.sleep(.02)
        gdb.writer.write(b'\x03')                  # and gone before the answer
    session(Bus([]), test)


@pytest.mark.parametrize('packet', ['c', 's', 'C02', 'S02', 'bc', 'bs'])
def test_a_ctrl_c_that_crosses_a_stop_counts_for_the_next_move(packet):
    """GDB passes over a false condition and goes on. The bus is stopped then, and
    the Ctrl-C of its user must not be lost."""
    async def test(gdb):
        await gdb.ask('Z3,480000,1')
        gdb.give('c')
        while not gdb.stub.running:
            await asyncio.sleep(0)
        gdb.bus.pending = byte(B, 5, True)
        gdb.stub.frozen()
        gdb.writer.write(b'\x03')
        assert await gdb.answer() == 'T05rwatch:480000;'
        assert await gdb.ask(packet) == 'T02'
        assert await gdb.pc() == B and gdb.bus.pending and not gdb.stub.at
        gdb.give('C02')                             # once, and a signal is no harm
        while gdb.bus.pending:
            await asyncio.sleep(0)
    session(Bus([byte(A, 1)]), test)


def test_a_byte_that_nobody_asked_for_passes():
    """GDB connects, and the next byte is to wait. GDB continues, and a byte
    comes before the chip has been told. No watchpoint wants it."""
    bus = Bus([])

    async def test(gdb):
        await gdb.talk([('?', 'T05'), (f'Z3,{A:x},1', 'OK')])
        gdb.give('c')
        while bus.stepping is not False:
            await asyncio.sleep(0)
        bus.pending = byte(B, 21, read=True)
        gdb.stub.frozen()
        assert not bus.pending and bus.history.end == 1, 'it goes on'
        bus.pending = byte(A, 50, read=True)
        gdb.stub.frozen()
        assert await gdb.answer() == f'T05rwatch:{A:x};'
        gdb.give('s')               # a step does stop at any byte
        while bus.pending:
            await asyncio.sleep(0)
        bus.pending = byte(B, 22, read=True)
        gdb.stub.frozen()
        assert await gdb.answer() == 'T05'

    session(bus, test)


def test_a_packet_that_gdb_repeats_counts_once():
    """GDB sends a packet again if the + takes more than two seconds, as on a
    busy machine. Answered twice, every later answer is one too late, and a
    second c lets the byte go that the first one stopped at."""
    async def test(gdb):
        assert await gdb.ask('?') == 'T05'
        gdb.give('qAttached')
        gdb.give('qAttached')
        assert await gdb.answer() == '1'
        assert await gdb.ask(f'Z3,{A:x},1') == 'OK'
        gdb.give('c')
        while not gdb.stub.running:
            await asyncio.sleep(0)
        gdb.bus.pending = byte(A, 50, read=True)
        gdb.stub.frozen()
        gdb.give('c')
        assert await gdb.answer() == f'T05rwatch:{A:x};'
        assert await gdb.pc() == A and gdb.bus.pending, 'the byte still waits'
        gdb.give('c')                   # after a + it is a new one
        while gdb.bus.pending:
            await asyncio.sleep(0)

    session(Bus([]), test)


def test_history_of_one_address():
    async def test(gdb):
        assert await gdb.monitor('history 0x500020') == (
            'byte 1: write 0x500020, 80\nbyte 3: read 0x500020, 80\n'
            'byte 4: write 0x500020, 21\nbyte 6, on the live bus: read 0x500020, 21\n')
        assert await gdb.monitor('history 0x500021') == 'no byte at 0x500021\n'
        assert 'such as' in await gdb.monitor('history zz')
    session(Bus(*traffic()), test)


def test_a_bus_without_a_history_says_so():
    async def test(gdb):
        assert 'Reverse' not in await gdb.ask('qSupported')
        await gdb.talk([('bc', ''), ('bs', '')])
    bus = Bus(*traffic())
    bus.look = lambda address: None
    bus.release = lambda: setattr(bus, 'pending', None)
    del bus.history
    session(bus, test)


# A real GDB -----------------------------------------------------------------

def run_gdb(bus, *commands):
    async def main():
        server = await asyncio.start_server(Stub(bus, lambda text: None).serve, '127.0.0.1', 0)
        words = ['set pagination off', 'set confirm off', 'set architecture i386',
                 'target remote 127.0.0.1:%d' % server.sockets[0].getsockname()[1], *commands]
        gdb = await asyncio.create_subprocess_exec(
            'gdb', '-nx', '-q', '-batch', *[w for c in words for w in ('-ex', c)],
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        out, _ = await asyncio.wait_for(gdb.communicate(), 60)
        server.close()
        return out.decode()
    return asyncio.run(main())


needs_gdb = pytest.mark.skipif(not shutil.which('gdb'), reason='no gdb')
CELL = '*(unsigned char *) 0x500020'


@needs_gdb
def test_gdb_finds_the_write():
    out = run_gdb(Bus(*traffic()), 'watch ' + CELL, 'reverse-continue', 'monitor here',
                  'set var %s = 80' % CELL, 'reverse-continue', 'reverse-continue',
                  'monitor here', 'delete', 'continue', 'set var %s = 80' % CELL, 'monitor here')
    assert "Old value = 21 '\\025'\nNew value = 80 'P'" in out
    assert 'in the past, byte 4 of 6: write 0x500020, 21' in out
    assert 'Cannot access memory at address 0x500020' in out
    assert "Old value = 80 'P'\nNew value = <unreadable>" in out
    assert 'in the past, byte 1 of 6: write 0x500020, 80' in out
    assert 'on the live bus, byte 6 of 6: read 0x500020, 80 (GDB changed it, 21 came)' in out


@needs_gdb
def test_gdb_steps_back_and_forth_over_a_gap():
    events, live = traffic()
    out = run_gdb(Bus(events + [Gap()], live), 'reverse-stepi', 'reverse-stepi', 'print/d $pc',
                  'stepi 2', 'print/x $pc', 'detach')
    assert out.count('Here is a gap') == 2 and '$1 = %d' % B in out and '$2 = 0x500020' in out
    assert 'detached' in out


@needs_gdb
def test_gdb_hears_that_a_bus_cannot_go_back():
    bus = Bus([])
    bus.look, bus.history = lambda address: 0, None
    bus.release = lambda: None
    assert 'does not support this command' in run_gdb(bus, 'reverse-stepi')


# The bench ------------------------------------------------------------------

class Chip(i2c.Bus):
    """The bench on a chip that is a list of trace words and a few labels."""

    def __init__(self):
        self.program = asm.assemble_file(
            os.path.join(ROOT, 'programs', 'i2c_break', 'i2c_break.cham'))[0]
        self.pending, self.history, self.words = None, History(), []
        self.changed, self.sure, self.watches = None, 0, {}
        self.fifo, self.memory, self.overflow = [], {}, 0
        self.clock = self.irq = 0
        self.stub = Stub(self, lambda text: None)
        self.stub.attached, self.stub.running = True, False

    def read(self, address, count=1):
        if address == host.engine_addr(0, host.FIFO_STATUS):
            return [min(2, len(self.fifo)) << 2]
        if address == host.engine_addr(0, host.RX_FIFO):
            got, self.fifo = self.fifo[:count], self.fifo[count:]
            return got
        if address == host.global_addr(host.G_IRQ_STATUS):
            return [self.irq | self.overflow << 8]
        return [self.memory[address]]

    def write(self, address, words):
        pass

    def passes(self, address, pointer, index, value, position):
        self.fifo += [index << 16 | address << 8 | pointer, position << 8 | value]

    def stops(self, address, pointer, index, value, position):
        self.pending = None
        at = self.program.labels
        self.memory = {at['key']: index << 16 | address << 8 | pointer, at['pos']: position,
                       at['byte']: value}
        self.irq = 1
        self.check()
        self.irq = 0


def test_a_read_without_a_pointer_shows_its_own_register():
    """The device went on to 0x13. The pointer that the chip saw is 0x12."""
    chip = Chip()
    chip.passes(0xA1, 0x12, 0, 5, 0xA112)
    chip.stops(0xA1, 0x12, 0, 6, 0xA113)
    assert chip.pending.address == 0x500013 and chip.history.event(0).address == 0x500012
    assert chip.set_watches([(0x500013, True)]) and chip.pending.matches(0x500013, (True,))
    # A device that keeps its pointer stays there.
    chip.stops(0x91, 0, 0, 21, 0x9102)
    assert chip.pending.address == 0x480000
    # The pointer went to another device: no register is claimed.
    for address, device in (0xA3, 0x51), (0xA1, 0x50):
        chip.stops(address, 0x12, 1, 6, 0x0100)
        assert chip.pending.address == i2c.UNKNOWN | device << 16 | 1
        assert not i2c.exists(chip.pending.address)


def test_no_breakpoint_on_a_read_of_device_0():
    """The program would stop other devices there. Found by formal/breakpoints."""
    chip = Chip()
    assert not chip.set_watches([(0x000000, True)]) and not chip.watches
    assert chip.set_watches([(0x000000, False)])    # the general call is a write


def test_a_long_transfer_does_not_reach_into_the_next_register():
    chip = Chip()
    chip.passes(0x91, 0, 255, 1, 0x91FF)
    chip.passes(0x91, 0, 256, 2, 0x9100)
    chip.drain()
    first, second = (chip.history.event(n).address for n in range(2))
    assert first == 0x4800FF and second == 0xC8000100 and not i2c.exists(second)
    chip.stops(0x91, 0, 257, 3, 0x9101)
    chip.release()
    chip.passes(0x91, 0, 257, 3, 0x9101)
    chip.drain()                                    # the same place both times


def test_the_trace_when_the_live_write_was_taken_back():
    chip = Chip()
    chip.passes(0xA0, 0x20, 0, 80, 0xA020)
    chip.stops(0xA0, 0x20, 0, 21, 0xA020)
    want = 'write 0x500020  0x50   80\n'
    assert chip.monitor('trace') == want
    chip.stub.at = (chip.history.end, True)
    assert chip.monitor('trace') == want


def test_a_changed_byte_keeps_what_came():
    chip = Chip()
    chip.stops(0x91, 0, 0, 21, 0x9100)
    assert chip.change(0x480000, b'\x5b')
    chip.release()
    chip.passes(0x91, 0, 0, 91, 0x9100)
    chip.passes(0x91, 0, 1, 0, 0x9101)
    chip.drain()
    first, second = (chip.history.event(n) for n in range(2))
    assert (first.value, first.original) == (91, 21) and second.original == second.value == 0
    assert chip.look(0x480000) == 91
    assert chip.monitor('trace') == 'read  0x480000  0x5b   91\nread  0x480001  0x00    0\n'


def test_a_lost_word_becomes_a_gap_from_the_last_sure_byte():
    chip = Chip()
    chip.passes(0xA0, 0, 0, 1, 0xA000)
    chip.stops(0xA0, 0, 1, 2, 0xA001)
    chip.release()
    chip.passes(0xA0, 0, 1, 2, 0xA001)
    chip.fifo.append(0xA0000203)                # half of a pair: the rest was lost
    chip.overflow = 1
    chip.stops(0xA0, 0, 9, 9, 0xA009)
    kinds = [str(chip.history.event(n)) for n in range(chip.history.end)]
    assert kinds[0] == 'write 0x500000' and 'gap' in kinds[1] and len(kinds) == 2
    assert chip.look(0x500000) is None


def test_the_full_trace_replaces_one_word():
    program = asm.assemble_file(os.path.join(ROOT, 'programs', 'i2c_break', 'i2c_break.cham'))[0]
    (base, extra), (at, jump) = wirebreak.full_trace(program, 0x300)
    assert (base, len(extra), at, len(jump)) == (0x300, 6, program.labels['tracepush'], 1)
    assert wirebreak.position(0xA113) == 0x13 and wirebreak.position(0x0100) is None
    assert wirebreak.full_event(0x0102A112, 0xA11305) == (0x50, True, 0x12, 0x102, 5, 0x13)


# The other two buses --------------------------------------------------------

def other(demo):
    import importlib.util
    path = os.path.join(ROOT, 'demos', demo, 'bench.py')
    spec = importlib.util.spec_from_file_location(demo.replace('-', '_') + '_reverse', path)
    sys.path.append(os.path.dirname(path))      # it imports its neighbors
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_back_on_a_serial_line():
    serial = other('serial-break')
    line = serial.Line.__new__(serial.Line)
    line.stream, line.changed = bytearray(b'rm\nls\n'), {3: ord('r')}
    line.head = line.tail = 6
    line.pending = serial.Stop(serial.STREAM + 5, ord('s') << 8 | 10, 0)
    line.history = serial.Stream(line)
    line.step = line.set_watches = lambda on: True
    line.release = lambda: setattr(line, 'pending', None)

    async def test(gdb):
        await gdb.talk([('Z3,a72,1', 'OK'), ('Z3,a6c,1', 'OK'), ('bc', 'T05rwatch:a6c;')])
        assert await gdb.pc() == serial.STREAM + 3
        assert '114 came' in await gdb.monitor('here')
        await gdb.talk([('M10000003,1:41', PAST), ('bc', 'T05rwatch:a72;'), ('bc', BEGIN),
                        ('s', 'T05'), ('c', 'T05rwatch:a6c;'), ('c', END)])
    line.stepping, line.watches = False, []
    session(line, test)


def test_back_on_the_cable_of_a_keyboard():
    usb = other('usb-break')
    bus = usb.Bus.__new__(usb.Bus)
    sent = [bytes([0, 0, key, 0, 0, 0, 0, 0]) for key in (4, 0, 5, 0, 0x28)]
    bus.cable = type('Cable', (), {'device': type('Device', (), {'sent': sent})})
    bus.changed, bus.passed = {}, 4
    bus.pending = usb.Report(usb.REPORTS + 32, 0x28, 0)
    bus.history = usb.Stream(bus)
    bus.step = bus.set_watches = lambda on: True
    bus.release = lambda: setattr(bus, 'pending', None)

    async def test(gdb):
        await gdb.talk([('Z3,4,1', 'OK'), ('bs', 'T05'), ('bc', 'T05rwatch:4;'),
                        ('m10000000,8', '0000040000000000'), ('c', END)])
        assert await gdb.pc() == usb.REPORTS + 32
    bus.stepping, bus.watches = False, []
    session(bus, test)
