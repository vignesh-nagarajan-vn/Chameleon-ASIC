"""The sigrok oracle decodes known waveforms, then the model's UART output
(PLAN section 6, level L3)."""

import pytest

pytest.importorskip('sigrokdecode')

from chameleon import oracle                        # noqa: E402
from test_uart_tx import run_uart                   # noqa: E402

CLOCK = 60_000_000


def uart_line(data, period, idle=20, stop_bits=1):
    """Ideal 8N1 waveform, `period` samples per bit."""
    line = [1] * idle
    for byte in data:
        bits = [0] + [(byte >> b) & 1 for b in range(8)] + [1] * stop_bits
        for bit in bits:
            line += [bit] * period
    return line + [1] * idle


def test_known_waveform_decodes():
    # 115200 baud sampled at 1.152 MHz: 10 samples per bit.
    data = [0x00, 0xFF, 0xA5, 0x5A, 0x01, 0x80]
    line = uart_line(data, 10)
    assert oracle.uart_bytes(line, 1_152_000, 115_200) == data


def test_framing_error_is_reported():
    line = uart_line([0x55], 10)
    stop = 20 + 9 * 10 + 5          # middle of the stop bit
    line[stop - 5:stop + 5] = [0] * 10
    with pytest.raises(AssertionError):
        oracle.uart_bytes(line, 1_152_000, 115_200)


def test_wrong_baud_does_not_decode():
    data = [0xA5, 0x3C]
    line = uart_line(data, 10)
    try:
        got = oracle.uart_bytes(line, 1_152_000, 57_600)
    except AssertionError:
        return
    assert got != data


@pytest.mark.parametrize('div', [256, 512, 0x4E2])
def test_model_uart_tx_decodes_with_sigrok(div):
    """The model running programs/uart_tx produces a TX line that the
    upstream sigrok uart decoder reads as the bytes sent."""
    data = [0x00, 0xA5, 0x5A, 0xFF, 0x31]
    line, period, _ = run_uart(data, div)
    baud = CLOCK / period
    assert oracle.uart_bytes(line, CLOCK, baud) == data


def crc5_usb(bits):
    """CRC-5/USB over a list of bits, first bit first: reflected poly 0x14,
    init 0x1F, final XOR 0x1F. Returns the 5 CRC bits in send order."""
    crc = 0x1F
    for b in bits:
        crc = (crc >> 1) ^ (0x14 if (crc ^ b) & 1 else 0)
    crc ^= 0x1F
    return [(crc >> i) & 1 for i in range(5)]


def usb_ls_samples(bits, period=8):
    """Low-speed line samples (bit 0 D+, bit 1 D-) for raw packet bits:
    idle J, bit stuffing after six ones, NRZI, EOP."""
    stuffed, ones = [], 0
    for b in bits:
        stuffed.append(b)
        ones = ones + 1 if b else 0
        if ones == 6:
            stuffed.append(0)
            ones = 0
    j, k = 0b10, 0b01
    level, symbols = j, [j] * 4
    for b in stuffed:
        if b == 0:
            level = k if level == j else j
        symbols.append(level)
    symbols += [0, 0, j, j, j]
    return [s for s in symbols for _ in range(period)]


def lsb_bits(value, n):
    return [(value >> i) & 1 for i in range(n)]


def test_stacked_usb_packet_checks_crc5():
    """decode_stacked runs usb_packet on usb_signalling's output. A token's
    CRC5 decodes as good; one flipped CRC bit decodes as an error."""
    body = lsb_bits(0x2D, 8) + lsb_bits(0x05, 7) + lsb_bits(0x0, 4)  # SETUP addr 5 ep 0
    for flip, want in [(0, 'CRC5'), (1, 'CRC5 ERROR')]:
        crc = crc5_usb(body[8:])
        crc[0] ^= flip
        line = usb_ls_samples(lsb_bits(0x80, 8) + body + crc)
        low = oracle.decode('usb_signalling', line, 12_000_000, {'dp': 0, 'dm': 1},
                            {'signalling': 'low-speed'})
        kinds = {d[0]: d[1] for _, _, d in oracle.decode_stacked('usb_packet', low)}
        assert kinds['PID'] == 'SETUP' and kinds['ADDR'] == 5 and kinds['EP'] == 0
        assert want in kinds, kinds
