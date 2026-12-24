"""Closes a hole in the tests of programs/em4305, found by changing single
instructions (docs/mutation-firmware.md, m037): the carrier engine did not wait
for event flag 0 and no test noticed. Without the flag the carrier has a random
phase, and the field stops cut its periods short."""

import cocotb

from test import reset
from blind_bench import Bench, bidir
from chameleon import host

PERIOD = 8
SCALE = 60
COIL, FIELD = bidir(0), bidir(1)


@cocotb.test()
async def cross_em4305_carrier_in_step(dut):
    """However long the carrier engine waits, the carrier has the same phase
    to the field, and every pulse is half a period long."""
    phases = []
    for wait in (3.0, 6.3, 8.9):
        b = Bench(dut, await reset(dut), scale=SCALE)
        size = len((await b.load(0, 'em4305/em4305_reader.cham', PERIOD)).words)
        await b.load(2, 'em4305/em4305_carrier.cham', PERIOD / 2, base=size)
        env = host.src_engine(0, 0)
        await b.spi.write(host.xbar_bidir_addr(0), [
            host.route(host.src_engine(2, 0), host.src_pass(host.in_pin_uio(1))),
            host.route(env, env)])
        await b.start(2)
        await b.wait(wait * PERIOD)
        begin = b.us()
        await b.start(0)
        await b.put(0, [0b100])                 # a command without address: disable, read ...
        await b.until(FIELD, 0, 300 * PERIOD)
        await b.until(FIELD, 1, 100 * PERIOD)
        field = b.us()
        await b.wait(12 * PERIOD)
        coil = [t for t, v in b.edges(COIL, begin) if v and t > field - 0.1 * PERIOD]
        phases.append((coil[0] - field) / PERIOD)
        widths = [w / PERIOD for v, w in b.pulses(COIL, begin)[1:-1] if v]
        assert len(widths) > 10 and all(abs(w - 0.5) < 0.05 for w in widths), widths
    dut._log.info('carrier after the field, in periods: %s', phases)
    assert max(phases) - min(phases) < 0.05, phases
