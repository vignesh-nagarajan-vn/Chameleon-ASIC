# sdq

TI SDQ single-wire interface, host and device. Sealed list #20; decoder
`sdq`. Written from the bq26100 datasheet (SLUS696C, section 6.6), and checked
against the timing table of the bq2022A.

Both programs use engine pin 0 and engine input 0 on the SDQ line, which
needs a pull-up. The output latch stays 0 and the output enable pulls the line
low. `DIV` 0xF00 gives a tick of 1 us. `OUT_RIGHT` 1, `IN_RIGHT` 1,
`OUT_BASE` 0, `IN_BASE` 0.

## Host: sdq_host.cham

| TX word | Action | RX word |
|---|---|---|
| `0x100` | Reset, then look for a presence pulse | `0x101` a device answered, `0x103` none did, `0x100` the line is held low |
| byte | Write 8 slots, bit 0 first | The byte as the line showed it |
| `0xFF` | Read 8 slots (a read slot is a written 1) | The byte read |

Example: `0x100`, `0x33`, then eight times `0xFF` reads the 64-bit ID.

Timing: slot 75 us, a 1 is low for 6 us, a 0 for 65 us, sample at about
13 us. Reset is low for 501 us and high for at least 480 us.

## Device: sdq_device.cham

Answers a reset with a presence pulse, and Read ID (0x33) from the two words
at label `id` in program memory, without the host. The first bit on the line is
bit 0 of the first word. After Skip ID (0xCC), or after the ID, it sends each
byte written on the bus to the host as an RX word. If the FIFO is full the
byte is dropped (`RX_OVERFLOW`).

Timing: presence pulse 25 us after the reset, 121 us long. Data are sampled
30 us into a slot. A 0 is held for about 43 us. A low of 230 us or more is a
reset at any point.

## Tested

In [test_sdq_chip.py](../../test/test_sdq_chip.py):

- At the datasheet's rate: reset, presence and a command between the two
  engines.
- At 15 times the nominal rate, with the divider and the decoder's sample rate
  scaled by the same factor: the host against device models with the shortest
  and longest presence and data times, and the device against host models with
  low times of 3 to 13 us and 60 to 110 us and slots of 64 to 120 us.
- Random IDs with their CRC, bytes back to back, a reset in the middle of a
  byte and of an ID.
- Low times, slots, recovery and reset times on the pins.
- sigrok reads the same bytes and reset pulses. Its `bitrate` option is set
  to the 75 us slot. Its default is a faster variant.
- Negative control: no device, a line held low, a flipped bit in an ID (found
  by the decoder and the CRC), and a device that lets go of its data at 9 us.

A session that had not read the programs tested them again in
[test_cross_sdq_chip.py](../../test/test_cross_sdq_chip.py): devices and hosts at
the corners of the timing table, no device, a shorted line, and a reset in the
middle of a command and of an ID. It found no fault.

ISA features used: `LD` for the ID, timed waits for the reset, and
`OUT pindirs` for open drain.

## Limits

- The device needs 3 us of recovery between slots. The datasheet allows 1 us.
- The device pulls a read 0 low 1 to 4 us after the slot begins.
- The device ignores Match ID and Search ID until the next reset.
- The host does not make the 7 V programming pulse.
- sigrok reads a presence pulse shorter than 1.2 slots as a 0 bit.

Source: TI bq26100 datasheet SLUS696C, opened in this session (sections 6.6
and 7.5). Only the timing lines of the bq2022A datasheet were read. The sigrok
decoder's source was read for its options and output.
