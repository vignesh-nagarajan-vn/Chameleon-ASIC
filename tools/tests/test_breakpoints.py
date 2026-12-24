"""The host side of the bus breakpoints: the instructions a breakpoint
becomes, and the GDB stub of demos/breakpoints against a stand-in bus."""

import asyncio
import os
import sys
from types import SimpleNamespace

import pytest

from chameleon import asm, wirebreak

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path.insert(0, os.path.join(ROOT, 'demos', 'breakpoints'))
from gdbstub import Stub  # noqa: E402

PROGRAM = asm.assemble_file(os.path.join(ROOT, 'programs', 'i2c_break', 'i2c_break.cham'))[0]


@pytest.mark.parametrize('slot', range(wirebreak.SLOTS))
def test_empty_slot_is_what_the_program_ships_with(slot):
    base, words = wirebreak.empty(PROGRAM, slot)
    at = base - PROGRAM.base
    assert PROGRAM.words[at:at + 4] == words


def test_a_slot_is_armed_last():
    base, words = wirebreak.breakpoint(PROGRAM, 1, 0x48, 0, True)
    memory = dict(enumerate(PROGRAM.words, PROGRAM.base))
    skip = memory[base]
    for address, part in wirebreak.writes(base, words):
        # Until the last write the slot still jumps over itself.
        assert memory[base] == skip
        memory.update(enumerate(part, address))
    assert [memory[base + k] for k in range(4)] == words


class Bus:
    """Two watch slots and one byte in flight."""

    def __init__(self):
        self.pending = None
        self.watches, self.stepping, self.released = [], None, 0

    def step(self, on):
        self.stepping = on

    def set_watches(self, wanted):
        if len(wanted) > 2:
            return False
        self.watches = wanted
        return True

    def look(self, address):
        if self.pending and self.pending.address == address:
            return self.pending.value
        return {0x480001: 7}.get(address)

    def change(self, address, data):
        if len(data) != 1 or not self.pending or self.pending.address != address:
            return False
        self.pending.value = data[0]
        return True

    def release(self):
        self.pending, self.released = None, self.released + 1

    def monitor(self, command):
        return command


def talk(steps):
    """Runs (action, expected answer) pairs; an action is a packet, a raw byte
    or a function of the bus and stub."""
    async def main():
        bus = Bus()
        stub = Stub(bus, lambda text: None)
        server = await asyncio.start_server(stub.serve, '127.0.0.1', 0)
        reader, writer = await asyncio.open_connection(*server.sockets[0].getsockname())
        for action, want in steps:
            if callable(action):
                action(bus, stub)
            elif action == '\x03':
                writer.write(b'\x03')
            else:
                writer.write(b'$%s#%02x' % (action.encode(), sum(action.encode()) & 255))
            if want is not None:
                raw = await asyncio.wait_for(reader.readuntil(b'#'), 5)
                await reader.readexactly(2)
                assert raw.lstrip(b'+')[1:-1].decode() == want, action
            else:
                await asyncio.sleep(0.05)
        writer.close()
        server.close()
        return bus
    return asyncio.run(main())


def arrives(address, value, read=True):
    def act(bus, stub):
        bus.pending = SimpleNamespace(
            address=address, value=value, shown=False,
            matches=lambda a, directions: a == address and read in directions)
        stub.frozen()
    return act


def test_watch_edit_continue():
    bus = talk([('?', 'T05'), ('Z3,480000,1', 'OK'), ('c', None),
                (arrives(0x480000, 21), 'T05rwatch:480000;'),
                ('m480000,1', '15'), ('m480001,1', '07'), ('m490000,1', 'E01'),
                ('M480001,1:5b', 'E01'), ('M480000,1:5b', 'OK'), ('m480000,1', '5b'),
                ('c', None)])
    assert bus.released and bus.stepping is False and bus.pending is None


def test_a_byte_that_came_while_halted_is_not_lost():
    """GDB sets the watchpoint after the byte is already waiting."""
    talk([('?', 'T05'), (arrives(0x500005, 50, read=False), None),
          ('Z2,500005,1', 'OK'), ('c', 'T05watch:500005;')])


def test_a_step_from_the_byte_that_waited_when_gdb_came():
    """GDB shows its address at once, so `stepi` goes on to the next byte."""
    regs = '0' * 64 + '05005000' + '0' * 56

    def it_went_on(bus, stub):
        assert bus.pending is None and stub.running

    bus = talk([(arrives(0x500005, 50), None), ('g', regs), ('s', None),
                (it_went_on, None), (arrives(0x500006, 51), 'T05'),
                # A byte that comes after GDB has looked is a new one.
                ('c', None), ('\x03', 'T02'), ('g', '0' * 128),
                (arrives(0x500007, 52), None), ('s', 'T05')])
    assert bus.pending is None


def test_directions_slots_and_interrupt():
    def only_the_last(bus, stub):
        assert bus.watches == [(0x500001, True)]

    bus = talk([('Z4,480000,1', 'OK'), ('Z3,500001,1', 'E02'), ('z4,480000,1', 'OK'),
                ('Z3,500001,1', 'OK'), ('vCont?', ''), ('c', None), ('\x03', 'T02'),
                ('s', None), (arrives(0x500000, 1, read=False), 'T05'), (only_the_last, None)])
    assert not bus.watches                      # gone with GDB


