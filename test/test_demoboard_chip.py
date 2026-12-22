"""The demo board driver against the RTL, from source files to pins.

test_bringup.py runs the self-test with the transport replaced. Here nothing
above the pins is replaced: demoboard.py copies the files the README copies,
runs the README's own commands, and moves the chip's pins the way the RP2350
would. The checks look at the pads, not at the driver.

RTL only: the driver bit-bangs its SPI, so one run is 255 ms of line time.
test_bringup.py runs the same self-test at gate level."""

import json
import os

import cocotb

import demoboard
from test import GATES, ROOT, asm, oracle

SDK = os.environ.get('TT_SDK')
SELFTEST = 'print(asyncio.run(selftest.run(chip)))\n'

ROWS = ([f'UI{n % 5} -> UO{n}' for n in range(6)]
        + [row for n in range(8) for row in (f'UIO{n} -> UO0', f'UI0 -> UIO{n}',
                                              f'UIO{n} pad loop')]
        + [f'engine {e} + IRQ' for e in range(4)]
        + ['lane 0 loop', 'lane 1 loop', 'HOST_STATUS'])


def start(dut, stuck=None):
    for pin in (dut.clk, dut.ena, dut.rst_n, dut.ui_in, dut.uio_in):
        pin.value = 0
    return demoboard.Board(dut, stuck)


def verdicts(lines):
    """({row: passed}, final result) from the printed table."""
    rows = {}
    for line in lines[:-1]:
        for verdict in (' PASS', ' FAIL'):
            if verdict in line:
                rows[line.split(verdict)[0].strip()] = verdict == ' PASS'
    return rows, lines[-1]


def spi_frames(board):
    """(MOSI bytes, MISO bytes) of every frame, from the pads by sigrok."""
    # One sample per change is enough for an edge-based decoder.
    samples = [ui >> 5 & 7 | (uo >> 7) << 3 for _, ui, uo, _ in board.trace]
    out = oracle.decode('spi', samples, 1e6, {'mosi': 0, 'clk': 1, 'cs': 2, 'miso': 3})
    return [([b.val for b in d[1]], [b.val for b in d[2]])
            for _, _, d in out if d[0] == 'TRANSFER' and d[1]]


@cocotb.test(skip=GATES)
async def board_selftest(dut):
    """README step 2, word for word, passes on a good chip."""
    board = start(dut)
    lines = await demoboard.run_on_board(board, demoboard.readme_code('2. '))
    rows, result = verdicts(lines)
    assert rows == {'HOST ID': True, **{row: True for row in ROWS}}, rows
    assert result == 'True'
    assert not board.contention, 'the board and the chip fought over a pad'
    if oracle is not None:
        mosi, miso = spi_frames(board)[0]
        assert (mosi, miso[4:]) == ([2, 0x14, 0, 0, 0, 0, 0, 0], [0x43, 0x48, 0, 2])


@cocotb.test(skip=GATES)
async def board_wrong_project(dut):
    """Without enable() the chip never answers and the ID row says so."""
    board = start(dut)
    code = demoboard.readme_code('2. ')
    enable = f'tt.shuttle.{demoboard.PROJECT}.enable()\n'
    assert enable in code
    lines = await demoboard.run_on_board(board, code.replace(enable, ''))
    assert verdicts(lines) == ({'HOST ID': False}, 'False'), lines


@cocotb.parametrize(level=[0, 1])
async def board_stuck_miso(dut, level):
    board = start(dut, {'uo7': level})
    lines = await demoboard.run_on_board(board, demoboard.readme_code('2. '))
    assert verdicts(lines) == ({'HOST ID': False}, 'False'), lines
    # The test stops before it writes anything.
    if oracle is not None:
        assert [mosi[0] for mosi, _ in spi_frames(board)] == [2]


@cocotb.test(skip=GATES)
async def board_stuck_pads(dut):
    """Two dead pads fail their own rows and no others."""
    board = start(dut, {'uio3': 0, 'uo2': 1})
    lines = await demoboard.run_on_board(board, demoboard.readme_code('2. '))
    rows, result = verdicts(lines)
    assert set(rows) == {'HOST ID', *ROWS}, rows
    assert [row for row, ok in rows.items() if not ok] == [
        'UI2 -> UO2', 'UIO3 -> UO0', 'UI0 -> UIO3', 'UIO3 pad loop']
    assert result == 'False'


