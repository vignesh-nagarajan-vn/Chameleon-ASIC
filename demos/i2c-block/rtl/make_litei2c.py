"""Writes LiteI2C as Verilog, with its registers and its interrupt as plain ports.

    python3 make_litei2c.py OUT.v        needs migen, litex and litei2c (build.sh fetches them)

The controller is used as it is. What is here makes the ports, and checks that the registers are
where zephyr/dts says.
"""

import sys

from litei2c import LiteI2C
from litex.soc.interconnect import csr_bus
from migen import ClockDomain, Module, Signal
from litex.gen.fhdl import verilog

WIDTH = 12                                  # address bits, in words
REGISTERS = ['phy_speed_mode', 'master_active', 'master_settings', 'master_addr', 'master_rxtx',
             'master_status', 'master_ev_status', 'master_ev_pending', 'master_ev_enable']    # a word each


class Pads:
    def __init__(self):
        for name in 'scl_i', 'scl_o', 'scl_oe', 'sda_i', 'sda_o', 'sda_oe':
            setattr(self, name, Signal(name_override=name, reset=int(name.endswith('_i'))))


class Top(Module):
    def __init__(self):
        self.clock_domains.cd_sys = ClockDomain('sys')
        self.pads, self.irq = Pads(), Signal(name_override='irq')
        self.submodules.i2c = LiteI2C(60_000_000, pads=self.pads, with_irq=True)
        self.submodules.array = csr_bus.CSRBankArray(
            self, lambda name, memory: 0, data_width=32, address_width=WIDTH)
        self.bus = csr_bus.Interface(data_width=32, address_width=WIDTH)
        self.submodules.interconnect = csr_bus.InterconnectShared([self.bus], self.array.get_buses())
        self.comb += self.irq.eq(self.i2c.ev.irq)


top = Top()
assert [[c.name for c in csrs] for _, csrs, _, _ in top.array.banks] == [REGISTERS]
ports = {getattr(top.pads, n) for n in ('scl_i', 'scl_oe', 'sda_i', 'sda_oe')} | {top.irq, top.cd_sys.clk, top.cd_sys.rst}
for name in 'adr', 'we', 're', 'dat_w', 'dat_r':
    signal = getattr(top.bus, name)
    signal.name_override = name
    ports.add(signal)
verilog.convert(top, ports, name='litei2c').write(sys.argv[1])
