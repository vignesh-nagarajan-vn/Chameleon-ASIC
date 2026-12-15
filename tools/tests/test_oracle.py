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
