# How fast can a program go, read from its code

Every instruction of an engine takes a known time. So the time between two edges of a pin can be computed for every path through a program, and compared with the rules of the bus. The result is the highest legal clock, the rule that breaks first, and the line of the program that breaks it. The short version is in [explainer 29](../../../docs/explainers/29-speed-read-from-the-code.md).

```sh
cd tools && python3 -m chameleon.speed i2c_transfer
```

```
i2c_transfer: programs/i2c_controller/i2c_transfer.cham
  NXP UM10204, table of SDA and SCL bus line characteristics for Standard-, Fast- and Fast-mode Plus
  ...
  Fast-mode:
    fastest: DIV 6, 312 kHz
      then breaks: tSU;DAT, data set-up, released line: 33 ns, limit 100. Line 16, `set pindirs, 1, 0`
```

**We read each program's speed limit from its code, with the line that sets it, and then measured the same limit on the chip.** The chip is the simulated RTL. The predictions for ten programs were committed first ([`speed-first`](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/tree/speed-first)). The tests stop at the same place too: 24 of the 26 test limits are the ones in [rates.md](../../../docs/rates.md), and [the other two](#prediction-and-measurement) are not limits of the program. A test can still pass where the standard is already broken, so the limits in the tables here are often lower.

## How it works

1. **Every path.** [explore.py](explore.py) runs a program without data. A bit that comes from the host or a pin is unknown, and the path forks where the program looks at it. Loop counters are followed exactly. The result is a graph of all states, up to some thousands.
2. **Every rule.** A file in [rules/](rules/) names the data sheet, the pins and the rules: `from = "scl fall"`, `to = "scl rise"`, `min = 1300`. [limits.py](limits.py) finds every way between the two events and its length in ticks.
3. **Every clock.** A tick is `DIV` slots of 4 clocks, and a fractional `DIV` gives short and long ticks. An output reaches the pad 2 clocks after its slot, an input is what was on the pad 3 clocks before. A line with a pull-up rises late, by up to the limit of its standard. [check.py](check.py) takes the worst case of all of these at each `DIV`.

Where a program waits for the host or for another device, the tool assumes no wait and says so. A wait only makes a time longer, so a rule that sets just a shortest time cannot break by it.

## The limits

The setting `DIV` 1 is the smallest that exists. "Clock or bit rate" is the shortest time between two clock edges, on ideal wires.

