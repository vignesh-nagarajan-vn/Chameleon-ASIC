# mdio

MDIO / MDC management bus (IEEE 802.3), station manager and PHY. Sealed list
#12; decoder `mdio`.

## Station manager: mdio_sta.cham

Sends clause 22 and clause 45 frames at 2.5 MHz, the fastest MDC the standard
allows. Each frame has a preamble of 32 ones and is followed by one idle MDC
cycle, so a PHY has let go of MDIO before the next preamble. MDC rests low
between frames.

Pins and configuration: MDC on engine pin 0 (side-set), MDIO on engine pin 1
and engine input 1, with a pull-up. `DIV` 1.0, `OUT_RIGHT` 0, `IN_RIGHT` 0,
`OUT_BASE` 1, `IN_BASE` 1, `SIDE_BASE` 0. A larger `DIV` gives a slower MDC.

Host words: one TX word per frame, first bit in bit 31.

| Bits | 31:30 | 29:28 | 27:23 | 22:18 | 17:16 | 15:0 |
|---|---|---|---|---|---|---|
| Field | ST | OP | PHYAD | REGAD | 10 | data |

- Clause 22 write of 0x8000 to PHY 3, register 0: `0x51828000`.
- For a read, TA and data are ignored. The RX word has the data in bits 15:0.
  Bit 16 is 1 when no PHY drove the turnaround bit.
- Clause 45 uses ST = 00, with the device in the REGAD field.
- A write gives no RX word.

## PHY: mdio_phy.cham

Answers clause 22 reads and takes writes for one PHY address without the
host. Its 32 registers are in program memory.

Pins and configuration: MDC on engine input 0, MDIO on engine input 1 and
engine pin 1. `DIV` 1.0, `OUT_RIGHT` 0, `IN_RIGHT` 0, `OUT_BASE` 1,
`IN_BASE` 1. MDIO needs a glitch filter of 8 clocks: it delays MDIO against
MDC, so the engine reads the value from just before the MDC edge.

Host words: write `0x40 | PHY address` to the word at label `want`, and the
registers to the 32 words at `regs`, value in bits 31:16. Each write from the
station gives an RX word: register in bits 20:16, data in bits 15:0. If the
FIFO is full the word is dropped, but the register is still stored.

## Tested

At 2.5 MHz, in [test_mdio_chip.py](../../test/test_mdio_chip.py):

- The station against a PHY model whose output is wrong until 300 ns after
  MDC rises (the limit in clause 22.3.4). Reads and writes of clause 22,
  address, write, read and read-increment of clause 45, queued together.
- The PHY against a station model with an uneven MDC that moves MDIO at the
  MDC fall or 17 ns after the rise. Other PHY addresses, clause 45, a frame
  that breaks off and frames with no idle between them.
- Both engines on one wire.
- MDC period, high and low times, the station's setup and hold, and the
  PHY's 0 to 300 ns output delay, measured on the pins. No clock where both
  sides drive.
- sigrok reads the same addresses, directions and data.
- Negative control: a missing PHY, a PHY slower than 300 ns, and a flipped
  data bit.

A session that had not read the programs tested them again in
[test_cross_mdio_chip.py](../../test/test_cross_mdio_chip.py): random frames of
both clauses to several PHYs, an MDC that stops in the middle of a frame, and the
times of clause 22. It found no fault.

ISA features used: `LD` and `ST` for the register file, edge waits,
side-set, and the input filter as a delay.

## Limits

- The PHY needs MDIO stable from 70 ns before MDC rises. The standard lets a
  station go down to 10 ns.
- The PHY accepts a preamble of 24 ones or more. It does not support
  preamble suppression or clause 45.
- If a frame for this PHY breaks off, the PHY takes the next bits as the rest
  of it. MDIO has no timeout. After that it waits for a full preamble.
- Registers are plain storage. Read-only and self-clearing bits are up to the
  host.
- The station always sends the full preamble.

Source: IEEE 802.3 is not free from its publisher and was not opened. Four other
documents were. [Slides of an IEEE 802.3 ad
hoc](https://www.ieee802.org/3/cg/public/adhoc/perezaranda_NGAUTOah_190417.pdf)
quote the times of clauses 22.2.2.13 and 22.3.4. An [IEEE interpretation,
2-07/02](https://www.ieee802.org/3/interp/interp-2-0702.pdf) says that MDC may
stop. The [TI DP83848 data
sheet](https://www.ti.com/lit/ds/symlink/dp83848c.pdf), table 6-4 and figures
6-2 and 6-3, has the clause 22 frame. [Slides of IEEE
802.3ah](https://www.ieee802.org/3/efm/public/nov02/oam/pannell_oam_1_1102.pdf),
page 10, have the four clause 45 frames. Opened and compared with the program
and the tests on 2026-12-26. The programs agree with them, except for the PHY's
70 ns in the limits.
