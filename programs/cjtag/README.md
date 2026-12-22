# cjtag

Compact JTAG, IEEE 1149.7 with the OScan1 format on two wires, probe and
target. Sealed list #14; decoder `cjtag`.

- `cjtag_probe` makes escapes, sends the activation code and runs OScan1 scans.
  Each scan is three TCKC cycles: inverse of TDI, TMS, then TDO from the target.
- `cjtag_target` is an adapter for a four-wire TAP. It counts escape edges,
  checks the activation code, and turns each scan into one TCK cycle.

Pins and configuration:

- Probe: TCKC on engine pin 0, TMSC on engine pin 1 with its output enable.
  `SIDE_BASE` 0, `OUT_BASE` 1, `IN_BASE` at the input that reads TMSC.
- Target: TCKC on input 0 and TMSC on input 1, `IN_BASE` 1. TCK, TMS and TDI
  are engine pins 0, 1 and 2. The TMSC pad takes the TDO input as its source
  (crossbar passthrough) and engine pin 3's output enable.
- TMSC needs a bus keeper, as the standard says.
- `DIV` 0x200 for the probe gives a scan of 29 ticks, 3.9 us. The target runs
  at `DIV` 1.0.

Host words to the probe: a command, then a data word (an escape has none). Bits
4:0 are n - 1.

| Bits 6:5 | Action | Data word |
| --- | --- | --- |
| 01 | escape with n edges: 8 reset, 6 select, 4 deselect | none |
| 10 | n bits as they are, one in each TCKC cycle | bit 0 first |
| 00 | n scans, at most 16 | bit 2i is the inverse of TDI, bit 2i + 1 is TMS |

Scans push one word with TDO in the top n bits, the last scan in bit 31.
Example: `0x25`, then `0x4B`, `0x08C` selects the target and brings it online.

Tested: 0.78 MHz mean TCKC, in
[test_cjtag_chip.py](../../test/test_cjtag_chip.py). The probe runs against a
two-wire target model and against the chip's own target adapter with a TAP
model behind it. sigrok decodes the instruction and data registers in both
directions: IDCODE, a user register with seeded random words, and BYPASS. The
test checks TMSC setup, that TMSC moves with TCKC high only in the escapes, and
that the two sides never drive at once. It also covers a wrong activation code,
a reset escape while online, and a second activation. The negative control
flips one TDO bit, and removes two edges from the escape.

ISA features used: side-set, pattern waits for "TCKC or TMSC changed", and a
crossbar passthrough with an engine output enable.

Limits: OScan1 and the short activation code only. The other scan formats, the
long form with a check packet, star topology and the CP CRC are not done. The
target sees an escape while online only in the first cycle of a scan. Offline
it does not pass four-wire JTAG on.

Source: general knowledge of IEEE 1149.7 and IEEE 1149.1. Neither standard was
opened in this session. The sigrok decoder was read for its channels and
output, and its escape counts, 12-bit activation length and OScan1 order agree
with what is built here.
