"""The limits of tools/chameleon/speed/targets.json at the pins of the chip.

The other chip tests of these programs start every run at the same place in the four clocks of an
engine's tick. Here each of the four places gets a run.

    cd test && PYTHONPATH=../tools/chameleon/speed make FST=-none COCOTB_TEST_MODULES=chip_limits
"""

import json
import os
import sys

import cocotb
from cocotb.triggers import ClockCycles

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..', 'test'))
import test  # noqa: E402
import test_i2c_target_chip
import test_spi_target_chip

with open(os.path.join(test.ROOT, 'tools', 'chameleon', 'speed', 'targets.json')) as f:
    LIMITS = json.load(f)


async def passes(dut, module, coroutine, half):
    """In how many of the four places does the other chip test pass?"""
    good = []
    for place in range(4):
        async def reset(d):
            spi = await test.reset(d)
            await ClockCycles(d.clk, place)
            return spi
        module.reset = reset
        try:
            await coroutine(dut, half=half)
            good.append(place)
        except (AssertionError, cocotb.triggers.SimTimeoutError) as e:
            dut._log.info('%d clocks, place %d: %s', half, place, str(e).split('\n')[0])
        finally:
            module.reset = test.reset
    dut._log.info('%d clocks: good in the places %s', half, good)
    return len(good)


async def limit(dut, module, name, rows):
    half = max(LIMITS[r]['half'] for r in rows)
    coroutine = getattr(module, name).func
    assert await passes(dut, module, coroutine, half) == 4
    assert await passes(dut, module, coroutine, half - 1) < 4


@cocotb.test()
async def chip_spi_target_limit(dut):
    await limit(dut, test_spi_target_chip, 'chip_spi_target',
                ['spi_target, one byte in a selection, ' + w for w in ('receives', 'sends')])


@cocotb.test(skip=test.oracle is None)      # sigrok sees the START that a late ACK makes
async def chip_i2c_target_limit(dut):
    await limit(dut, test_i2c_target_chip, 'chip_i2c_target_register_read', ['i2c_target, read from'])
