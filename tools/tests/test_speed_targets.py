"""chameleon/speed: programs that follow a clock from outside, and programs that send with a lane."""
import json

from chameleon.speed import lanes, targets
from chameleon.speed.buses import BUSES

NAME = 'spi_target, one byte in a selection, sends'


def test_the_pages_hold_the_rows():
    page = targets.PAGE.read_text(encoding='utf-8')
    assert targets.table(json.loads(targets.ROWS.read_text(encoding='utf-8'))) in page
    assert lanes.table(json.loads(lanes.ROWS.read_text(encoding='utf-8'))) in page


def test_the_limit_of_spi_target_and_a_timing_that_breaks_it():
    bus = BUSES[NAME]
    program = targets.Program(bus)
    clocks, witness, _ = targets.fastest(bus)
    assert clocks == json.loads(targets.ROWS.read_text(encoding='utf-8'))[NAME]['half'] == 17
    times = lambda n: dict(bus.slow, low=n, high=n)
    assert targets.replay(program, bus, times(clocks - 1), witness) == witness.reason
    assert [targets.replay(program, bus, times(clocks), None, k) for k in range(5)] == [None] * 5


def test_a_planted_delay_makes_it_slower_by_a_tick():
    """Between the falling clock and the new bit on the wire."""
    bus = BUSES[NAME]
    text = (targets.ROOT / 'programs' / bus.path).read_text(encoding='utf-8').split('\n')
    line = json.loads(targets.ROWS.read_text(encoding='utf-8'))[NAME]['from'][0]
    assert text[line - 1].strip().startswith('wait 0 pin 0')
    slower = targets.Program(bus, '\n'.join(text[:line] + ['    nop'] + text[line:]))
    assert targets.fastest(bus, None, slower)[0] == 17 + 4


def test_ethernet_cannot_go_faster_and_a_delay_breaks_it():
    name = 'eth10_tx'
    assert lanes.good(name, [0], 3)
    line, late = lanes.send(name, [0], 2)
    assert late
    assert not lanes.good(name, [0], 2)


def test_the_host_is_the_limit_of_can():
    frame = lanes.PROGRAMS['can_tx'][3][0]
    assert lanes.good('can_tx', frame, 2)
    assert lanes.good('can_tx', frame, 19, 0, lanes.SPI_WORD)
    assert not lanes.good('can_tx', frame, 18, 0, lanes.SPI_WORD)
