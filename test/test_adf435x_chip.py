"""The ADF4351 synthesizer through the chip pins (public draw #65): six 32-bit
registers for one frequency, from the data sheet's equations."""

import cocotb

from test import reset
from draw_bench import (DrawBench, SpiLink, SPI_PINS, SPI_CHANNELS, rng, stack, named, refused)

SIGROK_ID = 'adf435x'
RATE = 16e6
POWER = ('-4dBm', '-1dBm', '+2dBm', '+5dBm')


def onoff(v):
    return ('Disabled', 'Enabled')[v]


async def synthesizer(b, taken):
    """A 32-bit shift register, taken when LE (CS_N) rises. The lowest three
    bits are the address."""
    clk, data, _, le = SPI_PINS
    bits, level = [], (b.pin(clk), b.pin(le))
    while True:
        await b.changed.wait()
        now = b.pin(clk), b.pin(le)
        if now[0] and not level[0]:
            bits.append(b.pin(data))
        if now[1] and not level[1]:
            assert len(bits) == 32, len(bits)
            word = int(''.join(map(str, bits)), 2)
            taken.append((word & 7, word))
            bits = []
        level = now


def registers(khz, power, reference=25000):
    """Registers 5 to 0 for an output in kHz, 25 MHz reference, 25 kHz steps
    of the oscillator (MOD 1000). RFout = (INT + FRAC / MOD) * fPFD / divider."""
    divider = next(k for k in range(7) if khz << k >= 2200000)
    steps = round((khz << divider) / (reference / 1000))
    whole, fraction = divmod(steps, 1000)
    lines = {
        5: ['LD Pin Mode: Digital Lock Detect'],
        4: ['Output Power: ' + POWER[power], 'Output Enable: Enabled', 'AUX Output Power: -4dBm',
            'AUX Output Select: Divided Output', 'AUX Output Enable: Disabled', 'MTLD: Enabled',
            'VCO Power-Down: VCO Powered Up', 'Band Select Clock Divider: 200',
            'RF Divider Select: ÷%d' % (1 << divider), 'Feedback Select: Fundamental'],
        3: ['Clock Divider: 150', 'Clock Divider Mode: Clock Divider Off', 'CSR Enable: Disabled',
            'Charge Cancellation: Disabled', 'ABP: 6ns (FRAC-N)', 'Band Select Clock Mode: Low'],
        2: ['Counter Reset: Disabled', 'Charge Pump Three-State: Disabled', 'Power-Down: Disabled',
            'PD Polarity: Positive', 'LDP: 10ns', 'LDF: FRAC-N',
            'Charge Pump Current Setting: 2.50mA @ 5.1kΩ', 'Double Buffer: Disabled',
            'R Counter: 1', 'RDIV2: Disabled', 'Reference Doubler: Disabled',
            'MUXOUT: Digital Lock Detect', 'Low Noise and Low Spur Modes: Low Noise Mode'],
        1: ['MOD: 1000', 'Phase: 1', 'Prescalar: 8/9', 'Phase Adjust: Off'],
        0: ['FRAC: %d' % fraction, 'INT: %d' % whole]}
    words = {
        5: 1 << 22 | 3 << 19, 3: 150 << 3, 1: 1 << 27 | 1 << 15 | 1000 << 3,
        4: 1 << 23 | divider << 20 | 200 << 12 | 1 << 10 | 1 << 5 | power << 3,
        2: 6 << 26 | 1 << 14 | 7 << 9 | 1 << 6, 0: whole << 15 | fraction << 3}
    order = range(5, -1, -1)
    return ([(k, words[k] | k) for k in order],
            [t for k in order for t in ['Register: %d' % k] + lines[k]])


def check(samples, want):
    got = [t for _, t in named(SIGROK_ID, stack([('spi', {}), (SIGROK_ID, {})], samples, RATE,
                                                SPI_CHANNELS))]
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_adf435x_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('adf435x')
    link, taken = await SpiLink(b).open(2), []
    await b.wait(2)
    cocotb.start_soon(synthesizer(b, taken))
    writes, want = registers(r.randrange(35000, 4400000), r.randrange(4))
    await link.many([list(word.to_bytes(4, 'big')) for _, word in writes])
    assert taken == writes, taken
    samples = b.samples(SPI_PINS, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + ['INT: 22']))
    rise = [t for t, v in b.edges(SPI_PINS[0]) if v][-10]
    dut._log.info(refused(check, b.samples(SPI_PINS, RATE,
                                           flip=[(SPI_PINS[1], rise - 0.15, rise + 0.15)]), want))
