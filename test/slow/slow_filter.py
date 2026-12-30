"""A chip test module with the glitch filter of the chip on: for each input, SLOW_FILTER clocks. The host writes it right
after the reset, as it would on a board. A test that sets the filter itself writes over this."""
import importlib
import os

import indep
import test
from chameleon import host



def with_filter(old):
    async def reset(dut):
        spi = await old(dut)
        n = int(os.environ['SLOW_FILTER'])
        pins = [host.in_pin_ui(k) for k in range(5)] + [host.in_pin_uio(k) for k in range(8)]
        await spi.write(host.X_FILTER_UI, list(host.filter_words({p: n for p in pins})))
        return spi
    return reset


test.reset, indep.reset = with_filter(test.reset), with_filter(indep.reset)
globals().update({k: v for k, v in vars(importlib.import_module(os.environ['SLOW_MODULE'])).items() if not k.startswith('__')})
