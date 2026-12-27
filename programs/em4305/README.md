# em4305

EM4205/EM4305 RFID reader-to-tag commands (forward link), reader and tag.
Sealed list #6; decoder `em4305`.

Three small programs:

- `em4305_reader` (engine 0) makes the field envelope: the first field stop of
  55 field periods, the leading 0, the command, address and data with all
  parities, and a pause of 320 periods. It computes the row parities, the
  column parity and the stop bit.
- `em4305_carrier` (engine 2) makes the 125 kHz square wave. Event flag 0
  starts it in step with the reader.
- `em4305_tag` (engine 1) receives commands from a demodulated field signal.
  It finds the length from the command bits with a table.

Pins and configuration:

- The envelope (engine 0 pin 0) goes to `uio[1]`, 1 = field on. A front end
  with its own oscillator can use it alone.
- The coil pin `uio[0]` has the carrier as its source and the pad of `uio[1]`
  as its output enable. It needs a pull-down.
- The tag reads engine input 0 (`ui_in[0]`).
- A 1 is 32 field periods with the field on. A 0 is 18 on, then 23 off.
- One tick is one field period: `DIV` 0x7800 at 125 kHz for the reader and the
  tag, 0x3C00 for the carrier. The tag needs `IN_RIGHT` 0.

Host words to the reader: a header, then the data if there is any. Header bits
2:0 are the command bits, bit 0 sent first. Bit 3 says that an address follows,
bits 7:4 are the address and bit 10 says that data follows. Example: write
word 4 is `0x44A`, then the data.

| Command | Bits, first sent first | Address | Data |
| --- | --- | --- | --- |
| Login | 001 | no | password |
| Write word | 010 | yes | word |
| Read word | 100 | yes | no |
| Disable | 101 | no | 0xFFFFFFFF |
| Protect | 110 | yes | word |

The tag pushes two words for each command, with the first bit received in the
highest place: the first 32 bits (12 for a read), then the rest or 0. The host
checks the parities.

Tested: at 60 times the nominal rate (7.5 MHz field) with the dividers and the
sample rate of the decoder scaled together, in
[test_em4305_chip.py](../../test/test_em4305_chip.py). sigrok decodes the coil
pin: command names, addresses, data, parities, the configuration word and the
login password. The test also checks every envelope edge, the carrier during
each field-on time, commands queued together, and the tag with a slow or a fast
reader, a command that breaks off and a gap that is not a field stop. The
negative control puts a field gap into one data bit. One command
also ran [at the real rate](../../docs/real-rate.md), outside the chip tests.

ISA features used: side-set, `LD` and `ST` with a length table, timed waits,
event flags, and a crossbar output enable from an input pin.

Limits: the answer of the tag (Manchester or biphase load modulation) is not
received or sent. The host must leave time for that answer and for the write.
The sigrok decoder reads some data rates of the configuration word in the
wrong bit order (RF/16, RF/40) and ends a command after nine 1s in a row
and a 0. The tests avoid both.

Source: general knowledge of the EM4205/EM4305 forward link and of open reader
software that uses it (bit order, command codes, 55 periods of first stop). The
times of a 0 are from page 9 of the data sheet 4205-4305-DS-01: 18 periods on,
then 14 off, and up to 23 off "improves communication robustness". The program
uses 23. The sigrok decoder was read for its channels, options and output, and
showed that it needs the gated carrier and not the envelope.
