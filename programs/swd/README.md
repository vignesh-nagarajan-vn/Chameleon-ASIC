# swd

An Arm Serial Wire Debug (SWD) controller, added after the RTL freeze as
part of the blind protocol challenge. Engine only, but the engine runs each
transaction itself rather than replaying host-built bits:

- sends the 8-bit request and the turnaround cycle;
- reads the 3-bit ACK and branches on it;
- on OK, reads 32 bits and checks the parity with the ALU, or computes the
  parity of the host's write data and sends it;
- on WAIT or FAULT, reports the ACK and drops the write data, so the host
  FIFO stays in step.

Pins: SWCLK on engine pin 0 (side-set), SWDIO on engine pin 1, read back on
engine input 1. SWCLK is 3.75 MHz with `DIV` 1.0; a larger `DIV` slows it.
Set `OUT_BASE` 1, `IN_BASE` 1 and `IN_RIGHT` 0. With `IN_RIGHT` 1 the ACK is
read wrong and the status is 0.

Host words: a request byte from `host.swd_request(apndp, rnw, addr)`, then
for a write the data word. `host.swd_line_reset()` gives the raw words for
the line reset and JTAG-to-SWD switch (`0x100` marks a raw word). A read
returns the data and then a status word; a write or a refused request
returns the status only. Status: bit 2 OK, bit 1 WAIT, bit 0 FAULT, bit 3
read parity error. With no target on the line the pull-up reads as ACK 111, so
the status is 7.

SWCLK stops right after a transfer. ADIv5 asks for at least 8 idle clocks
before the clock stops, so end a sequence with the raw words `0x100, 0`.

The chip test `test/test_swd_chip.py` runs it against an SWD target model:
line reset, DPIDR read, a write and read back, a WAIT answer, a read with a
bad parity bit, and recovery. sigrok's `swd` decoder reads the same line.
