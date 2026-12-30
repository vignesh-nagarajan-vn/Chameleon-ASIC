# onewire_link

Dallas/Maxim 1-Wire link layer, controller. Sealed list #8; decoder `onewire_link`.

Pins and configuration: DQ on engine pin 0 and engine input 0, open drain with
an outside pull-up. Engine only. `OUT_RIGHT` 1, `IN_RIGHT` 0, `OUT_BASE` 0,
`IN_BASE` 0. One program serves both speeds: `DIV` 0x0F00 (tick 1 us) is
standard speed, `DIV` 0x01E0 (tick 1/8 us) is overdrive. To change speed after
an Overdrive-Skip command, stop the engine, write `DIV` and start it. A start
does not change the pins.

| Time in ticks | Value | Standard | Overdrive |
|---|---|---|---|
| Reset low | 500 | 500 us | 62.5 us |
| Presence sample after the release | 70 | 70 us | 8.75 us |
| Reset high | above 500 | above 500 us | above 62.5 us |
| Write 1 or read low | 9 | 9 us | 1.1 us |
| Sample after the falling edge | 14 | 14 us | 1.75 us |
| Write 0 low | 64 | 64 us | 8 us |
| Recovery after a write 0 | 18 | 18 us | 2.25 us |
| Slot | 82 | 82 us | 10.25 us |

Host words: bits 7:0 are `n`, bits 31:8 are data, first bit in bit 8.

| `n` | Action | Reply |
|---|---|---|
| 0 | Reset and presence detect | 0b01 a device answered, 0b11 none, 0b00 the line is stuck low |
| 1 to 24 | `n` time slots. Data 0 writes a 0. Data 1 writes a 1 or reads | The `n` sampled bits, last one in bit 0 |
| 0x80 | Search triplet: reads a ROM bit and its complement, then writes the direction. Data is `0b11 \| direction << 2` | Bit, complement, direction taken (bits 2, 1, 0) |

Example: `0x00003308` sends Read ROM (0x33), then `0xFFFFFF18` reads 24 bits.
The triplet uses the host's direction only where the devices differ, so a ROM
search needs one word per ROM bit. Every word gives one reply, so read the RX
FIFO as fast as words are sent.

Tested: standard and overdrive speed at their nominal rates, in
[test_onewire_link_chip.py](../../test/test_onewire_link_chip.py). Device
models answer with presence pulses near the ends of the allowed window and
hold a read 0 only until the last allowed moment. The test covers Read ROM,
Overdrive-Skip, random data written and read back with a CRC-8, the first six
steps of a ROM search among two devices, an empty bus and a shorted bus. It
measures the low, slot, recovery and reset times on the pins, and checks every
bit and presence flag from sigrok. The negative control uses a wrong CRC-8
from the device, a stretched low pulse and a shortened slot.

ISA features used: `WAIT ticks`, `OUT pindirs` for open drain, calls.

Limits: the device role is not written. There is no strong pull-up for
parasite power. The host computes the CRC-8. The model line rises in 0.3 us.
In overdrive the line must rise within 0.5 us of a release to read a 1
([measured](../../docs/slow-wires.md)). A reset
pulse starts at least 5 us after the end of a slot, also in overdrive.

Source: general knowledge of the Maxim 1-Wire documents (DS18B20 and DS2431
datasheets, application notes 27 and 187). None was opened in the session that
wrote this. The time windows agree with the constants in sigrok's decoder, which
was read for its options and output. The DS2431 and DS18B20 data sheets were opened
later ([FV-51](../../docs/firmware-verification.md)): the slot and the pause before a
reset became longer. The recovery times are checked in
[test_cross_onewire_link_chip.py](../../test/test_cross_onewire_link_chip.py).
