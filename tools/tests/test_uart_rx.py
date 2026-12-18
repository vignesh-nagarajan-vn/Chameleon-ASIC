"""Exercise UART RX with externally generated 8N1 input waveforms."""

import os

import pytest

from chameleon import asm, model, sim

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UART_RX = os.path.join(ROOT, 'programs', 'uart_rx', 'uart_rx.cham')


@pytest.mark.parametrize('div', [0x200, 0x300, 0x4e2])
@pytest.mark.parametrize('phase', range(8))
def test_receive_back_to_back_frames(div, phase):
    data = [0x00, 0xff, 0xa5, 0x5a, 0x01, 0x80]
    period = 8 * div / 256
    start = 100 + phase

    def line(clock):
        bit = int((clock - start) / period) if clock >= start else -1
        if bit < 0 or bit >= 10 * len(data):
            return 1
        byte, offset = divmod(bit, 10)
        if offset == 0:
            return 0
        if offset == 9:
            return 1
        return (data[byte] >> (offset - 1)) & 1

    m = model.Model()
    (program,) = asm.assemble_file(UART_RX)
    m.load_program(0, program, start=True, div=div, in_base=0, in_right=1,
                   autopush=1, push_bits=32)
    received = []

    def feed(mm):
        mm.pad_in[0] = line(mm.cycle)
        value = mm.host_pop(0)
        if value is not None:
            received.append(value)

    sim.run(m, int(start + (len(data) * 10 + 3) * period), on_clock=feed)
    assert received == data
    assert m.engines[0].status == model.RUNNING
