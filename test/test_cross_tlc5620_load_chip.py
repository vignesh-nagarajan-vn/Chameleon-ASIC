"""FV-54: programs/tlc5620/tlc5620_dac.cham lost a whole frame when LDAC fell up
to 170 ns before the last CLK edge and LOAD followed 500 ns after CLK fell. Fixed.

Found by `cross_tlc5620_dac_ldac_near_clk` with BLIND_SEED=103. The program
handled the fall of LDAC first and looked at LOAD again only about 1 us after CLK
fell. A LOAD pulse of 250 ns, the shortest of the data sheet, was over then. The
README says that LDAC may move at any time while CLK is low, also right before
CLK rises."""

import cocotb

from test import reset
from blind_bench import Bench, rng, ui
from chameleon import host

CLK, DATA, LOAD, LDAC = (ui(k) for k in range(4))


async def frame(dut, before, pulse):
    """One frame of 11 bits at 1 MHz. LDAC falls `before` us ahead of the last
    rise of CLK, LOAD 0.5 us after its fall, for `pulse` us. Returns the
    words the host gets."""
    b = Bench(dut, await reset(dut))
    for pin, level in ((CLK, 0), (DATA, 0), (LOAD, 1), (LDAC, 1)):
        b.drive(pin, level)
    await b.spi.write(host.X_FILTER_UI, [host.filter_words({host.in_pin_ui(1): 4})[0]])
    await b.load(0, 'tlc5620/tlc5620_dac.cham', 0.0666667, ins=[CLK, DATA, LOAD, LDAC],
                 in_right=False, in_base=1)
    await b.start(0)
    await b.wait(2)
    for k in range(11):
        if k == 10:
            b.drive(LDAC, 0)
            await b.wait(before)
        b.drive(CLK, 1)
        b.drive(DATA, 0x2A5 >> 10 - k & 1)
        await b.wait(0.5)
        b.drive(CLK, 0)
        await b.wait(0.5)
    b.drive(LOAD, 0)
    await b.wait(pulse)
    b.drive(LOAD, 1)
    await b.wait(3)
    words = []
    while await b.rx_level(0):
        words += await b.get(0, 1)
    return words


def good(words):
    """The LDAC word, then the frame: marker, 11 bits, LDAC at 0."""
    return (len(words) == 2 and words[0] == 0xFFFFF2FB
            and words[1] >> 3 == 1 << 11 | 0x2A5 and not words[1] & 4)


@cocotb.test()
async def cross_tlc5620_load_after_ldac_works(dut):
    """The same frame with LDAC 300 ns before CLK, and with a longer LOAD."""
    for before, pulse in ((0.3, 0.25), (0.1, 0.7)):
        got = await frame(dut, before, pulse)
        assert good(got), (before, pulse, [hex(w) for w in got])


@cocotb.test()
async def cross_tlc5620_load_after_ldac(dut):
    """The case that was lost."""
    got = await frame(dut, 0.1, 0.25)
    assert good(got), [hex(w) for w in got]


@cocotb.test()
@cocotb.parametrize(load=[0.05, 0.2, 0.5], pulse=[0, 1])
async def cross_tlc5620_load_sweep(dut, load, pulse):
    """LDAC falls and rises, or is low for 250 ns, at every distance from the last two CLK edges and
    from LOAD, in steps of 50 ns, with the shortest times of the data sheet:
    CLK at 1 MHz, LOAD 50 ns after CLK falls or later, for 250 ns, and the next
    frame 50 ns after LOAD rises, but not before CLK was low for 500 ns. LDAC
    does not begin to move while CLK is high: the README leaves that out.
    tools/tests/test_tlc5620_dac.py does this for every clock on the model."""
    b = Bench(dut, await reset(dut))
    for pin, level in ((CLK, 0), (DATA, 0), (LOAD, 1), (LDAC, 1)):
        b.drive(pin, level)
    await b.spi.write(host.X_FILTER_UI, [host.filter_words({host.in_pin_ui(1): 4})[0]])
    await b.load(0, 'tlc5620/tlc5620_dac.cham', 0.0666667, ins=[CLK, DATA, LOAD, LDAC],
                 in_right=False, in_base=1)
    await b.start(0)
    await b.wait(2)
    r, level, n = rng(f'load sweep {load} {pulse}'), 1, 0
    # Times are counted from the last fall of CLK. The last CLK rises at -0.5.
    # A pulse must still be low 270 ns after CLK falls, so none starts at -1.
    spots = [-1 + 0.05 * k for k in range(pulse, 10)] + [0.05 * k for k in range(1, 40)
                                                   if 0.05 * k <= load + 0.3]
    for spot in spots:
        cmd, level, n = r.randrange(1 << 11), level if pulse else level ^ 1, n + 1
        events = [(-0.5 - k, CLK, 1) for k in range(11)] + [(-k, CLK, 0) for k in range(11)]
        events += [(-0.5 - k, DATA, cmd >> k & 1) for k in range(11)]
        events += [(load, LOAD, 0), (load + 0.25, LOAD, 1), (spot, LDAC, 0 if pulse else level)]
        if pulse:
            events.append((spot + 0.25, LDAC, 1))
        start = b.us() + 10.5 + (n // 2 % 4) / 60              # against the slot
        for t, pin, v in sorted(events):
            await b.wait(start + t - b.us())
            b.drive(pin, v)
        end = start + max(load + 0.3, 0.5, spot + 0.25)
        follow = r.randrange(1 << 11)                     # LDAC does not move here
        for k in range(11):
            await b.wait(end + k - b.us())
            b.drive(CLK, 1)
            b.drive(DATA, follow >> 10 - k & 1)
            await b.wait(end + k + 0.5 - b.us())
            b.drive(CLK, 0)
        await b.wait(3)                     # the FIFO holds two words
        fell = pulse or level == 0
        first = await b.get(0, 2 if fell else 1, 100)
        b.drive(LOAD, 0)
        await b.wait(0.25)
        b.drive(LOAD, 1)
        await b.wait(2)
        second = await b.get(0, 1, 100)
        where = (load, round(spot, 2), level, [hex(w) for w in first + second])
        if fell:                            # the order counts when LDAC was first
            assert 0xFFFFF2FB in first, where
            if spot < load - 0.15:
                assert first[0] == 0xFFFFF2FB, where
            first.remove(0xFFFFF2FB)
        # The level when LOAD fell. The README leaves out the next 270 ns.
        moves = [(spot, 0), (spot + 0.25, 1)] if pulse else [(spot, level)]
        if not any(load - 0.01 < t < load + 0.28 for t, _ in moves):
            then = [v for t, v in moves if t < load]
            assert first[0] >> 2 & 1 == (then[-1] if then else 1 if pulse else level ^ 1), where
        for w, c in ((first[0], cmd), (second[0], follow)):
            assert w >> 3 == 1 << 11 | c and w & 3 == 0, where
        assert second[0] >> 2 & 1 == level, where
        assert not await b.rx_level(0), where
    dut._log.info('%d places', n)
