"""The script that load.py sends to the board, on the RTL and seen at the pins. demoboard.py stands in for the board.

    cd test && make COCOTB_TEST_MODULES=test_load_chip PYTHONPATH=$PWD/../bringup:$PWD
"""

import os
import subprocess
import sys
import tempfile

import cocotb

import demoboard
from test import ROOT, oracle
from test_demoboard_chip import start


def script(*arguments):
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, 'loaded.py')
        subprocess.run([sys.executable, os.path.join(ROOT, 'bringup', 'load.py'), *arguments, '--out', path], check=True)
        with open(path, encoding='utf-8') as f:
            return f.read()


def heard(board, bit, baud):
    """What sigrok reads on one pin of uo_out, from the first sample of the run to the last."""
    step = 1e9 / baud / 16
    samples, at, level = [], 0, 1
    end = board.trace[-1][0] + 20e9 / baud
    for k in range(int((end - board.trace[0][0]) / step)):
        while at < len(board.trace) and board.trace[at][0] <= board.trace[0][0] + k * step:
            level = board.trace[at][2] >> bit & 1
            at += 1
        samples.append(level)
    out = oracle.decode('uart', samples, baud * 16, {'rx': 0}, {'baudrate': baud})
    return [d[2][0] for _, _, d in out if d[0] == 'DATA']


@cocotb.test()
async def load_uart(dut):
    """programs/uart_tx as load.py loads it: the bytes that the host pushes are on uo[4]."""
    board = start(dut)
    code = script(os.path.join(ROOT, 'programs', 'uart_tx', 'uart_tx.cham'))
    lines = await demoboard.run_on_board(board, code + 'asyncio.run(chip.push(0, [0x55, 0xA3]))\ntime.sleep_ms(1)\n')
    assert lines == ['uart_tx runs on engine 0'], lines
    assert heard(board, 4, 1_000_000)[-2:] == [0x55, 0xA3]
