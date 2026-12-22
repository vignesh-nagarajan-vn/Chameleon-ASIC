# microwire

National Semiconductor Microwire, two roles: a controller for 93C46 class
devices, and the device itself (a 93C46 EEPROM). Sealed list #7; decoder
`microwire`. Engine only, no lane.

## Controller (`microwire_controller.cham`)

Pins and configuration: SK engine pin 0, SI (DI of the device) pin 1, SO (DO
of the device) input 2, CS pin 3, active high. `OUT_RIGHT` 0, `IN_RIGHT` 0,
`OUT_BASE` 1, `IN_BASE` 2, `SIDE_BASE` 0. An SK period is 15 ticks, high 9
and low 6. `DIV` 0x100 gives 1 MHz, the highest rate of the NM93C46. A larger
`DIV` gives a slower clock. SO is read two ticks before the next rise of SK,
so the device has 13 ticks (867 ns at 1 MHz) to change it.

Host words, two for each transaction:

| Word | Bits | Meaning |
|---|---|---|
| header | 31:27 | command bits minus 1 |
| | 26:16 | status time limit, in units of 1024 ticks (68 us at 1 MHz) |
| | 15:8 | words to read |
| | 7 | 1: check the status after the command |
| | 4:0 | bits per word minus 1 (15 for a x16 device, 7 for x8) |
| command | 31:0 | start bit, opcode, address and data to write, first bit in bit 31 |

Each word read comes back as one RX word. A status check adds one RX word
whose bit 2 is 1 if the device was still busy at the time limit. Example, on a
93C46: `0xC03B0080, 0xA2D5E680` writes 0xABCD to address 5 with a status limit
of 4 ms, and `0x4000010F, 0xC2800000` reads it back.

## EEPROM (`microwire_eeprom.cham`)

Pins and configuration: the same pin numbers, SO is pin 2 and is driven only
while the device talks. `OUT_RIGHT` 0, `IN_RIGHT` 0, `OUT_BASE` 2, `IN_BASE`
1, `DIV` 0x100. No host words. READ, WRITE, ERASE, EWEN, EWDS, ERAL and WRAL
run without the host. The 64 words of 16 bits are in program memory from the
last word of the program (label `mem`) on. The host loads them before the
start and can read them after a stop. Writes are locked after a load. A write
that loses CS before D0 is dropped.

## Tested

In [test_microwire_chip.py](../../test/test_microwire_chip.py), at 1 MHz:

- the controller against a 93C46 model with random delays of 100 to 500 ns on
  SO: eight queued transactions, a read of two words, a status check that sees
  busy and then ready, and a device that never gets ready;
- the pin timing expected of a 93C46: SK high and low, SI setup and hold, CS
  setup and the 250 ns with CS low between transactions;
- the EEPROM with a bit-banged controller, 267 ns of CS low after a write, and
  the final memory read back over the host interface;
- every selection decoded by sigrok, bit for bit;
- negative control: a flipped SI bit, a flipped SO bit, a missing 0 before D15,
  a lost start bit and a lost clock are all reported.

ISA features used: side-set clock, pattern waits, timed waits, `LD` and `ST`
with an index, jump tables in program memory.

## Limits

- A command and its data have at most 32 bits. That covers the 93C46 to 93C86
  in both organizations. Devices with longer commands need a second program.
- The controller does not check the 0 before the first data bit.
- The EEPROM needs SI to hold until SK falls. Microwire controllers change SI
  at that edge.
- The EEPROM releases SO up to about 400 ns after CS falls. A real
  93C46 is expected to do it within 100 ns.
- The EEPROM reads one word per selection. The busy time after WRITE and ERASE
  is under 1 us, and about 26 us after ERAL and WRAL, not milliseconds.
- The memory is in SRAM and does not survive power-off.

Source: general knowledge of the 93C46 family (instruction set, 1 MHz clock, 250
ns, 500 ns and 100 ns limits). No datasheet was opened. The decoder was read for
its channels and output format, and for the edges on which it samples SI and SO.