| Program | Bus | Fastest `DIV` | Clock or bit rate | What breaks first | Line of the program |
|---|---|---|---|---|---|
| `ad5626_dac` |  | 1 | 2.5 MHz | nothing: `DIV` cannot be less than 1 |  |
| `cec_tx` |  | 2150 | 0.436 kHz | length of a bit, or a pause of 5 bits: 4299933 ns, limit 4300000 | 21: `out y, 1 side 0 [2]` |
| `dmx512_tx` |  | 14.75 | 254 kHz | bit time 3.92 to 4.08 us, or a break of 92 us: 3867 ns, limit 3920 | 33: `out pins, 1 [2]` |
| `i2c_controller` | Standard-mode | 60 | 41.7 kHz | tHD;STA, hold after START: 3933 ns, limit 4000 | 12: `set pindirs, 1, 1` |
| `i2c_controller` | Fast-mode | 9 | 278 kHz | tHD;STA, hold after START: 533 ns, limit 600 | 12: `set pindirs, 1, 1` |
| `i2c_controller` | Fast-mode Plus | 4 | 625 kHz | tHD;STA, hold after START: 200 ns, limit 260 | 12: `set pindirs, 1, 1` |
| `i2c_transfer` | Standard-mode | 20 | 93.8 kHz | tHD;STA, hold after START: 3933 ns, limit 4000 | 22: `set pindirs, 1, 1` |
| `i2c_transfer` | Fast-mode | 6 | 312 kHz | tSU;DAT, data set-up, released line: 33 ns, limit 100 | 16: `set pindirs, 1, 0` |
| `i2c_transfer` | Fast-mode Plus | 3 | 625 kHz | tSU;DAT, data set-up, released line: 0 ns, limit 50 | 16: `set pindirs, 1, 0` |
| `jtag` |  | 1 | 3.75 MHz | nothing: `DIV` cannot be less than 1 |  |
| `mdio_sta` |  | 1 | 2.5 MHz | nothing: `DIV` cannot be less than 1 |  |
| `microwire_controller` |  | 1 | 1 MHz | nothing: `DIV` cannot be less than 1 |  |
| `nes_console` |  | 1 | 1.25 MHz | nothing: `DIV` cannot be less than 1 |  |
| `onewire_controller` | standard speed | 14.3438 | 12.9 kHz | tW1L, tW0L and tRSTL, low time: 479867 ns, limit 480000 | 40: `set pindirs, 1, 0` |
| `onewire_controller` | overdrive | 1.76562 | 105 kHz | tREC, recovery: 1933 ns, limit 2000 | 62: `set pindirs, 1, 1 [8]` |
| `ps2_device` |  | 56.25 | 15.7 kHz | T3, clock low: 29933 ns, limit 30000 | 51: `set pindirs, 1, 0 [1]` |
| `spi_3wire` |  | 3.75 | 1 MHz | fSCLK, clock frequency: 933 ns, limit 1000 | 20: `set pins, 1, 1` |
| `spi_controller` |  | 2 | 2.5 MHz | THI, clock high: 67 ns, limit 100 | 14: `jmp x--, bitloop side 0` |
| `spi_stream` |  | 2 | 2.5 MHz | THI, clock high: 67 ns, limit 100 | 17: `jmp y--, bit side 0` |
| `st7735_write` |  | 1 | 7.5 MHz | nothing: `DIV` cannot be less than 1 |  |
| `swd` |  | 1 | 3.75 MHz | nothing: `DIV` cannot be less than 1 |  |
| `tlc5620_controller` |  | 3.75 | 1 MHz | CLK frequency: 933 ns, limit 1000 | 28: `jmp x--, bitloop        side 0 [1]` |
| `uart_tx` |  | 1 | 7.5 MHz | nothing: `DIV` cannot be less than 1 |  |
| `ws2812` | high times and period | 1.42969 | 1.07 MHz | T0H and T1H, high time: 600 ns, limit 550 | 14: `out x, 1        side 0 [2]` |
| `ws2812` | all four times | 1.66797 | 938 kHz | T0L and T1L, low time, or the reset: 267 ns, limit 300 | 15: `jmp !x, zero    side 1 [2]` |
| `ws2812_framebuffer` | high times and period | 1.42969 | 1.07 MHz | T0H and T1H, high time: 600 ns, limit 550 | 33: `out y, 1                   side 0 [1]` |
| `ws2812_framebuffer` | all four times | none | | T0L and T1L, low time, or the reset: 1133 ns, limit 1000 | 20: `jmp !y, zero               side 1 [2]` |

A few of them say something about the program:

- **`i2c_transfer` in Fast-mode** stops at 312 kHz, not at the 400 kHz of the standard. The line that lets go of SDA before a repeated START stands one tick before the one that lets go of SCL. With the slowest legal SDA and a fast SCL that tick is too short.
- **`mdio_sta` cannot be slowed down with `DIV`.** The program counts on the pad being read one clock before MDC rises. With a longer tick the read comes after the edge.
- **`ws2812_framebuffer` keeps the times for a 1 and a 0, but not the low time** at the end of a word: 1,133 ns, and the data sheet allows 1,000. The chip test does not look at the low time, so it never said so.
- **`spi_controller` can go faster than the EEPROM it is checked against.** At `DIV` 1 its clock is high for 67 ns, and the 25LC256 wants 100.

## What it found in this repository

**Nine I2C hosts of the [second round](../../../docs/draw/README.md) say 400 kHz and hold the clock low for 1.20 µs. The standard wants 1.30.** They all run `i2c_transfer` at `DIV` 4.6875 (`I2cLink` in [draw_bench.py](../../../test/draw_bench.py)). The program gives half of each bit to the low time. At 400 kHz that is 1.25 µs on average, and a fractional divider makes some of them one slot shorter. `DIV` 6 is legal, and then the bus runs at 312 kHz. For a real 400 kHz the program would need its low half longer than its high half, as the standard has it.

At the setting called 100 kHz, `DIV` 18.75, the hold time after a START is 3.73 µs. Standard-mode wants 4.0. `DIV` 20 is legal, at 94 kHz.

| Setting | Rule | On the wires of the golden model | Standard | Tests that use it |
|---|---|---|---|---|
| 400 kHz | tLOW | 1,200 ns | 1,300 | `eeprom24xx`, `hdcp`, `lm75`, `ltc26x7`, `mxc6225xu`, `nunchuk`, `pca9571`, `tca6408a`, `xfp` |
| 100 kHz | tHD;STA | 3,733 ns | 4,000 | `ds1307`, `edid`, `mlx90614`, and `rtc8564`, whose part is a Fast-mode one |

