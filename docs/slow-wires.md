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
- **No test can get lost.** `page.py` fails if a test of the list has no result, or has one without all its runs. If a job dies, it runs again, and the page says so.
- A pass says that this test passed with this delay. It does not say that the program works on every bus.

## 5. Results

<!-- results: begin -->
**126 of 162 tests pass every run up to the limit.** 36 fail in at least one of them.

| Test | Rate or speed | Late at the limit | 1/4 | 1/2 | limit | one line alone, at the limit | late for the chip only | for the test only | passes up to | first fails at |
|---|---|---:|---|---|---|---|---|---|---|---|
| `chip_i2c_controller` | 1875 kHz | 0.171 us, 10 clocks | ok | ok | ok | SCL ok, SDA **fails** | ok | ok | 8 | not up to 8 |
| `chip_i2c_controller_register_read` | 1667 kHz | 0.171 us, 10 clocks | ok | ok | ok | SCL ok, SDA **fails** | ok | ok | 8 | not up to 8 |
| `chip_i2c_target` | 375 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 2 | 3 |
| `chip_i2c_target_read_without_nack` | 373 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 2 | 3 |
| `chip_i2c_target_register_read` | 373 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 2 | 3 |
| `chip_i2c_target_slow_data_line` | 100 kHz | 1.42 us, 85 clocks | ok | **fails** | **fails** | SCL ok, SDA **fails** | ok | ok | 0.25 | 0.5 |
| `chip_indep_i2c_controller` | 134 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 8 | not up to 8 |
| `chip_indep_i2c_transfer` | 117 kHz | 1.42 us, 85 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 8 | not up to 8 |
| `chip_indep_i2c_target_addresses` | 375 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 3 | 4 |
| `chip_indep_i2c_target_mix` | 375 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 2 | 3 |
| `chip_indep_i2c_target_void` | 375 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 3 | 4 |
| `chip_atsha204a_and_negative` | 789 kHz | 0.171 us, 10 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 8 | not up to 8 |
| `chip_ds1307_clock` | 99 kHz | 1.42 us, 85 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 3 | 4 |
| `chip_ds1307_host_and_negative` | 100 kHz | 1.42 us, 85 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 8 | not up to 8 |
| `chip_edid_display_and_negative` | 400 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 2 | 3 |
| `chip_edid_source` | 100 kHz | 1.42 us, 85 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 8 | not up to 8 |
| `chip_eeprom_controller` | 395 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 8 | not up to 8 |
| `chip_eeprom_memory` | 323 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 2 | 3 |
| `chip_eeprom_negative` | 323 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 2 | 3 |
| `cross_eeprom24xx_read_without_nack` | 397 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 2 | 3 |
| `chip_hdcp_sink` | 123 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 8 | not up to 8 |
| `chip_hdcp_source_and_negative` | 395 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 8 | not up to 8 |
| `chip_lm75_host_and_negative` | 395 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 8 | not up to 8 |
| `chip_lm75_sensor` | 99 kHz | 1.42 us, 85 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 3 | 4 |
| `chip_ltc26x7_dac` | 99 kHz | 1.42 us, 85 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 3 | 4 |
| `chip_ltc26x7_host_and_negative` | 395 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 8 | not up to 8 |
| `chip_mlx90614` | 100 kHz | 1.42 us, 85 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 8 | not up to 8 |
| `chip_mlx90614_decoder_fault` | 100 kHz | 1.42 us, 85 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 8 | not up to 8 |
| `chip_mxc6225xu_and_negative` | 395 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 8 | not up to 8 |
| `chip_nunchuk_console_and_negative` | 395 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 8 | not up to 8 |
| `chip_nunchuk_device` | 99 kHz | 1.42 us, 85 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 3 | 4 |
| `chip_pca9571_expander` | 99 kHz | 1.42 us, 85 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 3 | 4 |
| `chip_pca9571_host_and_negative` | 395 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 8 | not up to 8 |
| `chip_rtc8564_clock` | 99 kHz | 1.42 us, 85 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 3 | 4 |
| `chip_rtc8564_host_and_negative` | 100 kHz | 1.42 us, 85 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 8 | not up to 8 |
| `chip_tca6408a_expander` | 99 kHz | 1.42 us, 85 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 3 | 4 |
| `chip_tca6408a_host_and_negative` | 395 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 8 | not up to 8 |
| `chip_xfp_host` | 395 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 8 | not up to 8 |
| `chip_xfp_module_and_negative` | 400 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL ok, SDA ok | ok | ok | 2 | 3 |
| `chip_i2c_break_cut_ack` | 373 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 1 | 1.5 |
| `chip_i2c_break_cut_read` | 199 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 1 | 1.5 |
| `chip_i2c_break_edit_read` | 373 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `chip_i2c_break_edit_write` | 373 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `chip_i2c_break_full_trace` | 373 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `chip_i2c_break_no_pointer` | 373 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `chip_i2c_break_positions` | 536 kHz | 0.171 us, 10 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller **fails**, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `chip_i2c_break_random` | 373 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller **fails**, SCL to the devices ok, SDA to the devices ok | ok | ok | 1 | 1.5 |
| `chip_i2c_break_step_and_remove` | 373 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `chip_i2c_break_transparent` | 373 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `cross_i2c_break_changed_while_running` | 517 kHz | 0.171 us, 10 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 1 | 1.5 |
| `cross_i2c_break_controller_reset` | 496 kHz | 0.171 us, 10 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 1.5 | 2 |
| `cross_i2c_break_edit` | 508 kHz | 0.171 us, 10 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 1 | 1.5 |
| `cross_i2c_break_every_byte` | 476 kHz | 0.426 us, 26 clocks | ok | ok | **fails** | SCL to the controller **fails**, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | **fails** | ok | 0.5 | 1 |
| `cross_i2c_break_linear` | 462 kHz | 0.426 us, 26 clocks | ok | ok | **fails** | SCL to the controller **fails**, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | **fails** | ok | 0.5 | 1 |
| `cross_i2c_break_linear_goes_on` | 480 kHz | 0.426 us, 26 clocks | ok | ok | **fails** | SCL to the controller **fails**, SDA to the controller **fails**, SCL to the devices ok, SDA to the devices ok | **fails** | **fails** | 0.5 | 1 |
| `cross_i2c_break_linear_next_device` | 488 kHz | 0.171 us, 10 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `cross_i2c_break_linear_wrap` | 508 kHz | 0.171 us, 10 clocks | ok | ok | **fails** | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | **fails** | 0.5 | 1 |
| `cross_i2c_break_long_stop` | 496 kHz | 0.171 us, 10 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `cross_i2c_break_odd_stops` | 504 kHz | 0.171 us, 10 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `cross_i2c_break_other_pointer` | 472 kHz | 0.426 us, 26 clocks | ok | ok | **fails** | SCL to the controller **fails**, SDA to the controller **fails**, SCL to the devices ok, SDA to the devices ok | **fails** | ok | 0.5 | 1 |
| `cross_i2c_break_refused_byte` | 465 kHz | 0.426 us, 26 clocks | ok | ok | **fails** | SCL to the controller **fails**, SDA to the controller **fails**, SCL to the devices ok, SDA to the devices ok | **fails** | ok | 0.5 | 1 |
| `cross_i2c_break_slow_device_bus` | 480 kHz | 0.426 us, 26 clocks | ok | ok | **fails** | SCL to the controller **fails**, SDA to the controller **fails**, SCL to the devices ok, SDA to the devices ok | **fails** | **fails** | 0.5 | 1 |
| `cross_i2c_break_slow_host` | 469 kHz | 0.426 us, 26 clocks | ok | ok | **fails** | SCL to the controller **fails**, SDA to the controller **fails**, SCL to the devices ok, SDA to the devices ok | **fails** | ok | 0.5 | 1 |
| `cross_i2c_break_slow_partners` | 129 kHz | 0.426 us, 26 clocks | ok | ok | **fails** | SCL to the controller **fails**, SDA to the controller **fails**, SCL to the devices ok, SDA to the devices ok | **fails** | ok | 0.5 | 1 |
| `cross_i2c_break_standard_mode` | 115 kHz | 1.42 us, 85 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller **fails**, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `cross_i2c_break_transparent` | 469 kHz | 0.426 us, 26 clocks | ok | ok | **fails** | SCL to the controller **fails**, SDA to the controller **fails**, SCL to the devices ok, SDA to the devices ok | **fails** | ok | 0.5 | 1 |
| `chip_onewire_negative` | 1 times life | 0.482 us, 29 clocks | ok | **fails** | **fails** |  | **fails** | **fails** | 0.25 | 0.5 |
| `chip_onewire_overdrive` | 1 times life | 0.482 us, 29 clocks | ok | **fails** | **fails** |  | **fails** | **fails** | 0.25 | 0.5 |
| `chip_onewire_standard` | 1 times life | 2.26 us, 136 clocks | ok | ok | ok |  | ok | ok | 1 | 1.5 |
| `cross_onewire_full_search` | 1 times life | 2.26 us, 136 clocks | **fails** | **fails** | **fails** |  | **fails** | **fails** | - | 0.25 |
| `cross_onewire_presence_early` | 1 times life | 2.26 us, 136 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `cross_onewire_presence_late` | 1 times life | 2.26 us, 136 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `cross_onewire_recovery` | 1 times life | 2.26 us, 136 clocks | **fails** | **fails** | **fails** |  | ok | **fails** | - | 0.25 |
| `cross_onewire_single_slots` | 1 times life | 2.26 us, 136 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `cross_onewire_stuck_and_back` | 1 times life | 2.26 us, 136 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `chip_onewire_alone` | 15 times life | 2.26 us, 9 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `chip_onewire_search` | 15 times life | 2.26 us, 9 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `chip_onewire_search_on` | 15 times life | 2.26 us, 9 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `chip_onewire_select_and_negative` | 15 times life | 2.26 us, 9 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `chip_ds2408_read_and_negative` | 15 times life | 2.26 us, 9 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `chip_ds2408_write` | 15 times life | 2.26 us, 9 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `chip_ds243x_read_and_negative` | 15 times life | 2.26 us, 9 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `chip_ds243x_write` | 15 times life | 2.26 us, 9 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `chip_ds28ea00_chip_and_negative` | 15 times life | 2.26 us, 9 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `chip_ds28ea00_model` | 15 times life | 2.26 us, 9 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `chip_sdq_device` | 15 times life | 2.26 us, 9 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `chip_sdq_host` | 15 times life | 2.26 us, 9 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `chip_sdq_negative` | 15 times life | 2.26 us, 9 clocks | ok | ok | ok |  | ok | ok | 3 | 4 |
| `chip_sdq_nominal_rate` | 1 times life | 2.26 us, 136 clocks | ok | ok | ok |  | ok | ok | 3 | 4 |
| `cross_sdq_device_hosts` | 15 times life | 2.26 us, 9 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `cross_sdq_device_restart` | 15 times life | 2.26 us, 9 clocks | ok | ok | ok |  | ok | ok | 4 | 6 |
| `cross_sdq_host_corners` | 15 times life | 2.26 us, 9 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `cross_sdq_host_no_device` | 15 times life | 2.26 us, 9 clocks | ok | ok | ok |  | ok | ok | 3 | 4 |
| `cross_sdq_host_slots` | 15 times life | 2.26 us, 9 clocks | ok | ok | ok |  | ok | ok | 3 | 4 |
| `chip_cec_arbitration` | 250 times life | 137 us, 33 clocks | ok | **fails** | **fails** |  | ok | **fails** | 0.25 | 0.5 |
| `chip_cec_follower` | 250 times life | 137 us, 33 clocks | **fails** | **fails** | **fails** |  | **fails** | **fails** | - | 0.25 |
| `chip_cec_initiator` | 250 times life | 137 us, 33 clocks | ok | **fails** | **fails** |  | ok | **fails** | 0.25 | 0.5 |
| `chip_cec_negative` | 250 times life | 137 us, 33 clocks | ok | **fails** | **fails** |  | ok | **fails** | 0.25 | 0.5 |
| `cross_cec_follower` | 250 times life | 137 us, 33 clocks | ok | **fails** | **fails** |  | ok | **fails** | 0.25 | 0.5 |
| `cross_cec_initiator` | 250 times life | 137 us, 33 clocks | ok | ok | ok |  | ok | ok | 1 | 1.5 |
| `cross_cec_unregistered` | 250 times life | 137 us, 33 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `chip_lin_commander` | 12 times life | 6.02 us, 30 clocks | **fails** | **fails** | **fails** |  | ok | **fails** | - | 0.25 |
| `chip_lin_negative` | 12 times life | 6.02 us, 30 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `chip_lin_responder` | 12 times life | 6.02 us, 30 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `cross_lin_after_bad_frames` | 12 times life | 6.02 us, 30 clocks | ok | ok | ok |  | ok | ok | 4 | 6 |
| `cross_lin_break_after_lone_break` | 12 times life | 6.02 us, 30 clocks | ok | ok | ok |  | ok | ok | 4 | 6 |
| `cross_lin_commander_next_header` | 12 times life | 6.02 us, 30 clocks | ok | **fails** | **fails** |  | ok | **fails** | 0.25 | 0.5 |
| `cross_lin_header_cut_after_sync` | 12 times life | 6.02 us, 30 clocks | ok | ok | ok |  | ok | ok | 4 | 6 |
| `cross_lin_receive_back_to_back` | 12 times life | 6.02 us, 30 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `chip_swim_negative` | 1 times life | 0.1 us, 6 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `chip_swim_session` | 1 times life | 0.1 us, 6 clocks | **fails** | **fails** | **fails** |  | ok | **fails** | - | 0.25 |
| `cross_swim_gives_up` | 1 times life | 0.1 us, 6 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `cross_swim_high_speed` | 1 times life | 0.1 us, 6 clocks | ok | ok | **fails** |  | ok | **fails** | 0.5 | 1 |
| `cross_swim_low_speed` | 1 times life | 0.1 us, 6 clocks | ok | ok | **fails** |  | ok | **fails** | 0.5 | 1 |
| `cross_swim_refused_frames` | 1 times life | 0.1 us, 6 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `chip_am230x_host` | 7.5 times life | 2.26 us, 18 clocks | ok | ok | ok |  | ok | ok | 1 | 1.5 |
| `chip_am230x_host_errors` | 7.5 times life | 2.26 us, 18 clocks | ok | ok | ok |  | ok | ok | 8 | not up to 8 |
| `chip_am230x_negative` | 7.5 times life | 2.26 us, 18 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `chip_am230x_sensor` | 7.5 times life | 2.26 us, 18 clocks | ok | ok | **fails** |  | ok | **fails** | 0.5 | 1 |
| `cross_host_and_sensor` | 7.5 times life | 2.26 us, 18 clocks | ok | ok | ok |  | ok | ok | 8 | not up to 8 |
| `cross_host_dead_sensor` | 7.5 times life | 2.26 us, 18 clocks | ok | ok | ok |  | ok | ok | 8 | not up to 8 |
| `cross_host_limits` | 7.5 times life | 2.26 us, 18 clocks | ok | ok | ok |  | ok | ok | 8 | not up to 8 |
| `cross_sensor_update` | 7.5 times life | 2.26 us, 18 clocks | ok | ok | ok |  | ok | ok | 1 | 1.5 |
| `chip_ps2_device` | 1 times life | 2.26 us, 136 clocks | ok | **fails** | **fails** | CLK **fails**, DATA ok | ok | **fails** | 0.25 | 0.5 |
| `chip_indep_ps2_after_inhibit` | 1 times life | 2.26 us, 136 clocks | ok | ok | ok | CLK ok, DATA ok | ok | ok | 6 | 8 |
| `chip_indep_ps2_bytes` | 1 times life | 2.26 us, 136 clocks | ok | ok | ok | CLK ok, DATA ok | ok | ok | 2 | 3 |
| `chip_indep_ps2_clock` | 1 times life | 2.26 us, 136 clocks | **fails** | **fails** | **fails** | CLK **fails**, DATA ok | ok | **fails** | - | 0.25 |
| `chip_indep_ps2_inhibit` | 1 times life | 2.26 us, 136 clocks | ok | ok | ok | CLK ok, DATA ok | ok | ok | 2 | 3 |
| `chip_sle44xx_negative` | 8 times life | 2.26 us, 17 clocks | ok | ok | **fails** |  | ok | **fails** | 0.5 | 1 |
| `chip_sle44xx_real_rate` | 1 times life | 2.26 us, 136 clocks | ok | ok | ok |  | ok | ok | 3 | 4 |
| `chip_sle44xx_session` | 8 times life | 2.26 us, 17 clocks | ok | ok | **fails** |  | ok | **fails** | 0.5 | 1 |
| `cross_sle44xx_code_and_write` | 8 times life | 2.26 us, 17 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `cross_sle44xx_reads` | 8 times life | 2.26 us, 17 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `chip_sda2506` | 10 times life | 2.26 us, 14 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `chip_sda2506_negative` | 10 times life | 2.26 us, 14 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `cross_sda2506_after_a_pause` | 10 times life | 2.26 us, 14 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `cross_sda2506_cells` | 10 times life | 2.26 us, 14 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `cross_sda2506_real_rate` | 10 times life | 2.26 us, 14 clocks | ok | ok | ok |  | ok | ok | 8 | not up to 8 |
| `chip_can_node_arbitration` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 8 | not up to 8 |
| `chip_can_node_clocks` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | **fails** | 4 | 6 |
| `chip_can_node_fastest` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 6 | 8 |
| `chip_can_node_negative` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 6 | 8 |
| `chip_can_node_talks` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 8 | not up to 8 |
| `chip_indep_can_after_flags` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 8 | not up to 8 |
| `chip_indep_can_arbitration` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `chip_indep_can_listen` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `chip_indep_can_no_ack` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 3 | 4 |
| `chip_indep_can_no_ack_gap` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 3 | 4 |
| `chip_indep_can_race` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `chip_indep_can_rates` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 3 | 4 |
| `chip_indep_can_rx_clock` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `chip_indep_can_rx_flips` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `chip_indep_can_rx_glitch` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 8 | not up to 8 |
| `chip_indep_can_rx_join` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `chip_indep_can_rx_noise` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `chip_indep_can_rx_random` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `chip_indep_can_rx_slow_host` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `chip_indep_can_rx_tail` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `chip_indep_can_soak` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 3 | 4 |
| `chip_indep_can_transceiver` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `chip_indep_can_tx_errors` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 3 | 4 |
| `chip_indep_can_tx_random` | 1 times life | 0.0602 us, 4 clocks | ok | ok | ok |  | ok | ok | 3 | 4 |

