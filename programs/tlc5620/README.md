# tlc5620

TI TLC5620 quad 8-bit DAC serial interface, both sides: controller
(`tlc5620_controller.cham`) and DAC (`tlc5620_dac.cham`). Sealed list #9;
decoder `tlc5620`. Engine only.

A command is 11 bits, MSB first: DAC select A1 A0, range RNG, D7 to D0. The
DAC takes DATA on the falling edge of CLK. LOAD low writes the selected
register. The outputs follow while LDAC is low, or when it falls.

## Controller

Pins: CLK, DATA, LOAD and LDAC on engine pins 0 to 3 (`uo_out[3:0]` on engine
0). `OUT_RIGHT` 0, `PULL_BITS` 16, `SIDE_BASE` 0, `OUT_BASE` 1. `DIV` 0x3C0
gives CLK = 1 MHz, the datasheet's maximum. A tick is a quarter of a CLK
period.

Host word, 16 bits:

| Bits | Meaning |
|---|---|
| 15 | LDAC level during the frame. 0: the output follows at once |
| 14:4 | The command |
| 3 | 1: pulse LDAC low after LOAD (with bit 15 = 1) |

Example: DAC C, range 2, value 0x3C, output at once: `0b10_1_00111100 << 4`.

LOAD and LDAC are low for 2 ticks (500 ns at 1 MHz; the minimum is 250 ns).
DATA is stable for 2 ticks on each side of the falling edge.

## DAC

Pins: CLK, DATA, LOAD and LDAC on engine inputs 0 to 3 (`ui_in[3:0]`).
`IN_RIGHT` 0, `IN_BASE` 1, `DIV` 1.0, and a glitch filter of 4 clocks on DATA.
The filter is needed: it delays DATA so that the engine reads the value from
the time of the CLK edge.

RX words:

| Word | Meaning |
|---|---|
| marker 1, bits, LDAC, 0, 0 | LOAD fell. The last 11 bits are the command: `(w >> 3) & 0x7FF`. `w.bit_length() - 4` is the number of clocks. Bit 2 is the LDAC level |
| `0xFFFFF2FB` | LDAC fell: all stored registers go to the outputs. Also sent once at the start if LDAC is tied low |

A word below 0x4000 is a frame with fewer than 11 clocks. More than 11 is
allowed (the datasheet's two-byte mode); the DAC uses the last 11.

## Tested

In [test_tlc5620_chip.py](../../test/test_tlc5620_chip.py), all at 1 MHz:

- controller: ten commands, queued in pairs that run back to back, with
  direct writes and with four stored writes and one update. Every datasheet
  time limit is checked on the pins. A DAC model and sigrok both read the
  commands, the register writes and the output voltages;
- DAC: random commands from a test controller with 250 ns LOAD and LDAC pulses,
  LDAC falling as LOAD rises, two frames back to back, 11 and 16 clocks, on
  all four phases of the engine's slot. Sigrok reads the same waveform;
- negative: a flipped DATA bit, a lost CLK pulse and a late DATA edge are each
  reported.

ISA features used: `wait pattern` on three pins at once, side-set, a marker
bit in `ISR`.

LDAC may move at any time while CLK is low, also right before CLK rises: the
datasheet sets no time between the two. A frame whose LDAC moves right before
the last CLK edge is reported too, also with the shortest LOAD pulse
([FV-54](../../docs/firmware-verification.md)).
[test_cross_tlc5620_load_chip.py](../../test/test_cross_tlc5620_load_chip.py)
moves and pulses LDAC in steps of 50 ns around the last edge and around LOAD, and
[test_tlc5620_dac.py](../../tools/tests/test_tlc5620_dac.py) does it at every clock
on the golden model.

## Limits

- The DAC side needs DATA valid for 67 ns after the falling CLK edge. The
  datasheet allows 50 ns. It needs no setup time.
- The DAC side looks for LOAD and LDAC while CLK is low. An LDAC pulse that
  starts while CLK is high, or less than 17 ns after CLK falls, is seen only if
  it is still low 270 ns after that fall. One that starts and ends while LOAD is
  low can be missed.
- LDAC must be high for 4 us between two updates. After less, the second one can
  be missed, and under 2.5 us a bit of a frame can be wrong.
- When LDAC falls less than 270 ns after LOAD, the two words can come in either
  order. The registers and the outputs end the same.
- When LDAC rises less than 270 ns after LOAD fell, bit 2 can already be 1.
- The RX FIFO holds 2 words. The program drops a word when it is full, and
  `RX_OVERFLOW` is set. At 1 MHz a host with a 5 MHz SPI must read all the
  time.
- The program reports register values. The analog output needs a real DAC.

Source: the TI TLC5620C/TLC5620I datasheet, opened in this session (the copy on
mikrocontroller.net). The programs were first written from general knowledge.
The time limits in the test come from its table of recommended operating
conditions, and the behavior was compared with its text on the data interface.
