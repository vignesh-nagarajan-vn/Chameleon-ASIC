"""SPI boot and keyboard reports. USB requests never reach this interface."""

from pathlib import Path

from chameleon import asm, host

FIRMWARE = Path(__file__).resolve().parents[1] / 'firmware' / 'usb_dev.cham'
REPORT = 0x308
BIT = 40


def lane_regs():
    # MSB-first lane registers, left aligned. Preset A is CRC-16/USB.
    common = [(host.L_DIV, BIT * 256), (host.L_CRC_POLY, 0x8005_0000),
              (host.L_CRC_INIT, 0xFFFF_0000), (host.L_CTRL, 0x610)]
    tx = common + [(host.L_CRC_XOROUT, 0xFFFF_0000)]
    rx = common + [(host.L_SYNC, host.lane_sync(0x01, 8)),
                   (host.L_CRC_RESIDUE, 0x800D_0000)]
    # CRC-5/USB, residue 0b01100 in the lane's shift direction.
    rx += host.lane_crc_preset('b', 5, 5, 31, 31, residue=12)
    return ([(host.lane_addr(0, r), v) for r, v in tx]
            + [(host.lane_addr(1, r), v) for r, v in rx])


def writes(pair_pins=(0, 1)):
    programs = asm.assemble_file(str(FIRMWARE))
    for p in programs:
        assert p.base + len(p.words) <= 0x300, 'code overlaps USB state'
        yield p.base, p.words
    for addr, value in lane_regs():
        yield addr, [value]
    dm, dp = pair_pins
    yield host.X_LANE_IN, [host.lane_input_selects(
        lane1_p=host.in_pin_uio(dm), lane1_n=host.in_pin_uio(dp))]
    oe = host.src_lane(0)
    yield host.xbar_bidir_addr(dm), [host.route(oe, oe_src=oe)]
    yield host.xbar_bidir_addr(dp), [host.route(host.src_lane(0, n=True), oe_src=oe)]
    for engine in (1, 0):
        cfg = host.cfg_words(programs[engine].config(), 0x100, in_right=False)
        yield host.engine_addr(engine, host.CFG0), cfg
        yield host.engine_addr(engine, host.CONTROL), [host.CTRL_START]


def key(report):
    if len(report) != 8:
        raise ValueError('expected one 8-byte boot keyboard report')
    yield REPORT, [int.from_bytes(report[i:i + 4], 'little') for i in (0, 4)]
    yield host.global_addr(host.G_FLAGS_SET), [2]


async def load(spi, pair_pins=(0, 1)):
    for addr, words in writes(pair_pins):
        await spi.write(addr, words)


async def send_key(spi, report):
    """One outstanding report. Call again only after the host ACKs it."""
    for addr, words in key(report):
        await spi.write(addr, words)