No test could notice: sigrok reads levels and no times, and the devices in the tests are models that answer at any speed. It changes nothing about the chip, and no result of the round, whose rules name no time. But a setting in the tests is a setting that people copy. I left the tests as they are, because their files belong to a finished round.

## Prediction and measurement

`docs/rates.json` holds the fastest and slowest setting at which each program passes its chip test. A test is not a data sheet, so the tool gets the rules that this test applies (`[bench]` in each file) and predicts where the test stops passing.

| Program | Pads | End | Predicted `DIV` | Measured `DIV` |
|---|---|---|---|---|
| `ps2_device` | ideal | fastest | 54.5 | 54.5 |
| `ps2_device` | ideal | slowest | 63.5 | 59.5, see below |
| `ps2_device` | 10 ns | fastest | 54.5 | 54.5 |
| `ps2_device` | 10 ns | slowest | 63.5 | 59.5, see below |
| `ws2812` | ideal | fastest | 1.4375 | 1.4375 |
| `ws2812` | ideal | slowest | 2 | 2 |
| `ws2812` | 10 ns | fastest | 1.4375 | 1.4375 |
| `ws2812` | 10 ns | slowest | 2 | 2 |
| `ws2812_framebuffer` | ideal | fastest | 1.75 | 1.75 |
| `ws2812_framebuffer` | ideal | slowest | 1.92188 | 1.92188 |
| `ws2812_framebuffer` | 10 ns | fastest | 1.75 | 1.75 |
| `ws2812_framebuffer` | 10 ns | slowest | 1.92188 | 1.92188 |
| `i2c_controller`, `i2c_transfer`, `jtag`, `spi_controller`, `spi_stream`, `swd`, `uart_tx` | both | fastest | 1 | 1 |

**24 of the 26 values agree.** When the predictions were pushed, all 26 did, with 58 at the slow end of `ps2_device`. On 2026-12-30 that program was repaired, and its test now allows a low time of 34 µs instead of 31. So the tool predicts 63.5. The test ends at 59.5, because it listens for a fixed time and counts 33 clock edges: at 59.75 the last one comes too late. No rule is broken there. I did not make the tool agree. The rules file names this end and the reason, and [test_speed.py](../../tests/test_speed.py) shows it on the golden model.

What agrees, and what is not surprising:

- 14 of the 26 values are the smallest divider. The prediction there is only that nothing breaks before it.
- The other 12 are three programs with a limit at both ends, with ideal pads and with 10 ns pads. In 10 of them it is a real limit, and there the tool also predicts how the test fails. `ws2812_framebuffer` one step beyond: 278,600 ns predicted for the pause between frames, 278,589 measured. The clock of the simulation is 16.666 ns and not 16.667, which is the rest.
- `ws2812_framebuffer` at 1.953 passes the test, while the slower side is predicted to end at 1.922. The tool looks for the worst phase of the fractional divider. In that one run of the test the phase was better. The sweep marks this setting as odd too.
- The clock rate of `i2c_controller` at `DIV` 1 is 2.14 MHz here and 1.88 MHz in `rates.md`. That page gives the most common clock period, this one the shortest.

I had read the tests and `test/rate_sweep.py` before I predicted, because the tool needs the rules of the test. I had not opened the results. The title of the commit says 18 programs. There are 20.

## Planted delays

A tool that says "fine" to everything would also have agreed with most of the table. So [trial.py](trial.py) changes the time a program takes: ticks more, ticks less, or a `nop`, at a random line. The tool reads the new limit. Then the golden model runs the variant with random data and slow and quick lines, and a second reading of the rules looks at the wires only.

| | The wires keep every rule | The wires break one |
|---|---|---|
| The tool says fine | 328 | **0** |
| The tool says broken | 3 | 288 |

297 programs (270 changed ones, and the 20 themselves on each bus they are for), 619 settings, 5.2 million times measured. Each program is asked at its limit and 3 % beyond it. The rows are in [trial.json](trial.json).

The three that the tool refuses without a witness:

- `mdio_sta` and `spi_controller`, one variant each: the rule breaks only when a tick of the fractional divider is long, or short, at one place in the loop. In these loops it never falls there. The tool does not follow the divider's phase.
- `cec_tx`, one variant: it needs a receiver that does not acknowledge. The trial measures the longest times only without other devices, because a device may hold the line for longer.

The first small run of this trial had two false "fine", both `mdio_sta`. The second reader was wrong: it sorted a read before the edge that the program had made earlier, because the read looks 3 clocks back. Now both use the order of the program.

## Changes that the chip tests did not notice

