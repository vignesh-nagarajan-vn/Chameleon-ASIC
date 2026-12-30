# am230x

Aosong AM230x (AM2302, DHT22) single-wire sensor bus, two roles: the host that
reads a sensor, and the sensor. Sealed list #23; decoder `am230x`. Engine only, no lane.

Pins and configuration: SDA is engine pin 0 and input 0, open drain. The
output latch stays 0 and the program turns the output enable on to pull the
line low. The bus needs its pull-up. One tick is 1 us: `DIV` 15.0 (0xF00).
`IN_BASE` 0 and `IN_RIGHT` 0 for both. The host program also needs `OUT_RIGHT`
1, `AUTOPUSH` 1 and `PUSH_BITS` 32. The sensor program needs `OUT_RIGHT` 0.

## Host (`am230x_host.cham`)

One TX word starts a reading:

| Bits | Meaning |
|---|---|
| 31:16 | pause before the start pulse, in units of 64 us. 31250 is 2 s, the shortest time between readings |
| 15:0 | length of the start pulse in us, 800 to 20000 (1000 is typical) |

It gives two RX words: humidity in 31:16 (0.1 %) and temperature in 15:0
(0.1 C, bit 15 is the sign), then the checksum in 7:0. The host adds the four
bytes and compares. 0xFFFFFFFF in place of either word ends the reading: no
sensor answered, or the line stood still for more than 200 us. The program
waits before a new reading while the RX FIFO is full.

Example: 0x7A1203E8 waits 2 s and reads. 0x028C015F and then 0x000000EE mean
65.2 % and 35.1 C.

## Sensor (`am230x_sensor.cham`)

A TX word is a new reading in the same layout. The program adds the checksum
and answers every start pulse longer than 500 us, 30 us after the line goes
high. With no new word it repeats the last reading, which it keeps at label
`last` in program memory. There are no RX words.

The bit times are the usual typical values: response 80 us low and
80 us high, bits 50 us low and 26 or 72 us high, end 50 us low. A 1 is 2 us
longer than typical, because a slow wire takes from its high time. The data
sheet allows 68 to 75 us.

## Tested

In [test_am230x_chip.py](../../test/test_am230x_chip.py). A reading takes about
5 ms, so the tests run at 7.5 times the nominal rate: `DIV` is 2.0 in place of
15.0 and the decoder gets a sample rate 7.5 times lower. The programs and the
tick counts are the same.

- host: two queued readings from a sensor model with random times inside the
  ranges in the test's `LIMITS`, one below zero, with the start pulse and the pause
  measured;
- host errors: no sensor, a sensor that stops after 5 bits, a wrong checksum;
- sensor: a 300 us pulse gets no answer, two starts get the same reading, and
  every time on the line is inside the same ranges;
- sigrok reads all bytes, humidity, temperature and checksum;
- negative control: a 0 made as long as a 1, and a bit that is too long.

ISA features used: `WAIT` with timeouts, `LD` and `ST`.

## Limits

- The engine does not check the checksum. The host does.
- After an error the host must leave the sensor time to finish before it starts
  again. The pause field does this.
- The DHT11 needs a start pulse of 18 ms, which fits the word. Its data layout
  is different and it is not tested.
- The committed tests run only at 7.5 times the nominal rate. The host test (two
  readings) and the sensor test also passed once at the nominal rate, by hand, at
  RTL with other random seeds.

Source: general knowledge of the AM2302 and DHT22 (typical bit times and their
ranges). No datasheet was opened. The decoder was read, and it accepts wider
ranges than the test's `LIMITS`.
