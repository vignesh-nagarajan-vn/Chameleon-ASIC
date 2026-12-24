# ook_sensor

Wireless weather sensors with on-off keying: one program sends the frames of different makers, and a table in the shared memory says what the pulses look like. Two tables were judged by rtl_433, an AcuRite 609TXC and a Fine Offset WH2. Not on the sealed list.

**There is no radio.** The pin is the signal that keys a 433 MHz transmitter, in simulation.

## Pins and Settings

- **Pin:** engine pin 0, 1 = carrier on, 0 when idle.
- **Settings:** `OUT_RIGHT` 0, all else at reset values. One tick is 1 us: `DIV` = 15.0 (`0xF00`).

## Host Word and Table

One host word sends one table. Bits 9:0 are its address. Several tables can lie in memory at once, and the host sends them in any order without loading a program again.

| Word | Meaning |
|---|---|
| +0 | Symbol of a 0 bit: mark in bits 15:0, then gap in bits 31:16, in us |
| +1 | Symbol of a 1 bit |
| +2 | Start symbol, once before the bits. Mark 0: none |
| +3 | End symbol, once after the bits. Mark 0: only its gap, on top of the gap of the last bit |
| +4 | Number of bits |
| +5 | How many times the frame is sent |
| +6 on | The bits, the first one in bit 31 |

A mark takes 3 to 65535 us, a gap 58 to 65535 us. Both are exact to a clock, on every path through the program.

## The Two Sensors

| | AcuRite 609TXC | Fine Offset WH2 |
|---|---|---|
| Bit in | the gap | the mark |
| 0 | 500 us on, 1000 us off | 1524 us on, 1036 us off |
| 1 | 500 us on, 2000 us off | 544 us on, 1036 us off |
| End | 500 us on, 8900 us off | 30 ms more off |
| Frame | 40 bits: id, status 2, temperature x 10 in two's complement, humidity, sum of the 4 bytes | 48 bits: 0xFF, type 4, id, temperature x 10 as sign and magnitude, humidity, CRC-8 with polynomial 0x31 |
| Sent | 3 times | 2 times |

The host computes the checksum and writes the frame into the table. A third sensor with this kind of pulses needs only another table.

ISA features used: `ld xy` for a symbol, `ld` and `st` for counters, `call`, `wait ticks`.

## Tested in Simulation

- **rtl_433**, at the real rate ([weather_rtl433.py](../../test/judges/weather_rtl433.py)): two random readings of each sensor, the makers in turn, both tables in memory. rtl_433 has all its default decoders on. It must name the sensor, id, temperature and humidity, and nothing else. Controls: a wrong checksum, and one wrong word in the program.
- **Chip test**, 187.5 times faster ([test_cross_ook_sensor_chip.py](../../test/test_cross_ook_sensor_chip.py)): the four frames that rtl_433 has read, random readings, and random tables whose every mark and gap is measured. Two controls must fail.

## Limits

- Transmit only. No Manchester code and no frequency keying.
- The gap of 8900 us and the pause of 30 ms were chosen to suit rtl_433. They were not compared with a real sensor.
- The time between two transmissions is up to the host.

Source: the formats as rtl_433 23.11 describes them, in `src/devices/acurite.c` and `src/devices/fineoffset.c`. The judge and the source are therefore the same project. No maker's document was opened.