@pytest.mark.parametrize('packet', ['', 'mzz,1', 'm480000', 'M480000,1:5', 'M480000', 'Z',
                                    'Z3,480000', 'Z3,x,1', 'z2', 'qRcmd,6'])
def test_a_broken_packet_is_refused_and_the_next_one_works(packet):
    talk([(packet, 'E01'), ('?', 'T05')])


def test_a_huge_range_is_refused_at_once():
    talk([('Z2,0,ffffffffffff', 'E02'), ('m480001,ffffffffffff', '07')])


def test_a_stop_after_gdb_left_lets_the_bus_go():
    """The byte hit a breakpoint just before GDB let go of the bus."""
    for left in 'Dk':
        bus = talk([('Z3,480000,1', 'OK'), ('c', None), (left, 'OK' if left == 'D' else None),
                    (arrives(0x480000, 21), None)])
        assert bus.pending is None and bus.stepping is False and not bus.watches


def test_a_crash_while_gdb_is_connected_frees_the_bus():
    async def main():
        bus = Bus()
        stub = Stub(bus, lambda text: None)
        bus.look = lambda address: 1 / 0
        for _ in range(2):                          # and the next GDB gets in
            reader = asyncio.StreamReader()
            reader.feed_data(b'$m480000,1#00')
            writer = SimpleNamespace(write=lambda data: None, close=lambda: None, drain=drain)
            with pytest.raises(ZeroDivisionError):
                await stub.serve(reader, writer)
            assert stub.writer is None and bus.stepping is False

    async def drain():
        pass
    asyncio.run(main())


def bench(name):
    import importlib.util
    path = os.path.join(ROOT, 'demos', name, 'bench.py')
    spec = importlib.util.spec_from_file_location(name.replace('-', '_') + '_bench', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_only_addresses_on_the_bus_can_be_watched():
    module = bench('breakpoints')
    bus = module.Bus.__new__(module.Bus)
    bus.program, bus.watches = PROGRAM, {}
    written = []
    bus.write = lambda address, words: written.append(address)
    assert bus.set_watches([(0x480000, True)]) and written
    written.clear()
    # beyond 7 bits of device, and a register of a device that has none
    for address in (0x800000, 0xDEADBEEF, 0xFFFFFFFFFF, 0x500105):
        assert not bus.set_watches([(address, True)])
    assert not written and list(bus.watches) == [(0x480000, True)]
    assert bus.set_watches([(0x7FFFFF, False), (0x5000FF, True)])


def test_only_values_can_be_watched_on_the_serial_line():
    from chameleon import serialbreak
    module = bench('serial-break')
    line = module.Line.__new__(module.Line)
    line.program = asm.assemble_file(
        os.path.join(ROOT, 'programs', 'uart_break', 'uart_break.cham'))[0]
    line.watches, line.write = {}, lambda address, words: None
    assert not line.set_watches([(module.STREAM, True)])
    assert line.set_watches([(0x0A72, True), (0xFFFF, True), (0, True)])
    assert len(line.watches) == serialbreak.SLOTS - 1


# The parallel port card (parport.py) that lets Linux drive the two lines.
class NoLoop:
    def add_reader(self, *_):
        pass


def card():
    from parport import Card
    seen = []

    def lines(scl, sda):
        seen.append((bool(scl), bool(sda)))
        return bool(scl), False                 # somebody else holds SDA
    return Card(None, NoLoop(), lines, None), seen


def region(card, command, at, value=b'', count=1, index=0):
    import struct
    return card.message(command, struct.pack('<QII', at, index, count) + value)[16:]


def test_port_register_moves_the_lines():
    import parport
    port, seen = card()
    # i2c-parport type 3: a 1 in bit 0 pulls SCL low, a 1 in bit 1 SDA.
    for data in range(4):
        region(port, parport.REGION_WRITE, parport.DATA, bytes([data]))
        assert region(port, parport.REGION_READ, parport.DATA) == bytes([data])
    assert seen == [(True, True), (False, True), (True, False), (False, False)]


def test_port_status_reads_the_bus_and_not_the_register():
    import parport
    port, _ = card()
    assert region(port, parport.REGION_READ, parport.STATUS) == bytes([parport.SDA_LOW])
    region(port, parport.REGION_WRITE, parport.DATA, bytes([parport.PULL_SCL]))
    assert region(port, parport.REGION_READ, parport.STATUS) == bytes([parport.SDA_LOW | parport.SCL_LOW])


def test_card_is_a_parallel_port_with_one_io_bar():
    import struct
    import parport
    port, seen = card()
    space = region(port, parport.REGION_READ, 0, count=64, index=parport.CONFIG)
    assert struct.unpack_from('<HH', space) == (0x9710, 0x9805)
    assert space[0x0B] == 7 and space[0x0A] == 1 and space[0x10] == 1
    info = port.message(parport.REGION_INFO, struct.pack('<IIIIQQ', 32, 0, 0, 0, 0, 0))
    assert struct.unpack('<IIIIQQ', info)[4] == 8
    assert not seen                             # looking at the card moves nothing
    assert port.message(99, b'') is None        # an unknown command is refused