[mutation-firmware.md](../../../docs/mutation-firmware.md) has 65 changes of one instruction that no chip test noticed. 8 of them are in the programs here. **The tool sees no broken rule in any of the 8.** That fits the verdicts on that page, which call all 8 harmless. In the 20 programs and both samples of that page:

| Chip tests | Rule broken | Event never comes | Not read | Nothing |
|---|---|---|---|---|
| noticed | 8 | 6 | 1 | 33 |
| noticed after new tests | 0 | 0 | 0 | 2 |
| not noticed | 0 | 0 | 0 | 13 |

A changed instruction mostly sends wrong data with right timing. The tool says nothing about data. `python3 -m chameleon.speed.mutants` prints the list.

## Programs that follow a clock from outside

A target does not make the clock. Its limit is how fast the other side may go. The other side is free to be slow at any place, so there is no single timing to try. [targets.py](targets.py) tries them all: it runs the program on the golden engine together with [every timing that a bus allows](buses.py), each part at least as long as asked, and any of it longer. Each way that both can go is followed once, 14,000 to 130,000 states for each row. The time is made shorter until a bit is wrong. A longest way through the code gives the lines.

<!-- targets: written by targets.py -->

| Program | Low and high at least | So the clock may be | Low alone | High alone | One clock less, and it | Too long between |
|---|---|---|---|---|---|---|
| `spi_target`, one byte in a selection, receives | 200 ns (12 clocks) | 2.50 MHz | 67 ns | 200 ns | gives the host 0x3 and not 0x1 | 9: `wait 0 pin 3` and 18: `wait 0 pattern` |
| `spi_target`, one byte in a selection, sends | 283 ns (17 clocks) | 1.76 MHz | 283 ns | 67 ns | does not have bit 6 on the wire | 21: `wait 0 pin 0` and 18: `wait 0 pattern` |
| `spi_target`, two bytes in a selection, receives | 333 ns (20 clocks) | 1.50 MHz | 67 ns | 200 ns | gives the host 0xc0 and not 0x40 | 21: `wait 0 pin 0` and 18: `wait 0 pattern` |
| `spi_target`, two bytes in a selection, sends | 550 ns (33 clocks) | 0.91 MHz | 550 ns | 67 ns | does not have bit 7 on the wire | 21: `wait 0 pin 0` and 18: `wait 0 pattern` |
| `i2c_target`, written to | 467 ns (28 clocks) | 1.07 MHz | 467 ns | 133 ns | has pin 1 at 1 | 24: `wait 0 pin 0` and 35: `wait 1 pin 0` |
| `i2c_target`, read from | 600 ns (36 clocks) | 0.83 MHz | 600 ns | 133 ns | has pin 1 at 1 | 24: `wait 0 pin 0` and 78: `mov isr, null` |
| `i2s_target`, receives | 233 ns (14 clocks) | 2.14 MHz | 67 ns | 200 ns | gives the host 0xc0 and not 0x40 | 41: `wait 1 pin 0` and 17: `wait 0 pin 0` |
| `i2s_target`, sends | 283 ns (17 clocks) | 1.76 MHz | 217 ns | 200 ns | does not have bit 31 on the wire | 39: `wait 0 pin 0` and 41: `wait 1 pin 0` |
| `tdm_target`, receives | 233 ns (14 clocks) | 2.14 MHz | 67 ns | 200 ns | gives the host 0x0 and not 0x80000000 | 43: `wait 0 pin 0` and 46: `wait 1 pin 0` |
| `tdm_target`, sends | 317 ns (19 clocks) | 1.58 MHz | 217 ns | 200 ns | does not have bit 31 on the wire | 24: `wait 0 pin 0` and 26: `wait 1 pin 0` |
| `microwire_eeprom`, READ | 400 ns (24 clocks) | 1.25 MHz | 67 ns | 133 ns | has pin 2 at 0 | 35: `wait 0 pattern` and 45: `wait 0 pin 0` |

<!-- end of targets -->

"Alone" means that the other half is 100 clocks long. The wires are ideal: a pull-up, a cable or the 100 ns that Fast-mode I2C wants before SCL rises come on top.

**The same limit on the chip.** Two of these programs have a sweep in [rates.md](../../../docs/rates.md): 16 clocks for `spi_target` and 35 for `i2c_target`. I had seen both numbers before. The tool says 17 and 36. An engine looks at the wires every 4 clocks, so it matters where in these 4 a run starts, and the published sweep starts every run at the same place. [chip_limits.py](chip_limits.py) runs the same two chip tests from all four:

