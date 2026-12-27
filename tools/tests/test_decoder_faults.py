"""docs/decoder-faults.md: every fault it lists is still in the pinned
decoders, and the waveforms are good ones: the decoder below reads them."""

import importlib.util
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    'decoder_faults', ROOT / 'scripts' / 'decoder_faults.py')
faults = importlib.util.module_from_spec(spec)
spec.loader.exec_module(faults)

oracle = pytest.importorskip('chameleon.oracle')

STOPS = {'rfm12-frequency': 'IndexError', 'rfm12-pattern': 'NameError',
         'nrf905-channel': 'TypeError', 'xfp-aux': 'TypeError',
         'amulet-byte': 'AttributeError', 'amulet-word': 'AttributeError',
         'avr_isp-empty': 'KeyError', 'mxc6225xu-write': 'AttributeError'}


def test_every_listed_fault_is_there():
    seen = {name: (err, gone) for name, _, _, err, gone in faults.run()}
    assert len(seen) == len(faults.CASES)
    for name, (err, gone) in seen.items():
        assert gone, name + ' reads right now: update docs/decoder-faults.md'
        assert err.split(':')[0] == STOPS.get(name, ''), name


def test_the_waveforms_carry_the_message():
    bus = faults.SPI
    out = oracle.decode(bus[0], faults.spi([[0xA6, 0x40]]), bus[3], bus[1])
    assert [d[1] for _, _, d in out if d[0] == 'DATA'] == [0xA6, 0x40]
    bus = faults.I2C
    out = oracle.decode(bus[0], faults.i2c(
        [([0xB4, 0x07], True), ([0xB5, 0xD2, 0x3A, 0x00], False)]),
        bus[3], bus[1])
    assert [d[0] for _, _, d in out if d[0] != 'BITS'] == [
        'START', 'ADDRESS WRITE', 'ACK', 'DATA WRITE', 'ACK', 'START REPEAT',
        'ADDRESS READ', 'ACK', 'DATA READ', 'ACK', 'DATA READ', 'ACK',
        'DATA READ', 'NACK', 'STOP']
    bus = faults.UART
    out = oracle.decode(bus[0], faults.uart([(0, b'\xE1' + b'03')]),
                        bus[3], bus[1], bus[2])
    assert [d[2][0] for _, _, d in out if d[0] == 'DATA'] == [0xE1, 0x30, 0x33]
