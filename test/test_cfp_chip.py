"""Registers of a CFP optical module through the chip pins (public draw #33),
over MDIO clause 45 frames of mdio_sta, against a model of the module."""

import cocotb

from test import reset, CLOCK_HZ
from draw_bench import rng, stack, named, refused
from test_mdio_chip import (PhyModel, Wire, start, run_station, watch_line, frame,
                            check_station_timing, rises, ADDR45, WRITE45, INC45, READ45)

SIGROK_ID = 'cfp'
PROGRAM = 'mdio/mdio_sta.cham'     # start() of test_mdio_chip loads it
PORT, DEVICE = 0, 1                            # a CFP module is MDIO device 1
TABLES = ((0x8000, 'CFP NVR 1: Basic ID register'), (0x8080, 'CFP NVR 2: Extended ID register'),
          (0x8100, 'CFP NVR 3: Network lane specific register'), (0x8180, 'CFP NVR 4'),
          (0x8400, 'Vendor NVR 1: Vendor data register'),
          (0x8800, 'User NVR 1: User data register'),
          (0xA000, 'CFP Module VR 1: CFP Module level control and DDM register'))
IDENTIFIERS = {0x0E: 'CFP', 0x11: 'CFP2', 0x12: 'CFP4'}


class Module(PhyModel):
    """The registers behind the address that the last address frame set."""

    def __init__(self, table):
        super().__init__(self)
        self.table, self.address = table, None

    def __contains__(self, key):
        return key == (True, PORT, DEVICE)

    def __getitem__(self, key):
        return self.table.get(self.address, 0)

    def edge(self, bit):
        count = len(self.frames)
        value = super().edge(bit)
        if len(self.frames) > count:
            word = self.frames[-1][0]
            op, data = word >> 28, word & 0xFFFF
            if op == ADDR45:
                self.address = data
            elif op == WRITE45:
                self.table[self.address] = data
            elif op == INC45:
                self.address += 1
        return value


def check(samples, want):
    got = [t for _, t in named(SIGROK_ID, stack([('mdio', {}), (SIGROK_ID, {})], samples,
                                                CLOCK_HZ, {'mdc': 0, 'mdio': 1}))]
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_cfp_and_negative(dut):
    """The first register of each table, the identifier of the module twice,
    a read that moves the address on, and a write to the user table."""
    r = rng('cfp')
    identifier = r.choice(list(IDENTIFIERS))
    table = {a: r.randrange(1 << 16) for a, _ in TABLES}
    table[0x8000] = identifier
    module = Module(table)
    spi = await start(dut)
    wire = Wire(dut)
    wire.model = watch_line(wire, module)
    user = r.randrange(1 << 16)
    ops = [(ADDR45, PORT, DEVICE, 0x8800), (WRITE45, PORT, DEVICE, user)]
    for address, _ in TABLES:
        ops += [(ADDR45, PORT, DEVICE, address), (READ45, PORT, DEVICE)]
    ops += [(ADDR45, PORT, DEVICE, 0x7FFF), (INC45, PORT, DEVICE), (READ45, PORT, DEVICE)]
    got = await run_station(dut, spi, ops)
    wire.task.cancel()
    # Bit 16 of a reply is 0 when the module answered.
    assert got == [table[a] for a, _ in TABLES] + [0, identifier] and table[0x8800] == user, got
    check_station_timing(wire)
    want = []
    for address, title in TABLES:
        want.append(title)
        if address == 0x8000:
            want.append('Module identifier: ' + IDENTIFIERS[identifier])
    # 0x7FFF is in no table; reading it moves the address to 0x8000.
    want += ['CFP NVR 1: Basic ID register', 'Module identifier: ' + IDENTIFIERS[identifier]]
    check(wire.sta, want)
    wrong = [w.replace(IDENTIFIERS[identifier], 'QSFP') for w in want]
    dut._log.info(refused(check, wire.sta, wrong))
    ups = rises(wire.sta)
    # Turn over the end of the recording, with the data of the last read.
    flipped = [v ^ 2 if n > ups[-9] else v
               for n, v in enumerate(wire.sta)]
    dut._log.info(refused(check, flipped, want))