From run [52817958897](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52817958897) (128 tests), run [52830119236](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52830119236) (1 tests), run [52831766901](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52831766901) (29 tests), run [52835904505](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52835904505) (4 tests).
<!-- results: end -->

**It took more than one run.** In the first, three tests had file names of more than 128 characters. The testbench cut them off, found no file with the delays, and their modules stopped. No finished test lost its delay that way, and a missing file stops the run now. The first run was also cancelled while `i2c_break` was still going, because that module was too slow for one job. Later runs took what was missing. No result was replaced. `cross_i2c_break_slow_data_line` is not in the table, because it was written with the repair.

### The Verdicts

Written by hand after the run. Not every one of them has been shown by a test of its own.

**Six faults of programs,** all repaired ([FV-85 to FV-90](firmware-verification.md#slow-wires)): `i2c_break`, `lin_node`, `cec_rx`, `am230x_sensor`, `ps2_device`, `sle44xx_reader`. Their tests in the table: `chip_i2c_break_positions` and `_random`, `cross_i2c_break` where SDA to the controller is late or all lines are late for the test only, `cross_lin_commander_next_header`, `chip_lin_commander`, all of `cec` and `cross_cec`, `chip_am230x_sensor`, `chip_ps2_device`, `chip_indep_ps2_clock` and both of `sle44xx`.

**The others measure something else:**

- **`i2c_controller`, two tests:** they run at 1.67 and 1.88 MHz, above every mode of I2C.
- **`i2c_target_slow_data_line`:** the test has a slow SDA of its own, and this delay comes on top.
- **`cross_i2c_break` with SCL late for the chip:** the controller of the test keeps SCL high for 0.6 us, the shortest time that I2C allows at 400 kHz. It counts from the moment when it sees SCL high itself. The chip sees it up to 0.43 us later in this testbench, and the rise that the test already has, up to 0.28 us, comes on top. So the chip gets a high time that I2C forbids.
- **`cross_i2c_break` with SDA late for the chip:** the same with the data. The controller sets it 0.1 us before SCL at 400 kHz. On a slow wire a controller has to begin earlier, and this one does not know that the wire is slow.
- **1-Wire in overdrive:** the limit is that of a bus at standard speed. The program reads with a rise of up to 0.52 us and fails at 0.55. Its README said 0.6 and is corrected.
- **SWIM:** the tests measure the length of each low to a fraction of a clock, and a slow rise makes a low longer.
- **`chip_can_node_clocks`:** the bus is late for the test only, and its clock is 0.5 % off at the same time.
- **`chip_lin_commander` after the repair:** the test wants each bit of the sync field within 3 %, and the slow line itself takes 12 %.

**The second I2C breakpoint tests with a controller that knows its wire.** `SLOW_SDA=up` or `down` gives SDA of one bus the slowest rise that I2C allows, and leaves every other line fast. The controller then begins its data and its waiting times earlier, as it has to on such a bus. This needs no testbench of its own. With the repaired program all 18 tests pass both ways. With the program before the repair, 17 of the 18 fail for `up`, and `cross_i2c_break_standard_mode` passes, because at 100 kHz the controller holds SCL low long enough. A slow SCL is not in this trial. These runs were made on the author's machine, with a draft of the same change for the old program, and have no CI record.

## 6. After the Fixes

<!-- fixed: begin -->
**48 of 61 tests pass every run up to the limit.** 13 fail in at least one of them.

| Test | Rate or speed | Late at the limit | 1/4 | 1/2 | limit | one line alone, at the limit | late for the chip only | for the test only | passes up to | first fails at |
|---|---|---:|---|---|---|---|---|---|---|---|
| `chip_i2c_break_cut_ack` | 373 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 1 | 1.5 |
| `chip_i2c_break_cut_read` | 199 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 1 | 1.5 |
| `chip_i2c_break_edit_read` | 373 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `chip_i2c_break_edit_write` | 373 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `chip_i2c_break_full_trace` | 373 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `chip_i2c_break_no_pointer` | 373 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `chip_i2c_break_positions` | 484 kHz | 0.171 us, 10 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `chip_i2c_break_random` | 373 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 1 | 1.5 |
| `chip_i2c_break_step_and_remove` | 366 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `chip_i2c_break_transparent` | 373 kHz | 0.426 us, 26 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `cross_i2c_break_changed_while_running` | 469 kHz | 0.426 us, 26 clocks | ok | ok | **fails** | SCL to the controller **fails**, SDA to the controller **fails**, SCL to the devices ok, SDA to the devices ok | **fails** | ok | 0.5 | 1 |
| `cross_i2c_break_controller_reset` | 496 kHz | 0.171 us, 10 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `cross_i2c_break_edit` | 508 kHz | 0.171 us, 10 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `cross_i2c_break_every_byte` | 476 kHz | 0.426 us, 26 clocks | ok | ok | **fails** | SCL to the controller **fails**, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | **fails** | ok | 0.5 | 1 |
| `cross_i2c_break_linear` | 429 kHz | 0.426 us, 26 clocks | ok | ok | **fails** | SCL to the controller **fails**, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | **fails** | ok | 0.5 | 1 |
| `cross_i2c_break_linear_goes_on` | 480 kHz | 0.426 us, 26 clocks | ok | ok | **fails** | SCL to the controller **fails**, SDA to the controller **fails**, SCL to the devices ok, SDA to the devices ok | **fails** | ok | 0.5 | 1 |
| `cross_i2c_break_linear_next_device` | 488 kHz | 0.171 us, 10 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `cross_i2c_break_linear_wrap` | 508 kHz | 0.171 us, 10 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `cross_i2c_break_long_stop` | 492 kHz | 0.171 us, 10 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `cross_i2c_break_odd_stops` | 504 kHz | 0.171 us, 10 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `cross_i2c_break_other_pointer` | 472 kHz | 0.426 us, 26 clocks | ok | ok | **fails** | SCL to the controller **fails**, SDA to the controller **fails**, SCL to the devices ok, SDA to the devices ok | **fails** | ok | 0.5 | 1 |
| `cross_i2c_break_refused_byte` | 465 kHz | 0.426 us, 26 clocks | ok | ok | **fails** | SCL to the controller **fails**, SDA to the controller **fails**, SCL to the devices ok, SDA to the devices ok | **fails** | ok | 0.5 | 1 |
| `cross_i2c_break_slow_data_line` | 522 kHz | 0.171 us, 10 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller **fails**, SCL to the devices ok, SDA to the devices ok | ok | ok | 1.5 | 2 |
| `cross_i2c_break_slow_device_bus` | 480 kHz | 0.426 us, 26 clocks | ok | ok | **fails** | SCL to the controller **fails**, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | **fails** | ok | 0.5 | 1 |
| `cross_i2c_break_slow_host` | 429 kHz | 0.426 us, 26 clocks | ok | ok | **fails** | SCL to the controller **fails**, SDA to the controller **fails**, SCL to the devices ok, SDA to the devices ok | **fails** | ok | 0.5 | 1 |
| `cross_i2c_break_slow_partners` | 129 kHz | 0.426 us, 26 clocks | ok | ok | **fails** | SCL to the controller **fails**, SDA to the controller ok, SCL to the devices ok, SDA to the devices ok | **fails** | ok | 0.5 | 1 |
| `cross_i2c_break_standard_mode` | 115 kHz | 1.42 us, 85 clocks | ok | ok | ok | SCL to the controller ok, SDA to the controller **fails**, SCL to the devices ok, SDA to the devices ok | ok | ok | 2 | 3 |
| `cross_i2c_break_transparent` | 465 kHz | 0.426 us, 26 clocks | ok | ok | **fails** | SCL to the controller **fails**, SDA to the controller **fails**, SCL to the devices ok, SDA to the devices ok | **fails** | ok | 0.5 | 1 |
| `chip_cec_arbitration` | 250 times life | 137 us, 33 clocks | ok | ok | ok |  | ok | ok | 1 | 1.5 |
| `chip_cec_follower` | 250 times life | 137 us, 33 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `chip_cec_initiator` | 250 times life | 137 us, 33 clocks | ok | ok | ok |  | ok | ok | 1 | 1.5 |
| `chip_cec_negative` | 250 times life | 137 us, 33 clocks | ok | ok | ok |  | ok | ok | 1 | 1.5 |
| `cross_cec_follower` | 250 times life | 137 us, 33 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `cross_cec_initiator` | 250 times life | 137 us, 33 clocks | ok | ok | ok |  | ok | ok | 1 | 1.5 |
| `cross_cec_unregistered` | 250 times life | 137 us, 33 clocks | ok | ok | ok |  | ok | ok | 3 | 4 |
| `chip_lin_commander` | 12 times life | 6.02 us, 30 clocks | **fails** | **fails** | **fails** |  | ok | **fails** | - | 0.25 |
| `chip_lin_negative` | 12 times life | 6.02 us, 30 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `chip_lin_responder` | 12 times life | 6.02 us, 30 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `cross_lin_after_bad_frames` | 12 times life | 6.02 us, 30 clocks | ok | ok | ok |  | ok | ok | 4 | 6 |
| `cross_lin_break_after_lone_break` | 12 times life | 6.02 us, 30 clocks | ok | ok | ok |  | ok | ok | 4 | 6 |
| `cross_lin_commander_next_header` | 12 times life | 6.02 us, 30 clocks | ok | ok | ok |  | ok | ok | 1 | 1.5 |
| `cross_lin_header_cut_after_sync` | 12 times life | 6.02 us, 30 clocks | ok | ok | ok |  | ok | ok | 4 | 6 |
| `cross_lin_receive_back_to_back` | 12 times life | 6.02 us, 30 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `chip_am230x_host` | 7.5 times life | 2.26 us, 18 clocks | ok | ok | ok |  | ok | ok | 1 | 1.5 |
| `chip_am230x_host_errors` | 7.5 times life | 2.26 us, 18 clocks | ok | ok | ok |  | ok | ok | 8 | not up to 8 |
| `chip_am230x_negative` | 7.5 times life | 2.26 us, 18 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `chip_am230x_sensor` | 7.5 times life | 2.26 us, 18 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `cross_host_and_sensor` | 7.5 times life | 2.26 us, 18 clocks | ok | ok | ok |  | ok | ok | 8 | not up to 8 |
| `cross_host_dead_sensor` | 7.5 times life | 2.26 us, 18 clocks | ok | ok | ok |  | ok | ok | 8 | not up to 8 |
| `cross_host_limits` | 7.5 times life | 2.26 us, 18 clocks | ok | ok | ok |  | ok | ok | 8 | not up to 8 |
| `cross_sensor_update` | 7.5 times life | 2.26 us, 18 clocks | ok | ok | ok |  | ok | ok | 2 | 3 |
| `chip_ps2_device` | 1 times life | 2.26 us, 136 clocks | ok | ok | ok | CLK ok, DATA ok | ok | ok | 1.5 | 2 |
| `chip_indep_ps2_after_inhibit` | 1 times life | 2.26 us, 136 clocks | ok | ok | ok | CLK ok, DATA ok | ok | ok | 8 | not up to 8 |
| `chip_indep_ps2_bytes` | 1 times life | 2.26 us, 136 clocks | ok | ok | ok | CLK ok, DATA ok | ok | ok | 3 | 4 |
| `chip_indep_ps2_clock` | 1 times life | 2.26 us, 136 clocks | ok | ok | ok | CLK ok, DATA ok | ok | ok | 1.5 | 2 |
| `chip_indep_ps2_inhibit` | 1 times life | 2.26 us, 136 clocks | ok | ok | ok | CLK ok, DATA ok | ok | ok | 3 | 4 |
| `chip_sle44xx_negative` | 8 times life | 2.26 us, 17 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `chip_sle44xx_real_rate` | 1 times life | 2.26 us, 136 clocks | ok | ok | ok |  | ok | ok | 3 | 4 |
| `chip_sle44xx_session` | 8 times life | 2.26 us, 17 clocks | ok | ok | ok |  | ok | ok | 1.5 | 2 |
| `cross_sle44xx_code_and_write` | 8 times life | 2.26 us, 17 clocks | ok | ok | ok |  | ok | ok | 3 | 4 |
| `cross_sle44xx_reads` | 8 times life | 2.26 us, 17 clocks | ok | ok | ok |  | ok | ok | 3 | 4 |

From run [52867318919](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52867318919) (61 tests).
<!-- fixed: end -->

This is every test of the 12 modules that use one of the six repaired programs. The same 60 tests had 35 passes before the repairs.

**The 13 that still fail measure something else,** by the verdicts in section 5:

- **12 of `cross_i2c_break`:** SCL or SDA is late for the chip, and the controller of the test allows for no slow wire. None of them fails any more when the lines are late for the test only, which is what FV-85 was. To check the reason, the controller got 0.45 us more for each of its times, and three times that for the low time of SCL. Then 17 of the 18 tests pass with 26 clocks, in all of five settings: all lines late on both sides, for the chip only, for the test only, and SCL or SDA to the controller alone. The 18th, `cross_i2c_break_slow_data_line`, sets its own times and is left out. It has a slow SDA of its own already, and the delay comes on top. For `cross_i2c_break_standard_mode` 26 clocks are less than its limit of 85. These runs were made on the author's machine and have no CI record.
- **`chip_lin_commander`:** it wants each bit of the sync field within 3 %, and the slow line itself takes 12 %.

**One test passed before and fails now:** `cross_i2c_break_changed_while_running`. The repair did not cause it. The limit goes by the rate that a test measures on its clock, and this one gave 517 kHz in the first run and 469 kHz now. So it got 10 clocks then and 26 now. With 26 clocks the program before the repair fails too, and also with the lines late for the test only.

**A weakness of the rule in section 4.** The controller of these tests runs at its fastest, a little under or over 480 kHz. Above it a test gets the limit of 1 MHz, which is shorter. Six tests of `cross_i2c_break` and the new one were only tested with 10 clocks for that reason. The trial above has them with 26, except the new one.

## 7. With Noise at the Same Time

[Bad wires](bad-wires.md) has slow edges and noise together, for the breakpoints only. Here the other tests of the list get both. These rules were pushed before the run.

- Only tests that pass at the limit without noise. All lines are late at the limit, on both sides.
- The noise is Gaussian, new in each clock, with a sigma of 1 % or 3 % of the supply. It is on the wire while it rises, and only the chip sees it. The threshold is at 70 %, without hysteresis. After a release by the chip itself the noise starts at the threshold, so the first half of it is missing.
- Four settings: the chip's filter of 8 clocks without noise, 1 % without filter, 1 % with the filter, 3 % with the filter. Three seeds for each with noise.
- A test passes a setting if all seeds pass.
- Nothing is changed in a program because of this table. It says which programs need the filter, and whether they still work with it. The host turns the filter on, and the programs do not know about it.

<!-- noise: begin -->
Of 96 tests pass: 80 with no noise, filter of 8 clocks, 89 with 1 %, no filter, 80 with 1 %, filter of 8, 78 with 3 %, filter of 8.

| Test | Late | no noise, filter of 8 clocks | 1 %, no filter | 1 %, filter of 8 | 3 %, filter of 8 |
|---|---:|---|---|---|---|
| `chip_i2c_controller` | 10 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_i2c_controller_register_read` | 10 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_i2c_target` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_i2c_target_read_without_nack` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_i2c_target_register_read` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_indep_i2c_controller` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_indep_i2c_transfer` | 85 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_indep_i2c_target_addresses` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_indep_i2c_target_mix` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_indep_i2c_target_void` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_atsha204a_and_negative` | 10 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_ds1307_clock` | 85 clocks | 1 of 1 | **0 of 3** | 3 of 3 | 3 of 3 |
| `chip_ds1307_host_and_negative` | 85 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_edid_display_and_negative` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_edid_source` | 85 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_eeprom_controller` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_eeprom_memory` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_eeprom_negative` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_eeprom24xx_read_without_nack` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_hdcp_sink` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_hdcp_source_and_negative` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_lm75_host_and_negative` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_lm75_sensor` | 85 clocks | 1 of 1 | **0 of 3** | 3 of 3 | 3 of 3 |
| `chip_ltc26x7_dac` | 85 clocks | 1 of 1 | **1 of 3** | 3 of 3 | 3 of 3 |
| `chip_ltc26x7_host_and_negative` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_mlx90614` | 85 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_mlx90614_decoder_fault` | 85 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_mxc6225xu_and_negative` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_nunchuk_console_and_negative` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_nunchuk_device` | 85 clocks | 1 of 1 | **0 of 3** | 3 of 3 | 3 of 3 |
| `chip_pca9571_expander` | 85 clocks | 1 of 1 | **2 of 3** | 3 of 3 | 3 of 3 |
| `chip_pca9571_host_and_negative` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_rtc8564_clock` | 85 clocks | 1 of 1 | **0 of 3** | 3 of 3 | 3 of 3 |
| `chip_rtc8564_host_and_negative` | 85 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_tca6408a_expander` | 85 clocks | 1 of 1 | **1 of 3** | 3 of 3 | 3 of 3 |
| `chip_tca6408a_host_and_negative` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_xfp_host` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_xfp_module_and_negative` | 26 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_onewire_standard` | 136 clocks | **0 of 1** | 3 of 3 | **0 of 3** | **0 of 3** |
| `cross_onewire_presence_early` | 136 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_onewire_presence_late` | 136 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_onewire_single_slots` | 136 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_onewire_stuck_and_back` | 136 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_onewire_alone` | 9 clocks | **0 of 1** | 3 of 3 | **0 of 3** | **0 of 3** |
| `chip_onewire_search` | 9 clocks | **0 of 1** | 3 of 3 | **0 of 3** | **0 of 3** |
| `chip_onewire_search_on` | 9 clocks | **0 of 1** | 3 of 3 | **0 of 3** | **0 of 3** |
| `chip_onewire_select_and_negative` | 9 clocks | **0 of 1** | 3 of 3 | **0 of 3** | **0 of 3** |
| `chip_ds2408_read_and_negative` | 9 clocks | **0 of 1** | 3 of 3 | **0 of 3** | **0 of 3** |
| `chip_ds2408_write` | 9 clocks | **0 of 1** | 3 of 3 | **0 of 3** | **0 of 3** |
| `chip_ds243x_read_and_negative` | 9 clocks | **0 of 1** | 3 of 3 | **0 of 3** | **0 of 3** |
| `chip_ds243x_write` | 9 clocks | **0 of 1** | 3 of 3 | **0 of 3** | **0 of 3** |
| `chip_ds28ea00_chip_and_negative` | 9 clocks | **0 of 1** | 3 of 3 | **0 of 3** | **0 of 3** |
| `chip_ds28ea00_model` | 9 clocks | **0 of 1** | 3 of 3 | **0 of 3** | **0 of 3** |
| `chip_sdq_device` | 9 clocks | **0 of 1** | 3 of 3 | **0 of 3** | **0 of 3** |
| `chip_sdq_host` | 9 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_sdq_negative` | 9 clocks | **0 of 1** | 3 of 3 | **0 of 3** | **0 of 3** |
| `chip_sdq_nominal_rate` | 136 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_sdq_device_hosts` | 9 clocks | **0 of 1** | 3 of 3 | **0 of 3** | **0 of 3** |
| `cross_sdq_device_restart` | 9 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_sdq_host_corners` | 9 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_sdq_host_no_device` | 9 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_sdq_host_slots` | 9 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_cec_initiator` | 33 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_cec_unregistered` | 33 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_lin_negative` | 30 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_lin_responder` | 30 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_lin_after_bad_frames` | 30 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_lin_break_after_lone_break` | 30 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_lin_header_cut_after_sync` | 30 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_lin_receive_back_to_back` | 30 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_swim_negative` | 6 clocks | 1 of 1 | 3 of 3 | 3 of 3 | **2 of 3** |
| `cross_swim_gives_up` | 6 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_swim_refused_frames` | 6 clocks | 1 of 1 | 3 of 3 | 3 of 3 | **0 of 3** |
| `chip_am230x_host` | 18 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_am230x_host_errors` | 18 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_am230x_negative` | 18 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_host_and_sensor` | 18 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_host_dead_sensor` | 18 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_host_limits` | 18 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_sensor_update` | 18 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_indep_ps2_after_inhibit` | 136 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_indep_ps2_bytes` | 136 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_indep_ps2_inhibit` | 136 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_sle44xx_real_rate` | 136 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_sle44xx_code_and_write` | 17 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_sle44xx_reads` | 17 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_sda2506` | 14 clocks | **0 of 1** | 3 of 3 | **0 of 3** | **0 of 3** |
| `chip_sda2506_negative` | 14 clocks | **0 of 1** | 3 of 3 | **0 of 3** | **0 of 3** |
| `cross_sda2506_after_a_pause` | 14 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_sda2506_cells` | 14 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `cross_sda2506_real_rate` | 14 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_can_node_arbitration` | 4 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_can_node_clocks` | 4 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_can_node_fastest` | 4 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_can_node_negative` | 4 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |
| `chip_can_node_talks` | 4 clocks | 1 of 1 | 3 of 3 | 3 of 3 | 3 of 3 |

From run [52867334552](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52867334552).
<!-- noise: end -->

**What it shows:**

- **An I2C target needs the filter on a slow bus.** Seven tests at 100 kHz fail with 1 % of noise, and all seven pass with the filter, also at 3 %. They all use `i2c_target`.
- **The filter costs time, and a test that runs faster than life has less of it.** 16 tests fail with the filter even without noise. The filter makes every edge 0.13 us later. In 13 of the 16, a run at 15 times life makes that 2 us, and in the two of `sda2506`, at 10 times life, 1.3 us. This says little about these programs at their real rate, where nobody has tried it here.
- **`chip_onewire_standard` runs at the real rate and fails with the filter too.** The delay is at its limit already, and the filter comes on top. It reads a line of 2.26 us and fails at 3.4 us, and with the filter it fails at 2.4 us. So the filter does not go together with the slowest bus that I took for 1-Wire.
- **SWIM:** two tests fail with 3 % of noise even with the filter. Nobody looked for the reason.

The list for this run comes from the first run in section 5. The tests that passed only after a repair are not in it.

