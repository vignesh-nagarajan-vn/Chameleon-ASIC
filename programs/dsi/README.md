# dsi

DSI (Digital Serial Interface), the lighting interface that came before DALI.
Two roles: the controller that sends dimming levels, and the control gear
(ballast side) that receives them. Sealed list #31; decoder `dsi`. Engine only,
no lane.

Frame: 21 line bits of 833 us +-10 %. A start bit 1, eight data bits MSB first,
each sent as the bit and then its complement, and four stop bits 0. The line idles at 0. At
least 5 ms of settling time follows. The 1200 bit/s of the interface are line
bits, so a data bit takes 1667 us and a frame 17.5 ms. The decoder uses the
same times.

| Program | Pins | Registers |
|---|---|---|
| `dsi_controller.cham` | DSI output 0 | `OUT_RIGHT` 0, `PULL_BITS` 8, `DIV` 1562.5 (0x61A80), 8 ticks a line bit |
| `dsi_gear.cham` | DSI input 0 | `IN_RIGHT` 0, `IN_BASE` 0, `DIV` 781.25 (0x30D40), 16 ticks a line bit |

Host words: the controller takes a level, 0 to 255, in 7:0. The gear gives
one RX word per frame: the level in 7:0, or 0x100 for a broken frame. Example:
0x80 is half of the range.

The gear times each bit from the edge in the middle of the one before, so rate
errors do not add up. It reports a data bit without its edge and a missing stop
bit. After an error it waits until the line was low for longer than the data
can be. A pulse shorter than half a start bit is ignored.

The pin is a logic level. The bus itself needs its driver and supply. An
inverting driver needs the `inv` bit of the crossbar route.

Tested, in [test_dsi_chip.py](../../test/test_dsi_chip.py), at 100 times the
nominal rate: `DIV` is 100 times smaller and the decoder gets a sample rate 100
times lower. The programs and the tick counts are the same.

- controller: six queued levels, with every edge and the settling time
  measured on the pin and every byte read by sigrok;
- gear: five levels at the nominal rate and at -10 % and +10 % bit time;
- negative controls: a bit without its edge, a missing stop bit, a short pulse
  with good frames in between, and a swapped and a lost edge in a recording of
  the controller.

ISA features used: `WAIT` with timeouts, non-blocking `PUSH`.

Limits:

- One direction for each program. The answer that some gear can send back is
  not built.
- sigrok drops a frame with a missing edge only when the line stays low. With the
  line high it reads a 0. The gear program reports both.
- The DSI voltage levels are not part of the test.
- The committed tests run only at 100 times the nominal rate. By hand, one
  controller frame was simulated at the nominal rate at RTL and sigrok read its
  level. The gear was not simulated at the nominal rate.

Source: web search extracts of Tridonic's "DSI Spezifikation V2.0" (frame, 833 us
line bits, 10 % tolerance, 5 ms settling time) and of Zilog's reference design
RD0038 (idle level low). Neither document could be downloaded, so neither was
opened. RD0038 gives two stop bits, V2.0 gives four. The program sends four. The
decoder was read, and it reads only this polarity and bit time.
