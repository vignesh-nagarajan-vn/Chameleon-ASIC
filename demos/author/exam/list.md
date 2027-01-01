# The author exam: a second list of driver bugs that others made and fixed

`rewind` takes the recording of a bus and the program, runs the program again, and follows one wrong byte back to the lines of C that computed it.
This page fixes the exam for it, before it runs: which bugs, which byte is wrong and which is right, and how a result is scored.

It was written by a session that had not seen `rewind` or anything about how it works inside, and that does not run the exam.
No bug was chosen or dropped by how well such a tool could do.

## The rule

There are two groups. In both, commits are taken newest first, and no bug is taken that this project has used before.

**Group A is Zephyr**, with the rule of [the first list](../../real-bugs/list.md#the-rule), points 1 to 7, without a change.
The first list stopped at number 121 of 268. This one goes on at 122 and reads to the end.

**Group B is two more projects:** [NuttX](https://github.com/apache/nuttx), and [esp-idf-lib](https://github.com/UncleRus/esp-idf-lib), a collection of I2C drivers for the ESP32. The rule is the same, with these differences:

- The history up to [`7c0ce817`](https://github.com/apache/nuttx/commit/7c0ce817d094c5057778864a26f546ae947c19a4) and [`90374c67`](https://github.com/UncleRus/esp-idf-lib/commit/90374c67c5c6411553b35354e09ba75d917dddd3), from 2010 on. RIOT had no first year either, for the same reason: there are fewer drivers.
- The folders of NuttX are `drivers/` with `sensors`, `timers` (its clocks are there), `eeprom`, `ioexpander`, `leds`, `power` and `analog`. They are the same kinds of device as in point 2. For esp-idf-lib it is `components`.
- The search stops at five bugs in each project, so that neither fills the list.
- A change to an example program does not count as a second `.c` file.

[`candidates.py`](candidates.py) applies points 1 and 2. It finds 147 commits for Zephyr (numbers 122 to 268), 88 for NuttX and 101 for esp-idf-lib.
This rule for group B was written and committed before any change of group B was read. Group A had been read by then, and gave too few for 20.

The data of this page is in [`bugs.toml`](bugs.toml). The scoring is [`score.py`](score.py), and the check of the bytes is [`bytes.py`](bytes.py).

## The bugs

There are 24: 15 in group A and 9 in group B. An AI (Claude Code) read the changes and judged points 3 to 7. Whoever runs `candidates.py` gets the same commits and can check it. No commit here was used in this project before, but some of the drivers were, with other bugs: `bq274xx`, the PCA series and `pcf8563`.

### Group A, Zephyr

| No. | Fix, author, date | Name | What was wrong | What the test program does | Device and place | Wrong byte | Right byte | Source of the right byte |
|---|---|---|---|---|---|---|---|---|
| 143 | [`35608e295d`](https://github.com/zephyrproject-rtos/zephyr/commit/35608e295ddaa304077ef6457364c0e6daa7e711), Oleksii Shcherbyna, 2025-06-25 | `bq27427` | The chemistry is chosen with the variable of the old one, not of the wanted one: the chip keeps the old chemistry. | driver start, battery chemistry B | `0x55`, register `0x00`, write 6 | `0x30` | `0x31` | commit message; BQ27427 technical reference, Control() subcommand CHEM_B 0x0031 |
| 150 | [`b921db6608`](https://github.com/zephyrproject-rtos/zephyr/commit/b921db6608bb779d16dba6b8b73b6c033f143cbb), Clément Laigle, 2025-06-10 | `as6212` | This part has other rates than its relatives: what means 16 Hz there is 8 Hz here. The driver sends 4 Hz. | sensor_attr_set, sampling frequency 8 Hz | `0x48`, register `0x01`, byte 1, write 2 | `0x80` | `0xC0` | commit message; AS6212 data sheet, configuration register, conversion rate in bits 7:6 |
| 157 | [`f8416de09e`](https://github.com/zephyrproject-rtos/zephyr/commit/f8416de09ea1cf24eaa21862c8c391641f786954), Luis Ubieda, 2025-05-16 | `adxl345` | A second line in the configuration sets the rate to 25 Hz again, over the one of the devicetree. | driver start, output data rate 100 Hz | `0x1D`, register `0x2C`, write 2 | `0x08` | `0x0A` | commit message; ADXL345 data sheet, BW_RATE, rate codes |
| 164 | [`a1edfb41fd`](https://github.com/zephyrproject-rtos/zephyr/commit/a1edfb41fd2f746ff1521bf9413ea28a43eba488), Victor Brzeski, 2025-04-04 | `pcal6534` | The table of registers has the addresses of another layout: the output value goes to an input register. | gpio_pin_configure, pin 0, output low | `0x22`, register `0x04`, write 2 | `0xFE` | `0xFE` in register `0x05` | commit message; PCAL6534 data sheet, register map, output port 0 at 0x05 |
| 169 | [`c87900aa40`](https://github.com/zephyrproject-rtos/zephyr/commit/c87900aa4090fac09a7592e222d58c2c55a1979c), Chekhov Ma, 2025-03-10 | `adp5585` | The first value of the output goes to the register for the kind of output. | gpio_pin_configure, pin 3, output high | `0x34`, register `0x25` | `0x08` | `0x08` in register `0x23` | commit message; ADP5585 data sheet, GPO_DATA_OUT_A at 0x23 |
| 171 | [`467e15ddd3`](https://github.com/zephyrproject-rtos/zephyr/commit/467e15ddd3ea1c58c5f3f514480e63a04e58d5e3), Måns Ansgariusson, 2025-02-28 | `rx8130ce` | The bit that says whether the alarm is for a day of the month is cleared for it, and has to be set. | rtc_alarm_set_time, with a day of the month | `0x32`, register `0x1C`, write 2 | `0xC0` | `0xC8` | commit message; RX8130CE application manual, extension register, WADA bit |
| 195 | [`a2e920cf96`](https://github.com/zephyrproject-rtos/zephyr/commit/a2e920cf968979ab634d9232ad39d36aefb96905), Andrew Feldhaus, 2024-11-08 | `ds1307` | To start the clock, the driver writes the register with everything but the seconds: they become 0. | driver start, the clock stands at 25 seconds | `0x68`, register `0x00` | `0x00` | `0x25` | commit message; DS1307 data sheet, seconds register, CH in bit 7 |
| 200 | [`7ff72ee55e`](https://github.com/zephyrproject-rtos/zephyr/commit/7ff72ee55e4a593c27d6d538165c618da1bc654e), Jakub Topic, 2024-08-21 | `rv3028` | An alarm without a minute writes the minute that was not given, not the bit that switches it off. | rtc_alarm_set_time, hour only | `0x52`, register `0x07`, write 2 | `0x02` | `0x80` | commit message; RV-3028-C7 manual, minutes alarm register, AE_M in bit 7 |
| 223 | [`ba90f160b9`](https://github.com/zephyrproject-rtos/zephyr/commit/ba90f160b9865530e6b8d66bbc23d024849a7c9c), Jan Kubiznak, 2024-04-11 | `ads1119` | The values are masked, but never shifted to their place: all of them become 0. | adc_channel_setup, AIN0, gain 4, 330 samples per second | `0x40`, register `0x40` | `0x00` | `0x78` | commit message; ADS1119 data sheet, configuration register |
| 232 | [`c743e72756`](https://github.com/zephyrproject-rtos/zephyr/commit/c743e727566cb7454583c1e657ff98ed2b36dbe1), Yuval Peress, 2024-01-16 | `bmi160` | The table of ranges is in the wrong order for the search in it, which always ends at 2000. | sensor_attr_set, gyroscope, full scale of 250 degrees per second | `0x68`, register `0x43`, write 2 | `0x00` | `0x03` | commit message; BMI160 data sheet, GYR_RANGE |
| 241 | [`22fbd73fab`](https://github.com/zephyrproject-rtos/zephyr/commit/22fbd73fab83a6f4f012221d00d4d445b1c5096e), Fabio Baltieri, 2023-09-07 | `max17055` | The voltage has the wrong scale, and covers the recovery voltage in the same register. | driver start, empty at 3.0 V | `0x36`, register `0x3A`, byte 1 | `0xEA` | `0x96` | commit message; MAX17055 data sheet, VEmpty, 10 mV in bits 15:7 |
| 244 | [`7b6b1328a0`](https://github.com/zephyrproject-rtos/zephyr/commit/7b6b1328a0cb96fe313a5e2bfc57047471df236e), Ryan McClelland, 2023-08-25 | `bmi08x_gyro` | The position in the list of ranges is taken for the range itself. | driver start, full scale of 1000 degrees per second | `0x68`, register `0x0F` | `0x04` | `0x01` | commit message; BMI088 data sheet, GYRO_RANGE |
| 248 | [`ce674d9098`](https://github.com/zephyrproject-rtos/zephyr/commit/ce674d90985560c4cba0d3539f08d70b58233598), Mathieu Anquetin, 2023-08-04 | `lp5012` | The place in the devicetree is taken for the number of the output. The LED says another number. | led_set_brightness, first LED of the devicetree, 50 percent | `0x14`, register `0x07` | `0x7F` | `0x7F` in register `0x08` | commit message; LP5012 data sheet, LED1_BRIGHTNESS at 0x08 |
| 249 | [`71bd63d007`](https://github.com/zephyrproject-rtos/zephyr/commit/71bd63d0071b0c136fcf23624fc9969447e8bc89), Fabio Baltieri, 2023-07-21 | `bq274xx_energy` | The energy is the capacity times 3. It has to be times 3.7. | driver start, a battery of 1800 mAh | `0x55`, register `0x4C` | `0x15` | `0x1A` | commit message; BQ27421 technical reference, design energy |
| 258 | [`38e81e38f9`](https://github.com/zephyrproject-rtos/zephyr/commit/38e81e38f92d1d3b55a65fb0df7fd2a0be99ac22), Jackie Yang, 2023-05-16 | `lsm6dsl` | The bit for 125 degrees per second stays set when another range is chosen. | sensor_attr_set, gyroscope, full scale of 500 degrees per second, after 125 | `0x6A`, register `0x11`, write 3 | `0x46` | `0x44` | commit message; LSM6DSL data sheet, CTRL2_G, FS_125 |

### Group B, NuttX

The 88 commits were read to the end. They gave four bugs.

| No. | Fix, author, date | Name | What was wrong | What the test program does | Device and place | Wrong byte | Right byte | Source of the right byte |
|---|---|---|---|---|---|---|---|---|
| 2 | [`31c7fa0bc9`](https://github.com/apache/nuttx/commit/31c7fa0bc996230023acb8b9cc6f63b540b0d627), raiden00pl, 2026-11-26 | `nx_lis2mdl` | At its end, the self-test sets its bit once more instead of clearing it. | the self-test | `0x1E`, register `0x62`, write 4 | `0x02` | `0x00`, `0x01` is fine too | commit message; LIS2MDL data sheet, CFG_REG_C |
| 10 | [`db50f0445a`](https://github.com/apache/nuttx/commit/db50f0445ad281ed3b469961f530e80862a9a143), paolovolpi, 2026-01-30 | `nx_mcp23x17` | Reads and writes the register of the pins, not the one of the output latches. | IOEXP_WRITEPIN, pin 3, high | `0x20`, register `0x12` | `0x09` | `0x08` in register `0x14` | commit message; MCP23017 data sheet, OLATA at 0x14 |
| 13 | [`710bd199e5`](https://github.com/apache/nuttx/commit/710bd199e5430d3786da050b2f74ec146c96c261), Jukka Laitinen, 2025-08-26 | `nx_tca64xx` | The register of the output is written, not the one of the polarity. | IOEXP_SETOPTION, pin 5, inverted | `0x20`, register `0x02` | `0xFF` | `0x20` in register `0x04` | commit message; TCA6416A data sheet, polarity inversion at 0x04 |
| 62 | [`e155af891a`](https://github.com/apache/nuttx/commit/e155af891a88c97fd27a7ea94ebf77bd9699d6f5), Brennan Ashton, 2021-05-04 | `nx_mpu60x0` | Two missing brackets: the mask takes in the shift, and the range becomes 0. | mpu60x0_register | `0x68`, register `0x1B` | `0x00` | `0x10` | commit message; MPU-6000 register map, GYRO_CONFIG, FS_SEL in bits 4:3 |

### Group B, esp-idf-lib

The search stopped at the fifth bug, number 62.

| No. | Fix, author, date | Name | What was wrong | What the test program does | Device and place | Wrong byte | Right byte | Source of the right byte |
|---|---|---|---|---|---|---|---|---|
| 4 | [`0c2302f648`](https://github.com/UncleRus/esp-idf-lib/commit/0c2302f648bf04bb326edf241aba9f544d8c2e7f), UncleRus, 2024-06-21 | `esp_ads111x_queue` | The field starts at bit 0. The driver takes it to start at bit 1. | ads111x_set_comp_queue, after two conversions | `0x48`, register `0x01`, byte 1 | `0x83` | `0x81` | ADS1115 data sheet, configuration register, COMP_QUE in bits 1:0 |
| 11 | [`e17c1b4c97`](https://github.com/UncleRus/esp-idf-lib/commit/e17c1b4c97f438cf79d6583b45b4a4a22ea66c3e), UncleRus, 2024-02-04 | `esp_ads111x_start` | Bit 15 reads 1 when the device is idle, and is written back. That starts a conversion. | ads111x_set_gain, 4.096 V | `0x48`, register `0x01` | `0x83` | `0x03` | ADS1115 data sheet, configuration register, OS in bit 15 |
| 46 | [`0d33b08a2b`](https://github.com/UncleRus/esp-idf-lib/commit/0d33b08a2b6387242358e99332b51fdd1c0603d4), Axel Lin, 2022-09-15 | `esp_pca9557` | The direction is written to the register of the output. | pca9557_set_mode, pin 3, output | `0x18`, register `0x01` | `0x00` | `0xF7` in register `0x03` | PCA9557 data sheet, configuration at 0x03 |
| 58 | [`523b0c4085`](https://github.com/UncleRus/esp-idf-lib/commit/523b0c40851b9e1b4d2dc8c365d96994dcef8917), UncleRus, 2021-10-01 | `esp_pcf8563` | Day of the month and day of the week change places. | pcf8563_set_time, Tuesday the 13th | `0x51`, register `0x02`, byte 3 | `0x02` | `0x13` | PCF8563 data sheet, registers 0x05 and 0x06 |
| 62 | [`f4fb6e18c4`](https://github.com/UncleRus/esp-idf-lib/commit/f4fb6e18c4af6e4e621512ed04588da5e2c361f6), Ken Chen, 2021-07-11 | `esp_ccs811` | Temperature and humidity change places. | ccs811_set_environmental_data, 20 degrees and 60 percent | `0x5A`, register `0x05` | `0x5A` | `0x78` | the commit message links to another driver; CCS811 data sheet, ENV_DATA, humidity first |

How to read the place:

- "Byte 1" is the byte with index 1 after the register address in one message. Without it, the byte is the first one.
- "Write 2" is the second byte that is written to this place since the program started. An earlier one can have the same value and be right. So the place alone is not enough, and `bytes.json` has the number of the byte in each recording, counted among all data bytes on the bus.
- "In register" means that the value goes to the wrong place. In `pcal6534`, `adp5585` and `lp5012` the value itself is right.
- The ADS1119 has commands. Its "register" `0x40` is the command that writes the configuration.
- A wrong register address in front of a read has no place of this kind, because the first list names bytes that are written. Such bugs are left out below.

The wrong bytes were worked out by reading the old code.

**The data sheets were not opened for this page.** The right byte comes from the commit message, where it says what is right, and from the driver after the fix, with its own names and comments for the registers. The last column names the data sheet and the place where the value can be checked, from what the AI knows of the part. Nobody has checked it there yet. This matters most for `esp_ads111x_queue`, `esp_ads111x_start` and `esp_pcf8563`, whose commit messages say only which report they fix, and for `nx_mpu60x0`, whose message says only that a mask was bad.

One of the 24 fixes, `nx_lis2mdl`, carries an `Assisted-by` line in its commit message, which says that an AI helped its author.

## What was run before this page was committed

Only `bytes.py`. The goal was to take a bug off the list whose wrong byte never appears. It builds both programs, lets them run freely on the simulated board, and reads the recorded wires with sigrok. It looks at no call stack and at no line of a driver.

**24 of 24** send the wrong byte at the named write before the fix, and the right byte after it, and then the wrong one never again at that place. None was dropped by this check.

What changed while I was getting there:

- The first attempt said nothing about any bug. The chip sits between the processor and the device, and its program was not loaded.
- `bmi08x_gyro` did not start at first. Its driver sets bit 7 of the register address in a read, and my model of the device had no identity there. I changed the model.
- `lsm6dsl` starts in the range of 125 degrees per second by itself. I took the same setting out of the test program, and took its "write 3" from the recording.

One bug was dropped earlier, while I wrote its test program and before any run: number 3 of esp-idf-lib, `mpu6050`. In both versions the function that should write the register reads it, so the wrong byte never goes out. By the rule I read on after number 58, which gave number 62.

The devices are tables of 256 registers ([`devices.h`](devices.h)), not models of the parts. The LIS2MDL never says that it has new data, because a second fault, which the fix leaves in, ends the self-test otherwise. NuttX and esp-idf-lib do not run here. Their drivers run on a small layer of mine, over Zephyr's I2C driver. For these nine bugs the lowest lines of the call stack are mine and Zephyr's, and they never count.

## The input

For each bug, `rewind` gets the recording and the program before the fix, and the number of the wrong byte. Somebody has to know which byte is wrong. That is the starting point, and not a result.
It must not get the fix, the program after it, or this page.

The answer is one JSON file for each bug:

```
{"name": "NAME",
 "stack": [["drivers/x/x.c", 12], ...],         innermost first
 "chain": [["drivers/x/x.c", 12, "text"], ...], from the byte backwards
 "unknown": null, or the reason why the chain ends there}
```

`stack` is the whole call stack at the moment when the byte was sent. `chain` holds the steps that `rewind` prints, in its order. Each step is one line of one file.

## The scoring

Each line is compared with the fix by `score.py` of the first exam, unchanged: **Line**, **Function**, **Definition** or **Elsewhere**, with [the same meaning](../../real-bugs/list.md#the-scoring). A line "is in the fix" if it scores one of the first three. Only files of the driver count, by the same definition as there. Nobody types a result.

| Number | A bug counts if |
|---|---|
| **SENDER** | the innermost line of the driver in the call stack is in the fix |
| **STACK** | any line of the driver in the call stack is in the fix |
| **CHAIN** | any step of the chain is in the fix |
| **STRICT CHAIN** | any step of the chain scores Line or Definition. "The right function" is not enough |

STRICT is given for SENDER and STACK as well, so that the comparison is a fair one.

**A long chain must not win by being long:**

- Only the first 8 steps count. What comes after them is cut, and the number of cut chains is printed.
- A step outside of the driver counts as a step, and is never in the fix.
- The number of different lines and functions in a chain is printed next to the same numbers for the call stack.

**Two baselines:**

- **Not on the stack.** CHAIN again, with only those steps whose line is not a line of the call stack. A chain that repeats the call stack gets nothing here. A harder form takes only steps in functions that are not on the call stack at all.
- **"I do not know".** The number of bugs whose chain ends with a reason instead of an origin. A step before that end still counts, and the page must say for how many bugs this is so.

The sums are over all 24. A bug without an answer counts against every number. The two groups can be shown apart, but the 24 stay the number to quote. They are never added to the 18 or the 20 of the first exam.

What no number here shows: if a person would find the mistake faster with the chain. And a step in the right function can still be a wrong explanation, which is why the strict number exists.

## The control

The right byte after the fix has been checked by `bytes.py`. A chain has no control of this kind, because a right byte has an origin too.

## What I expect

From reading the fixes only. I have seen no call stack.

- **SENDER: 6 of 24.** `adp5585`, `rx8130ce`, `ds1307`, `bq274xx_energy`, `esp_pca9557`, `esp_pcf8563`. The others send through a small function.
- **STACK: 16 of 24.** All but `adxl345`, `pcal6534`, `ads1119`, `bmi160`, `bmi08x_gyro`, `lp5012`, `nx_tca64xx` and `nx_mpu60x0`. In these eight the mistake is in a table, a macro, a constant or a function that had returned before the byte was sent.
- I make no guess for CHAIN, because I do not know the tool.

## How the tool is asked

This part was added by another session, the one that made the tool. It had not run any of these programs, and the one that made the list had not seen the tool. Both parts were pushed before the run.

[`run.py`](run.py) starts the debugger for each bug. The chip holds the wire at the wrong byte, whose number is in `bytes.json`. GDB gives the call stack there. Then the chain comes from one command, with what somebody knows who has the data sheet:

- `monitor author RIGHT`, if the right byte belongs to the same place.
- `monitor author register RIGHT`, if the fix sends the byte to another register (`instead` in `bugs.toml`: `pcal6534`, `adp5585`, `lp5012`, `nx_mcp23x17`, `nx_tca64xx`, `esp_pca9557`). Then the question is where the register number came from.

The second run uses the same ELF file as the board, built with the options of the first exam. There is no build without optimization here.

The complete run is done once. If a session breaks for a cause outside of the tool, such as a port that is in use, that bug runs again and the page says so.

**Prediction for the chain**, from the 20 old bugs, with which I made the tool (so they are no result): CHAIN 20 of 24, STRICT CHAIN 17 of 24. CHAIN with only steps that are not on the call stack: 15 of 24. "I do not know": at most 2.

## Looked at twice and left out

Bugs that point 7 takes out are not named here.

**Zephyr**

| No. | Fix | Driver | Why not |
|---|---|---|---|
| 122 | `f4522490b9` | pca_series | A byte is missing, and no wrong one is sent. Point 5 |
| 123 | `2cce5ed488` | aw9523b | The right behaviour is no message. Point 6 |
| 130 | `c85922f97c` | tmp1075 | A message is missing. Point 5 |
| 131, 166, 191, 201, 202, 204, 206, 207, 211, 212, 234, 235 | `e93bf00d5d`, `9a8ecf0c0c`, `b7ffb3d59d`, `a47b88c09b`, `c6f8d37056`, `8bc00e1420`, `cf20aa050d`, `2eaec8b779`, `cd7119d292`, `50ad2e05dc`, `3c2a896796`, `88d91fb82f` | lis2du12, lsm6dsv16x, iis2iclx, lis2dux12, ism330dhcx | The bus calls are in a library from another repository. Point 4 |
| 178 | `262008a4a4` | icm42670 | The same, with a library of another maker. Point 4 |
| 135 | `32789e550d` | paj7620 | The right behaviour is an error message. Point 6 |
| 141 | `c9be1972b2` | pca_series | For pins up to 15, the wrong mask only clears bits that are 0 anyway. Above, the fault of number 8 of the first list still spoils the same bytes. Points 5 and 6 |
| 142 | `c7e1f0b3da` | bmm350 | The accepted values give the same byte before and after. Point 5 |
| 147, 233 | `7726b70033`, `ed610400bc` | adp5585, mcp9600 | The wrong byte is a register address in front of a read. It has no place on this list |
| 148 | `41950cab0f` | adp5585 | The driver refused the pins. Point 5 |
| 153 | `a8eace10b3` | bme280 | Both bytes are right, and their order is wrong. There is no wrong byte to name |
| 168 | `0d4f8feb6f` | ite_it8801 | The right behaviour is no write. Point 6 |
| 170 | `746ea32edc` | bme680 | The same byte before and after. Point 5 |
| 179, 189 | `e9a5b48b6c`, `db43d2c4c1` | pca_series, is31fl3194 | A variable without a value. There is no byte that goes out each time. Point 5 |
| 182 | `075cb211e5` | dacx3608 | The right behaviour is an error message. Point 6 |
| 213 | `71c4526ab3` | bmm150 | The setting could not be reached before the fix. Point 5 |
| 215 | `4fe32e1f4a` | rv3028 | The driver refused a right call. Point 5 |
| 226 | `5254c153b9` | tmag5273 | Only a time changes. Point 5 |
| 259 | `edfc08879d` | lsm6dsl | The driver refused the range. Point 5 |
| 266 | `1a5676d338` | cy8c95xx | The address of the device was wrong, not a byte after it |
| 267 | `0934f705eb` | sht3xd | Commands of two bytes. Point 3 |
| 268 | `3f0487b725` | ads1119 | Only a reading. Point 5 |

The rest from 122 on change how a reading is converted, a build, a lock, a wait, or what the caller gets back.

**NuttX**

| No. | Fix | Driver | Why not |
|---|---|---|---|
| 1, 19, 21 | `8a91f01408`, `8de9dd9515`, `11e3b8167c` | tca64xx, lsm6dso32, mcp23x08 | The driver did not build or did not read at all. Point 5 |
| 11 | `21c19b7824` | mcp47x6 | No register address. Point 3 |
| 27 | `a34007b81f` | bmi270 | The right behaviour is no message. Point 6 |
| 30, 75 | `8bf6b17cc0`, `dbfad69248` | bmi270, tca64xx | Only register addresses in front of reads. They have no place on this list |
| 47 | `474bcedbd4` | mpu60x0 | The fixed settings give the same byte before and after. Point 5 |
| 50 | `1ce93a7d9a` | bmi160 | Only the ends of messages change. Point 5 |
| 81, 87 | `e1da80af5b`, `522d891759` | as5048b, ms58xx | The frequency of the bus, and a missing wait. Point 5 |

**esp-idf-lib**

| No. | Fix | Driver | Why not |
|---|---|---|---|
| 3 | `62e643ecad` | mpu6050 | The bytes never leave, see above. Point 5 |
| 5, 19, 25, 50 | `d015d3fe3e`, `b6b0e44e42`, `8be9fdd4ec`, `b889848792` | scd4x, sfa3x, si7021, sht3x | Commands without a register address of one byte, or no wrong byte. Points 3 and 5 |
| 15, 16, 23, 35, 48 | `7376716e64`, `d0d956f381`, `985c4e843c`, `8850600eaa`, `f0a187f778` | ina219, ds3231, mpu6050, dps310, ads111x | Only readings. Point 5 |
| 42 | `b365e64b73` | icm42670 | A reading and a lock. Point 5 |
| 43 | `d9373cbcd2` | icm42670 | A variable without a value. There is no byte that goes out each time. Point 5 |
| 18, 55 | `7861014440`, `fa360d52de` | lsm303, hts221 | Names, and the arguments of functions. Point 5 |
| 51 | `ccdacdddf9` | mcp960x | The driver refused an address. Point 5 |
| 59, 60, 61 | `2ad81b97a3`, `a1f4c046cf`, `7ec130bfc1` | si7021, pca9557 | A wait, a new device, and comments. Point 5 |

## Run it

```
demos/author/exam/build.sh                  both programs of each bug, and the board
python3 demos/author/exam/bytes.py --check  the bytes, about two minutes
python3 demos/author/exam/score.py --test   the scoring, on a small example
python3 demos/author/exam/score.py ANSWERS  the numbers, from a folder with one JSON for each bug
```

It needs a RISC-V compiler, Verilator and sigrok's decoders, as the first exam does. The drivers are fetched from the public repositories and checked against [`files.lock`](files.lock).
