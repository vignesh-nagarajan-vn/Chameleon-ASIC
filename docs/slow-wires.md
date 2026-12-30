# Slow Wires

What happens to each program when a line with a pull-up rises slowly?

**Why this page exists.** The FPGA boards found a fault that 832 chip tests had missed ([FV-84](firmware-verification.md#a-real-wire)). SDA of a real bus rises slowly through its pull-up. In almost every simulation it rose at once. That is a whole class of faults, and a real chip meets it on its first day.

Sections 1 to 4 were pushed before the first full run ([`37f33ea`](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/commit/37f33ead)), with the list and the limits as they are. Later changes to them only add: `indep_can` is on the list since a reader showed that the rule takes it, and four sentences explain more. Section 5 came after the run, written by [page.py](../test/slow/page.py).

## 1. The Model

[test/slow/tb.v](../test/slow/tb.v) stands around the RTL in place of the normal testbench. The chip tests run in it unchanged.

- A line falls at once. It rises a set time after the last device let it go.
- The delay has two sides. The chip sees a line go high late, and the test sees it late after the chip let go. A rise that follows from the chip's own release has its delay once.
- Each line has its own delay, and each side can be switched off.

**What it leaves out:**

- It is a delay, not a voltage. There is no noise and no threshold that differs between two inputs. [Bad wires](bad-wires.md) has those, for the I2C breakpoints only.
- When a device of the test lets a line go, the test itself sees it high at once. Only the chip sees it late.
- If the other device lets go within the delay after the chip did, the line rises too early for the chip, by less than one delay.
- A test that runs faster than life gets a delay that is shorter by the same factor.
- The clock is 60 MHz, so a delay is rounded to 17 ns.

**The check of the model.** It has to find FV-84 in `i2c_target` as it was before the fix, with SDA 1 us late and SCL on time, and it has to pass the program of today. `python3 test/slow/run.py --faults` does that, and so does each run in CI.

## 2. The Limits

The delay is the time until the line has reached 70 % of the supply, the highest threshold that I2C allows. That is the worst case. An input that switches at 50 % sees the edge after 58 % of it.

<!-- limits: begin -->
| Line | Late by | From |
|---|---:|---|
| I2C 100 kHz | 1.42 us | rise time 1000 ns from 30 to 70 % (UM10204, and SMBus) |
| I2C 400 kHz | 0.426 us | rise time 300 ns, the same |
| I2C 1 MHz | 0.171 us | rise time 120 ns, the same |
| HDMI-CEC | 137 us | rise time 250 us from 10 to 90 % (HDMI 1.3a, CEC electrical table) |
| LIN | 6.02 us | time constant of the bus 5 us (LIN 2.2A, line characteristics) |
| SWIM | 0.1 us | rise time under 100 ns (ST UM0470), taken as the whole delay |
| a pull-up of 4.7 kOhm and 400 pF | 2.26 us | no limit found, so this is my choice |
| a pull-up of 1 kOhm and 50 pF | 0.0602 us | no limit found, so this is my choice |
| a pull-up of 1 kOhm and 400 pF | 0.482 us | no limit found, so this is my choice |
<!-- limits: end -->

**How good these sources are.** The documents could not be opened from the machine of this session. The numbers come from the quotes that a search engine gave from them. For PS/2, 1-Wire, SDQ, AM230x and SLE44xx no limit was found. The DS18B20 data sheet only says that the start of a read slot, the rise of the line and the time to sample must be less than 15 us together. For these a bus of 400 pF with 4.7 kOhm is taken. A failure there says how good a wire the program needs, and breaks no standard. The I2C limit goes by the rate of the clock in the test itself: up to 120 kHz, up to 480 kHz, or faster.

## 3. The List

[watch.py](../test/slow/watch.py) ran all 245 chip test modules that existed and wrote down which pin pulls which input low ([slow-watch.jsonl](evidence/slow-watch.jsonl)). A line is on the list if a pad pulls its own input low, never drives it high, and something else pulls it low too. All tests of a module ran in one simulation there. Two tests of `usb_break` fail that way, because they compare with the time since the start, and they pass alone, also in this testbench. Two lines were added by hand: `lin`, whose test samples the line too late for the search, and D of `sda2506`, which the chip drives high and the memory only pulls low.

<!-- list: begin -->
| Test module | Line | Pins | Limit | Faster than life |
|---|---|---|---|---:|
| `i2c_controller` | SCL | ui_in[0] read, uio[0] pulls | I2C, by its rate | 1 |
| `i2c_controller` | SDA | ui_in[1] read, uio[1] pulls | I2C, by its rate | 1 |
| `i2c_target` | SCL | ui_in[0] read, uio[0] pulls | I2C, by its rate | 1 |
| `i2c_target` | SDA | ui_in[1] read, uio[1] pulls | I2C, by its rate | 1 |
| `indep_i2c_controller` | SCL | uio[0] read, uio[0] pulls | I2C, by its rate | 1 |
| `indep_i2c_controller` | SDA | uio[1] read, uio[1] pulls | I2C, by its rate | 1 |
| `indep_i2c_target` | SCL | uio[0] read, uio[0] pulls | I2C, by its rate | 1 |
| `indep_i2c_target` | SDA | uio[1] read, uio[1] pulls | I2C, by its rate | 1 |
| `atsha204a` | SCL | uio[0] read, uio[0] pulls | I2C, by its rate | 1 |
| `atsha204a` | SDA | uio[1] read, uio[1] pulls | I2C, by its rate | 1 |
| `ds1307` | SCL | uio[0] read, uio[0] pulls | I2C, by its rate | 1 |
| `ds1307` | SDA | uio[1] read, uio[1] pulls | I2C, by its rate | 1 |
| `edid` | SCL | uio[0] read, uio[0] pulls | I2C, by its rate | 1 |
| `edid` | SDA | uio[1] read, uio[1] pulls | I2C, by its rate | 1 |
| `eeprom24xx` | SCL | uio[0] read, uio[0] pulls | I2C, by its rate | 1 |
| `eeprom24xx` | SDA | uio[1] read, uio[1] pulls | I2C, by its rate | 1 |
| `cross_eeprom24xx` | SCL | ui_in[0] read, uio[0] pulls | I2C, by its rate | 1 |
| `cross_eeprom24xx` | SDA | ui_in[1] read, uio[1] pulls | I2C, by its rate | 1 |
| `hdcp` | SCL | uio[0] read, uio[0] pulls | I2C, by its rate | 1 |
| `hdcp` | SDA | uio[1] read, uio[1] pulls | I2C, by its rate | 1 |
| `lm75` | SCL | uio[0] read, uio[0] pulls | I2C, by its rate | 1 |
| `lm75` | SDA | uio[1] read, uio[1] pulls | I2C, by its rate | 1 |
| `ltc26x7` | SCL | uio[0] read, uio[0] pulls | I2C, by its rate | 1 |
| `ltc26x7` | SDA | uio[1] read, uio[1] pulls | I2C, by its rate | 1 |
| `mlx90614` | SCL | uio[0] read, uio[0] pulls | I2C, by its rate | 1 |
| `mlx90614` | SDA | uio[1] read, uio[1] pulls | I2C, by its rate | 1 |
| `mxc6225xu` | SCL | uio[0] read, uio[0] pulls | I2C, by its rate | 1 |
| `mxc6225xu` | SDA | uio[1] read, uio[1] pulls | I2C, by its rate | 1 |
| `nunchuk` | SCL | uio[0] read, uio[0] pulls | I2C, by its rate | 1 |
| `nunchuk` | SDA | uio[1] read, uio[1] pulls | I2C, by its rate | 1 |
| `pca9571` | SCL | uio[0] read, uio[0] pulls | I2C, by its rate | 1 |
| `pca9571` | SDA | uio[1] read, uio[1] pulls | I2C, by its rate | 1 |
| `rtc8564` | SCL | uio[0] read, uio[0] pulls | I2C, by its rate | 1 |
| `rtc8564` | SDA | uio[1] read, uio[1] pulls | I2C, by its rate | 1 |
| `tca6408a` | SCL | uio[0] read, uio[0] pulls | I2C, by its rate | 1 |
| `tca6408a` | SDA | uio[1] read, uio[1] pulls | I2C, by its rate | 1 |
| `xfp` | SCL | uio[0] read, uio[0] pulls | I2C, by its rate | 1 |
| `xfp` | SDA | uio[1] read, uio[1] pulls | I2C, by its rate | 1 |
| `i2c_break` | SCL to the controller | uio[0] read, uio[0] pulls | I2C, by its rate | 1 |
| `i2c_break` | SDA to the controller | uio[1] read, uio[1] pulls | I2C, by its rate | 1 |
| `i2c_break` | SCL to the devices | uio[2] read, uio[2] pulls | I2C, by its rate | 1 |
| `i2c_break` | SDA to the devices | uio[3] read, uio[3] pulls | I2C, by its rate | 1 |
| `cross_i2c_break` | SCL to the controller | uio[0] read, uio[0] pulls | I2C, by its rate | 1 |
| `cross_i2c_break` | SDA to the controller | uio[1] read, uio[1] pulls | I2C, by its rate | 1 |
| `cross_i2c_break` | SCL to the devices | uio[2] read, uio[2] pulls | I2C, by its rate | 1 |
| `cross_i2c_break` | SDA to the devices | uio[3] read, uio[3] pulls | I2C, by its rate | 1 |
| `onewire_link` | line | uio[0] read, uio[0] pulls | a pull-up of 4.7 kOhm and 400 pF | 1 |
| `cross_onewire_link` | line | uio[0] read, uio[0] pulls | a pull-up of 4.7 kOhm and 400 pF | 1 |
| `onewire_network` | line | uio[0] and uio[4] read, uio[0] and uio[4] pull | a pull-up of 4.7 kOhm and 400 pF | 15 |
| `ds2408` | line | uio[0] and uio[4] read, uio[0] and uio[4] pull | a pull-up of 4.7 kOhm and 400 pF | 15 |
| `ds243x` | line | uio[0] and uio[4] read, uio[0] and uio[4] pull | a pull-up of 4.7 kOhm and 400 pF | 15 |
| `ds28ea00` | line | uio[0] and uio[4] read, uio[0] and uio[4] pull | a pull-up of 4.7 kOhm and 400 pF | 15 |
| `sdq` | line | uio[0] and uio[1] read, uio[0] and uio[1] pull | a pull-up of 4.7 kOhm and 400 pF | 15 |
| `cross_sdq` | line | uio[0] read, uio[0] pulls | a pull-up of 4.7 kOhm and 400 pF | 15 |
| `cec` | line | uio[0] and uio[1] read, uio[0] and uio[1] pull | HDMI-CEC | 250 |
| `cross_cec` | line | uio[0] read, uio[0] pulls | HDMI-CEC | 250 |
| `lin` | line | ui_in[0] read, uo_out[0] pulls | LIN | 12 |
| `cross_lin` | line | uio[0] read, uio[0] pulls | LIN | 12 |
| `swim` | line | uio[0] read, uio[0] pulls | SWIM | 1 |
| `cross_swim` | line | uio[0] read, uio[0] pulls | SWIM | 1 |
| `am230x` | line | ui_in[0] read, uio[0] pulls | a pull-up of 4.7 kOhm and 400 pF | 7.5 |
| `cross_am230x` | line | uio[0] and uio[1] read, uio[0] and uio[1] pull | a pull-up of 4.7 kOhm and 400 pF | 7.5 |
| `ps2` | CLK | ui_in[0] read, uio[0] pulls | a pull-up of 4.7 kOhm and 400 pF | 1 |
| `ps2` | DATA | ui_in[1] read, uio[1] pulls | a pull-up of 4.7 kOhm and 400 pF | 1 |
| `indep_ps2` | CLK | uio[0] read, uio[0] pulls | a pull-up of 4.7 kOhm and 400 pF | 1 |
| `indep_ps2` | DATA | uio[1] read, uio[1] pulls | a pull-up of 4.7 kOhm and 400 pF | 1 |
| `sle44xx` | line | uio[1] and uio[2] read, uio[1] and uio[2] pull | a pull-up of 4.7 kOhm and 400 pF | 8 |
| `cross_sle44xx` | line | uio[0] read, uio[0] pulls | a pull-up of 4.7 kOhm and 400 pF | 8 |
| `sda2506` | line | uio[0] read, uio[0] pulls | a pull-up of 4.7 kOhm and 400 pF | 10 |
| `cross_sda2506` | line | uio[0] read, uio[0] pulls | a pull-up of 4.7 kOhm and 400 pF | 10 |
| `can_node` | line | ui_in[0] and uio[0] and uio[1] read, uio[0] and uio[1] pull | a pull-up of 1 kOhm and 50 pF | 1 |
| `indep_can` | line | uio[0] and uio[1] and uio[2] read, uio[1] and uio[2] pull | a pull-up of 1 kOhm and 50 pF | 1 |
<!-- list: end -->

**Left out, with the reason:**

- **Lines that both sides also drive high:** MDIO, SWDIO, cJTAG's TMSC, AVR PDI, the CMD line of an SD card, Maple Bus, PJDL and PJON, LPC, ISO 11898 behind a transceiver, USB and the CC line of USB Power Delivery. Their pull-up only holds a line that nobody uses. A slow rise there can matter in the gap when the line changes hands. This page does not test that.
- **IEEE 488** in its test drives some lines both ways and pulls others. Not tested.
- **`uart_break`** has two I2C lines in one of its tests. They belong to `i2c_break`, which is on the list by itself.
- **`z80`** looks like it in the search, because its data bus changed only a few times there. Both sides drive that bus high.
- **DALI** has an open pull-up only behind its transceiver, which is not part of the test. Not tested.
- **Tests of planted faults** (`*_mutants`).
- **The demos** with Linux and QEMU. They have their own models of the wires.

## 4. The Rules

- Each test runs alone, first without a delay. If it does not pass then, it says nothing about wires, and it is listed apart.
- Then all lines are late, for the chip and for the test, at a quarter, at half and at the whole limit. Then each line alone, at the same three. Then all lines late for the chip only, and for the test only, at the limit.
- To find where it breaks, all lines are 1.5, 2, 3, 4, 6 and 8 times later than the limit, until the test has failed twice.
- **A test fails if any of its runs up to the limit fails.** No run is repeated, and no failure is taken off the table.
- **Each failure up to the limit gets a verdict by hand,** with its reason: a fault of the program, or a test that measures something a slow wire changes by its nature. A fault of a program gets a number FV-85 or higher, a test that fails before the fix, and the fix. The table with the first run stays on the page.
- **No test can get lost.** `page.py` fails if a test of the list has no result, or has one without all its runs. If a simulator dies, that job runs again, and the page says so.
- A pass says that this test passed with this delay. It does not say that the program works on every bus.

## 5. Results

<!-- results: begin -->
Not run yet.
<!-- results: end -->

The reasons of the failures are written by hand after the run.

## 6. After the Fixes

<!-- fixed: begin -->
Nothing yet.
<!-- fixed: end -->

## 7. With Noise at the Same Time

[Bad wires](bad-wires.md) has slow edges and noise together, for the breakpoints only. Here the other tests of the list get both. These rules were pushed before the run.

- Only tests that pass at the limit without noise. All lines are late at the limit, on both sides.
- The noise is Gaussian, new in each clock, with a sigma of 1 % or 3 % of the supply. It is on the wire while it rises, and only the chip sees it. The threshold is at 70 %, without hysteresis. After a release by the chip itself the noise starts at the threshold, so the first half of it is missing.
- Four settings: the chip's filter of 8 clocks without noise, 1 % without filter, 1 % with the filter, 3 % with the filter. Three seeds for each with noise.
- A test passes a setting if all seeds pass.
- Nothing is changed in a program because of this table. It says which programs need the filter, and whether they still work with it. The host turns the filter on, and the programs do not know about it.

<!-- noise: begin -->
Not run yet.
<!-- noise: end -->