def uart_code(extra=''):
    """README step 2 with the self-test call replaced by step 4."""
    code = demoboard.readme_code('2. ')
    assert SELFTEST in code
    return code.replace(SELFTEST, demoboard.readme_code('4. ')) + extra


def uio0_line(board, step_ns=500):
    """UIO0 sampled at a fixed rate from the recorded pad changes."""
    line, trace = [], board.trace
    for (at, *_, uio), (until, *_) in zip(trace, trace[1:]):
        line += [uio & 1] * (int(until // step_ns) - int(at // step_ns))
    return line, 1e9 / step_ns


@cocotb.test(skip=GATES)
async def board_uart_loop(dut):
    """README step 4 on the pads: both receivers and sigrok read the bytes.
    Then the README's driver example runs on the same session."""
    board = start(dut)
    lines = await demoboard.run_on_board(
        board, uart_code(demoboard.readme_code('Reuse the driver')))
    text = list(b'Hello')
    assert lines == [f'UART engine          PASS {text}', f'UART lane            PASS {text}',
                     'True', str([0x12345678 ^ 0xFFFFFFFF])], lines
    assert not board.contention
    if oracle is not None:
        line, rate = uio0_line(board)
        # The pad is released before and after the run and then reads low.
        line = line[line.index(1):len(line) - line[::-1].index(1)]
        assert oracle.uart_bytes(line, rate, 115200) == text


@cocotb.test(skip=GATES)
async def board_uart_stuck_pad(dut):
    """The line under test is the pad: a dead UIO0 loses every byte."""
    board = start(dut, {'uio0': 1})
    lines = await demoboard.run_on_board(board, uart_code())
    assert lines == ['UART engine          FAIL []', 'UART lane            FAIL []',
                     'False'], lines


@cocotb.test(skip=GATES)
async def board_uart_words(dut):
    """The example's program words and configurations match the assembler."""
    board = start(dut)
    code = 'import uart_loop\nprint(repr((uart_loop.TX, uart_loop.RX, uart_loop.LANE_RX)))'
    line, = await demoboard.run_on_board(board, code)
    names = ('uart_tx/uart_tx', 'uart_rx/uart_rx', 'lane_uart/lane_uart_rx')
    for name, (base, words, config) in zip(names, eval(line)):
        prog = asm.assemble_file(os.path.join(ROOT, 'programs', name + '.cham'), base=base)[0]
        assert (prog.words, prog.config()) == (words, config), name


def sdk_demoboard(folder):
    """The SDK's own DemoBoard, for a shuttle index that holds this design."""
    index = os.path.join(folder, 'shuttle.json')
    with open(index, 'w') as f:
        json.dump({'projects': [{'macro': demoboard.PROJECT, 'title': 'Chameleon',
                                 'address': demoboard.SELECT, 'clock_hz': 60_000_000}]}, f)
    ini = os.path.join(folder, 'config.ini')
    with open(ini, 'w') as f:
        f.write('[DEFAULT]\nmode = ASIC_RP_CONTROL\nforce_shuttle = sim\nlog_level = ERROR\n')
    from ttboard.boot.demoboard_detect import DemoboardDetect
    from ttboard.project_mux import ProjectMux
    from ttboard.demoboard import DemoBoard
    ProjectMux.indexfile_for_shuttle = classmethod(lambda cls, name: index)
    assert DemoboardDetect.probe(), 'the SDK finds a carrier board'
    return DemoBoard(iniFile=ini)


@cocotb.test(skip=GATES or not SDK)
async def board_real_sdk(dut):
    """The Tiny Tapeout SDK's own source between the driver and the pins."""
    board = start(dut)
    paths = [os.path.join(SDK, 'src'), os.path.join(SDK, 'microcotb', 'src')]
    lines = await demoboard.run_on_board(
        board, demoboard.readme_code('2. ').replace(SELFTEST, SELFTEST
                                                    + demoboard.readme_code('4. ')),
        make_tt=sdk_demoboard, extra_paths=tuple(paths))
    rows, _ = verdicts(lines)
    assert rows == {'HOST ID': True, **{row: True for row in ROWS},
                    'UART engine': True, 'UART lane': True}, rows
    assert [line for line in lines if line in ('True', 'False')] == ['True', 'True']
    assert not board.contention
