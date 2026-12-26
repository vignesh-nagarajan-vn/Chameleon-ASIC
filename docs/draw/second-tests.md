# Second Tests of the Signal Formats

The 75 protocols of the public draw had one test each, written by the session that wrote the program. A slip in reading a document can then be in both. This page is about group (a), the signal formats: 18 of 19 got a second test on 2026-12-26. `ir_irmp` is left out. It is unfinished and has no program. The command sets of group (b) still have one test.

How it was done, after the [brief](../prereg/cross-test-brief.md) for the first 37:

- Each test was written from the document, before its author opened the program or the first test.
- One exception to a clean separation. The READMEs do not say what words the host sends and gets. So the comment block at the top of each program was read, and nothing below it.
- Where there is no public document (`seven_segment`, `parallel`, `ook`, `xy2_100`, `pwm`), the test holds the program to its own README and to what any receiver of such a signal needs. That is weaker.
- The tests were committed before any fix. A test of an open finding is marked `expect_fail`.
- The tests do not count for the draw. Its rules allow the scored tests only.

## Findings

Numbers go on from [firmware-verification.md](../firmware-verification.md).

| Nr | Program | What happened | Source | Test | State |
|---|---|---|---|---|---|
| FV-62 | `stepper_count` | The counter read DIR 250 to 300 ns after the rise of STEP. A controller may change DIR after 200 ns, and then the step counts in the wrong direction | A4988 data sheet, hold time tD | `cross_stepper_count_dir` | Open |
| FV-63 | `segment_read` | When the display goes dark, the host gets no word. It keeps the last digit | The program: "once per change" | `cross_seven_segment_reader` | Open |
| FV-64 | `maple_tx` | Data stays for 200 ns after the clock edge | M. Comstedt, "at least 1/4 us" | `cross_maple_send` | Open |
| FV-65 | `maple_rx` | A start pattern with pulses longer than about 0.7 us breaks the frame in two. One line rests for more than 3 us then, and each engine sees one line | The same page: "both shorter and longer cycles seem common" | `cross_maple_receive_long_start` | Open |
| FV-66 | `lfast_tx` | No 0 between two frames when both wait in the FIFO | TC3xx manual, 35.7.3.2.5: "at least one bit 0" | `cross_lfast_send_two` | Open |
| FV-67 | `lfast_rx` | A frame that comes one bit after the last one is lost | The same | `cross_lfast_receive_close` | Open |
| FV-68 | `ook_tx` | Two frames in the FIFO have 1/4 bit between them. The chip's own receiver takes them for one | The README: the line is low between frames | `cross_ook_queued` | Open |
| FV-69 | `ook_rx` | A frame of 32 bits gives the host one word more than other lengths. The rest of the bits fills a word, and an empty one follows | The program's comment | `cross_ook_receive_32` | Open |
| FV-70 | `spdif_rx` | With the two wires swapped the receiver finds no block | EBU Tech 3250, 2.4: "it is necessary for either set to be decodable" | `cross_spdif_polarity` | Open |
| FV-71 | `flexray` receiver | A start sequence that the network has cut to 1 or 2 bits is missed. The sync pattern in the README asks for 3 | FlexRay 2.1 A, 3.2.2: 1 bit is enough | `cross_flexray_receive_cut` | Open |
| FV-72 | `xy2_100_rx` | After a frame that is cut short, the position of the next one is wrong | SYNC marks the end of each frame | `cross_xy2_100_receive_cut` | Open |
| FV-73 | `gray_out` | The time between two steps is 11 ticks longer than the comment says | The program's comment | `cross_graycode_out` | Open |

None of these is a fault of the hardware.