| Program | At the limit of the tool | One clock less |
|---|---|---|
| `spi_target` | 17 clocks: passes from 4 of 4 places | 16 clocks: 3 of 4 |
| `i2c_target`, read from | 36 clocks: 4 of 4 | 35 clocks: 3 of 4 |

So **both published rates are one clock too good**, and safe ones are 1.76 MHz and 833 kHz. The README of `i2s_target` measured data up to 217 ns after the falling clock. The tool finds the same 217 ns.

**Planted delays.** `targets.py --trial 12` puts one or two `nop` at a random line, 132 programs. 31 get slower, and the tool says the other 101 do not. At each limit, random timings on the whole golden model find no fault, in 129 of 129. One clock below, the timing that the tool names goes wrong in 132 of 132. Three programs do not work at any speed asked for.

**What this does not show.** The bus gives the program one kind of transfer for each row, and data with a single 1 or a single 0 in it. The host takes and brings words at once. Chip select, START and STOP keep the times written in `buses.py`.

## Programs that send with a lane

A lane takes bits from a queue of 32 and has a clock of its own. The program must bring the next bits before the queue is empty. [lanes.py](lanes.py) runs whole frames on the golden model at every speed, from every place in the lane's clock, and compares each with the same frame sent slowly.

<!-- lanes: written by lanes.py -->

| Program | Host never late | Too long between, one `LDIV` lower | Words by SPI, any frame | Words by SPI, the frame of the chip test |
|---|---|---|---|---|
| `can_tx` | 2 | nothing: 2 is the smallest | 19 | 19 |
| `usb_ls_tx` | 2 | nothing: 2 is the smallest | 24 | 24 |
| `usb_ls_packets` | 2 | nothing: 2 is the smallest | 24 | 24 |
| `eth10_tx` | 3 | 38: `out lane, 3` and 42: `out lane, 16`, 4 ticks | needs no words | needs no words |

<!-- end of lanes -->

**The programs are never the limit for CAN and USB, the host is.** With words that are always there, both keep up with the fastest lane there is, 30 Mbit/s. In the chip tests the words come over SPI at 5 MHz, one every 384 clocks, and the first word holds only 16 to 19 bits for the line. That sets 19 and 24.

| Program | Predicted | [rates.md](../../../docs/rates.md) |
|---|---|---|
| `can_tx` | 19 | 19 |
| `usb_ls_packets` | 24 | 24 |
| `eth10_tx` | 3 | 3 |
| `usb_ls_tx` | 24 | 23 |

I had seen the measured numbers. At 23 the frame of `usb_ls_tx` is whole from 11 of 23 places, and the chip test starts at one of them. At 22 it is whole from none.

`eth10_tx` reads its frame from the chip's memory, and there the program is the limit. It meets the 10 Mbit/s of the standard at `LDIV` 3 and nothing faster: four instructions at the start of a frame are one too many.

## Which programs are not covered

| Programs | Why |
|---|---|
| Receivers without a clock line: UART, USB, 10BASE-T | Their limit is a sender with a wrong clock. [formal/timing](../../../formal/timing/) proves it for some |
| CAN with arbitration, LIN | The two programs of a CAN node are written for one ratio of engine and lane clock. LIN is far slower than any limit here |
| `tlc5620_dac`, `mdio_phy` | Targets that need the glitch filter of the pins, which `targets.py` does not have |
| NEC, RC-5, SIRC | I found no document that gives a tolerance |
| I2S | Its rules are ratios of the clock period |
| The rest | No time yet |

## What it does not show

- Most numbers in the rules files come from my memory of the data sheets. For I2C, SWD, MDIO, the WS2812B, the 93C46, the DS18B20 and the AD5626 I compared them with other sources on the web. I could not open the original PDFs from here. Check a number before you build on it.
- It is about time, not about data. A program that sends the wrong byte at the right speed passes.
- A rule that nobody wrote into the file is not checked. DMX512's time between two breaks is one that is missing.
- It does not stop anything. The chip starts a program at any `DIV`.
- The limit is one of the program at the pads. Cables and level shifters come on top.

## Check it

```sh
cd tools
python3 -m chameleon.speed --check            # the table is what the tool says today
python3 -m chameleon.speed.compare            # prediction and measurement
python3 -m chameleon.speed.trial --count 10   # planted delays, about 14 minutes on 4 cores
python3 -m chameleon.speed.targets --check    # targets, 40 seconds on 4 cores
python3 -m chameleon.speed.targets --trial 12 # planted delays in targets, 3 minutes
python3 -m chameleon.speed.lanes --check      # lanes, 15 seconds
python3 -m pytest tests/test_speed.py tests/test_speed_targets.py
```
