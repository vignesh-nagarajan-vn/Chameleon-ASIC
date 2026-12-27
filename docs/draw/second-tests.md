# Second Tests of the Signal Formats

The 75 protocols of the public draw had one test each, written by the session that wrote the program. A slip in reading a document can then be in both. This page is about group (a), the signal formats: 18 of 19 got a second test on 2026-12-26. `ir_irmp` is left out. It is unfinished and has no program. The command sets of group (b) still have one test.

How it was done, after the [brief](../prereg/cross-test-brief.md) for the first 37:

- Each test was written from the document, before its author opened the program or the first test.
- One exception to a clean separation. The READMEs do not say what words the host sends and gets. So the comment block at the top of each program was read, and nothing below it.
- Where there is no public document (`seven_segment`, `parallel`, `ook`, `xy2_100`, `pwm`), the test holds the program to its own README and to what any receiver of such a signal needs. That is weaker.
- The tests were committed before any fix, with an open finding marked `expect_fail`. The fixes came in the next commit.
- The tests do not count for the draw. Its rules allow the scored tests only.

## Findings

Numbers go on from [firmware-verification.md](../firmware-verification.md).

| Nr | Program | What happened | Source | Test | State |
|---|---|---|---|---|---|
| FV-62 | `stepper_count` | The counter read DIR 250 to 300 ns after the rise of STEP. A controller may change DIR after 200 ns, and then the step counts in the wrong direction | A4988 data sheet, hold time tD | `cross_stepper_count_dir` | Fixed: DIR is read in the tick after the edge |
| FV-63 | `segment_read` | No fault. The test stopped 400 us after the display went dark, and a word needs up to 500 us to the host at the speed of this test | | `cross_seven_segment_reader` | Test fixed |
| FV-64 | `maple_tx` | Data stays for 200 ns after the clock edge | M. Comstedt, "at least 1/4 us" | `cross_maple_send` | Fixed: 266 ns |
| FV-65 | `maple_rx` | A start pattern with pulses longer than about 0.7 us breaks the frame in two. One line rests for more than 3 us then, and each engine sees one line | The same page: "both shorter and longer cycles seem common" | `cross_maple_receive_long_start` | Fixed: the first rest may last 10 us, all others 3 us as before |
| FV-66 | `lfast_tx` | No 0 between two frames when both wait in the FIFO | TC3xx manual, 35.7.3.2.5: "at least one bit 0" | `cross_lfast_send_two` | README fixed: the host has to add the 0 |
| FV-67 | `lfast_rx` | A frame that comes one bit after the last one is lost | The same | `cross_lfast_receive_close` | Fixed: the receiver searches again right after the sleep bit |
| FV-68 | `ook_tx` | Two frames in the FIFO have 1/4 bit between them. The chip's own receiver takes them for one | The README: the line is low between frames | `cross_ook_queued` | Fixed: more than 2 bits of low after each frame |
| FV-69 | `ook_rx` | A frame of 32 bits gives the host one word more than other lengths. The rest of the bits fills a word, and an empty one follows | The program's comment | `cross_ook_receive_32` | Comment fixed: the rest has one 0 more at its end, a sample of the pause |
| FV-70 | `spdif_rx` | With the two wires swapped the receiver finds no block | EBU Tech 3250, 2.4: "it is necessary for either set to be decodable" | `cross_spdif_polarity` | README fixed: the host tries the inverted pattern |
| FV-71 | `flexray` receiver | A start sequence that the network has cut to 1 or 2 bits is missed. The sync pattern in the README asks for 3 | FlexRay 2.1 A, 3.2.2: 1 bit is enough | `cross_flexray_receive_cut` | README fixed: the pattern is 0110 |
| FV-72 | `xy2_100_rx` | After a frame that is cut short, the position of the next one is wrong | SYNC marks the end of each frame | `cross_xy2_100_receive_cut` | Fixed: SYNC inside the frame starts a new one |
| FV-73 | `gray_out` | The time between two steps is 11 ticks longer than the comment says | The program's comment | `cross_graycode_out` | Comment fixed: the shortest time is 20 ticks |
| FV-74 | `maple_tx` | The start pattern lacked its last fall of SDCKB when the first data bit is 1. FV-64 had hidden this | M. Comstedt: "pin 5 is yet again pulled low" | `cross_maple_send` | Fixed |

None of these is a fault of the hardware.

Ten of the programs came through without a finding in the program itself: `seven_segment`, `mcs48`, `parallel`, `miller`, `signature`, `ieee488`, `ac97`, `z80`, `pwm` and `lpc`.

## Mistakes of These Tests

A failed test was checked against the document first. These were wrong in the test and not in the program:

- FV-63, see above.
- `maple_bus`: the test did not allow both lines to rise at once. Only falls carry a bit.
- `mcs48`, `maple_bus`, `spdif`, `flexray`: the host read memory that nobody had written. Its SPI reads one word ahead, and the memory model starts without values.
- `ook`, `signature`: two parts of the test used the host's SPI at the same time.
- `lpc`: the peripheral of the test answered one clock late. `ac97`: its codec had the frame one bit off.
- `signature`: clock edges closer than the README allows.

For FV-66, FV-69, FV-70, FV-71 and FV-73 the program does what it can do and its text was wrong or silent. The text was fixed, and the test now follows it.

## Limits the READMEs Already Gave

These were not counted as findings: ideal line levels everywhere, 5 Mbit/s for `lfast`, one block from memory for `spdif`, one frame at a time for `flexray`, Manchester only for `ook`, and 1 us per change for `gray_in`.

## Needs Scoring

The rules of the draw want a scored run of the present version. These `.cham` files changed after it, some only in a comment:

| Protocol | Changed |
|---|---|
| `stepper_motor` | `stepper_count.cham` |
| `maple_bus` | `maple_tx.cham`, `maple_rx.cham` |
| `lfast`, `sipi` | `lfast_rx.cham` |
| `ook`, `ook_oregon` | `ook_tx.cham`, `ook_rx.cham` (comment) |
| `xy2_100` | `xy2_100_rx.cham` |
| `graycode` | `gray_out.cham` (comment) |

On 2026-12-27 more changed: `signature` (`sig_analyser.cham`, FV-79), `ook` and `ook_oregon` (`ook_rx.cham`, FV-80), and `spdif` and `flexray` (`spdif_rx.cham`, which now also takes the place in memory from the host), and FV-81 changed `eeprom24xx` and `i2c_target`. Ten drawn devices run on the second one: `ds1307`, `edid`, `hdcp`, `lm75`, `ltc26x7`, `nunchuk`, `pca9571`, `rtc8564`, `tca6408a` and `xfp`.

Until they are scored, `scripts/draw_score.py --check` calls them unfinished. `docs/lane-matrix.md` needs `python scripts/lane_matrix.py`, because `spdif_rx` now also runs with a pattern of 4 bits.

Their first tests pass on this computer, and so do the back-to-back tests of `maple_bus`, `lfast` and `ook` in `test/attack_pairs.py`.

## Repeat It

```bash
python scripts/check_jobs.py --only 'test_cross_(stepper_motor|seven_segment|maple_bus|mcs48|parallel|miller|lfast|ook|signature|spdif|flexray|ieee488|ac97|xy2_100|z80|pwm|graycode|lpc)_chip'
```

The 18 files take about 960 seconds of one core, so 4 minutes more for a full check on 4 cores.
