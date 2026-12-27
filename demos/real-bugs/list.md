# The list: 20 driver bugs that Zephyr had already fixed

This page was written and pushed before any of these drivers was run. The branch
[`real-bugs-first`](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/tree/real-bugs-first) holds that commit and stays as it is.
It fixes three things: which bugs, which byte is wrong and which is right, and how a result is scored.

The data of this page is in [`bugs.toml`](bugs.toml). The scoring is [`score.py`](score.py).

## The rule

A bug is on the list if all of this is true. Commits are taken newest first.

1. The commit is in the public `main` of [Zephyr](https://github.com/zephyrproject-rtos/zephyr), up to [`475e3623`](https://github.com/zephyrproject-rtos/zephyr/commit/475e36234317f55d8366e2942d2480e5bebf1ac1) of 2026-12-27 and from 2023 on. It has "fix" in the subject.
2. It changes one `.c` file, in `drivers/` under `sensor`, `rtc`, `eeprom`, `gpio`, `led`, `fuel_gauge`, `adc` or `dac`, by at most 40 lines. Headers, bindings and tests may change with it.
3. The driver talks I2C to a device with register addresses of one byte. The breakpoint program of the chip supports that kind.
4. The driver makes the bus call itself. A driver that goes through a library from another repository is out, because the innermost line of the driver would not be in Zephyr.
5. Before the fix, **a wrong byte goes over the bus**: a wrong register address, value or order, or a missing mask. A caller can reach it through the public interface, with settings that the driver accepts.
6. There is a right byte, and the commit message or the data sheet says which. A bug whose right behaviour is an error message, or no message at all, is out.
7. It is not a memory-safety bug.

[`candidates.py`](candidates.py) applies points 1 and 2 and looks for "i2c" in the file. It finds 268 commits. Their numbers are the ones in the first column. An AI (Claude Code) read them from number 1 on, and stopped at number 121 with 20 bugs. The other points are a judgement made by reading. Whoever runs the script gets the same 268 and can check it.

## The bugs

| No. | Fix, author, date | Name | What was wrong | What the test program does | Device and place | Wrong byte | Right byte | Source of the right byte |
|---|---|---|---|---|---|---|---|---|
| 1 | [`0d103eaed4`](https://github.com/zephyrproject-rtos/zephyr/commit/0d103eaed4574fcb07f5205dceb63edf41ad96bb), Kenyon Key, 2026-12-23 | `mcp9600` | The thermocouple type is shifted by 5 bits instead of 4. | sensor_attr_set, thermocouple type J | `0x60`, register `0x05` | `0x20` | `0x10` | commit message; MCP9600 data sheet, register 0x05, type in bits 6:4 |
| 8 | [`06eca95404`](https://github.com/zephyrproject-rtos/zephyr/commit/06eca95404a7254c5d3f5be25339a27168dd868f), Ryan Erickson, 2026-11-27 | `pcal6524` | Two bits per pin, shifted in 32 bits: pin 16 needs bit 32. C leaves that undefined, and this processor shifts by 0. | gpio_pin_interrupt_configure, pin 16, rising edge | `0x22`, register `0x60` | `0x01` | `0x00` | commit message; PCAL6524 data sheet, interrupt edge registers |
| 10 | [`8d271e9e27`](https://github.com/zephyrproject-rtos/zephyr/commit/8d271e9e27cf4f711ed659645de63656441eb2c5), Benjamin Cabé, 2026-11-26 | `max30210` | The fraction of a degree is lost in the conversion. | sensor_attr_set, fast increase threshold of 0.5 degrees | `0x40`, register `0x26` | `0x00` | `0x64` | commit message; MAX30210 data sheet, 0.005 degrees per step |
| 16 | [`cf1d22070c`](https://github.com/zephyrproject-rtos/zephyr/commit/cf1d22070c555246849d1bdfa5159340d5fae4dd), Avi Levi, 2026-11-16 | `adxl367` | The threshold is converted with the wrong scale. | sensor_attr_set, upper threshold of 1 g | `0x1D`, register `0x20` | `0x00` | `0x3E` | commit message; ADXL367 data sheet, 0.25 mg per step at 2 g |
| 22 | [`a5f3598441`](https://github.com/zephyrproject-rtos/zephyr/commit/a5f35984410a9970354d77740bfe264dee323eda), Benjamin Cabé, 2026-11-05 | `2smpb_02e` | 0x101 was written where binary 101 was meant. | sensor_sample_fetch | `0x70`, register `0xF4` | `0x25` | `0xB5` | commit message; 2SMPB-02E data sheet, CTRL_MEAS |
| 23 | [`863b9b035c`](https://github.com/zephyrproject-rtos/zephyr/commit/863b9b035cd1d7f08adfbb2946a311e61a3f9f8b), Benjamin Cabé, 2026-10-28 | `mmc56x3` | The new bits are ORed into the old ones and never cleared. | sensor_attr_set, bandwidth bit 0 to 0 after it was 1 | `0x30`, register `0x1C` | `0x01` | `0x00` | commit message |
| 30 | [`cfa54f59e4`](https://github.com/zephyrproject-rtos/zephyr/commit/cfa54f59e4a266adebc928327078294aae1ae4cd), Benjamin Cabé, 2026-10-01 | `bmi270` | The threshold is scaled with the wrong full scale. | sensor_trigger_set, motion, with a slope threshold of 0.2 g | `0x68`, register `0x3E` | `0xCC` | `0x99` | commit message; BMI270 data sheet, any-motion threshold |
| 33 | [`5d38922a5c`](https://github.com/zephyrproject-rtos/zephyr/commit/5d38922a5ccc12f02e5f4d123cf79101da5fc60e), Benjamin Cabé, 2026-09-28 | `bma4xx` | The bandwidth parameter is shifted twice. | sensor_attr_set, bandwidth parameter 3 at 100 Hz | `0x18`, register `0x40` | `0x08` | `0x38`, 0x80 is fine too | commit message; BMA4xx data sheet, ACC_CONF |
| 36 | [`4deb62cf19`](https://github.com/zephyrproject-rtos/zephyr/commit/4deb62cf196a54a4467ea59932946a56c2ea2978), Benjamin Cabé, 2026-09-18 | `lsm9ds0_mfd` | The rate is off by one step in the table of rates. | sensor_attr_set, magnetometer at 50 Hz | `0x1D`, register `0x24` | `0x14` | `0x10` | commit message; LSM9DS0 data sheet, CTRL_REG5_XM |
| 38 | [`1048d9d9fe`](https://github.com/zephyrproject-rtos/zephyr/commit/1048d9d9fefafbf389d4f610c4469b1b8d23576d), Benjamin Cabé, 2026-09-15 | `pac194x` | The fields for the bus and the sense voltage are swapped. | init, channel 1 with a bipolar bus voltage and a unipolar sense voltage | `0x10`, register `0x1D` | `0x40` | `0x00` | commit message; PAC194x data sheet, NEG_PWR_FSR |
| 42 | [`cc1effbeee`](https://github.com/zephyrproject-rtos/zephyr/commit/cc1effbeee5dc1d327bb01da1f3f46b227fa7adc), Benjamin Cabé, 2026-09-08 | `icm40627` | The codes of the full scales are off by one step. | sensor_attr_set, accelerometer full scale of 8 g | `0x68`, register `0x50` | `0x06` | `0x26` | commit message; ICM-40627 data sheet, ACCEL_CONFIG0 |
| 53 | [`4ecf2a9f83`](https://github.com/zephyrproject-rtos/zephyr/commit/4ecf2a9f837c423b6dc22eb56d2f2d659693ce52), Christoph Baechler, 2026-09-04 | `pcal9539` | The interrupt mask is inverted, so the wanted pin is the one that is masked. | gpio_pin_interrupt_configure, pin 3, both edges | `0x74`, register `0x4A` | `0x08` | `0xF7` | commit message; PCAL9539A data sheet, section 6.2.10 |
| 72 | [`7bdd9031b4`](https://github.com/zephyrproject-rtos/zephyr/commit/7bdd9031b40fab4b8c8c77204b9fb8c016fabc8e), Benjamin Cabé, 2026-08-19 | `lp5562` | Off is sent as full brightness. | led_off on the red LED after led_on | `0x30`, register `0x04` | `0xFF` | `0x00` | commit message; LP5562 data sheet, R_PWM |
| 74 | [`75f9205fcb`](https://github.com/zephyrproject-rtos/zephyr/commit/75f9205fcbaf3d07aaeaab3a5e936e9b05f5a1ec), Stefan Prisacariu, 2026-08-09 | `tmag5273` | The default angle setting lands in the field of the magnetic range. | init, no angle, low magnetic range | `0x35`, register `0x03` | `0x02` | `0x00` | commit message; TMAG5273 data sheet, SENSOR_CONFIG_2 |
| 77 | [`afcddd0864`](https://github.com/zephyrproject-rtos/zephyr/commit/afcddd0864e62586b8e1ddc9f825c21936820fb2), Holt Sun, 2026-08-05 | `rv8263` | Bit 7 of a signed offset lands in the mode bit. | rtc_set_calibration, -43400 parts per billion | `0x51`, register `0x02` | `0xF6` | `0x76` | commit message; RV-8263-C8 data sheet, Offset register |
| 79 | [`e41dcbe532`](https://github.com/zephyrproject-rtos/zephyr/commit/e41dcbe53294a988b82da427b220b8aa93ffa766), Holt Sun, 2026-08-03 | `pcf8523` | Bit 7 of a signed offset lands in the mode bit. | rtc_set_calibration, 43400 parts per billion | `0x68`, register `0x0E` | `0xF6` | `0x76` | commit message; PCF8523 data sheet, Offset register |
| 89 | [`adf539509a`](https://github.com/zephyrproject-rtos/zephyr/commit/adf539509a831764a6cd4259c6c72b7e4f1e5655), Benjamin Cabé, 2026-07-24 | `lsm9ds0_gyro` | The rate is shifted to the place of the bandwidth. | sensor_attr_set, gyroscope at 760 Hz | `0x6B`, register `0x20` | `0x0F` | `0xCF` | commit message; LSM9DS0 data sheet, CTRL_REG1_G |
| 95 | [`0f2e48108e`](https://github.com/zephyrproject-rtos/zephyr/commit/0f2e48108e37680d78ab38edd93cd699f47fd006), Benjamin Cabé, 2026-07-22 | `tsl2540` | The second gain register gets the value of the first. | sensor_attr_set, gain 128 | `0x39`, register `0x9F` | `0x03` | `0x14` | commit message; the driver's own table of register values |
| 106 | [`59b753094a`](https://github.com/zephyrproject-rtos/zephyr/commit/59b753094a8b47f9703ff19bb7d5fc922a489df7), Anuj Paudel, 2026-02-20 | `pcf8563` | The years since 1900 are sent where two decimal digits belong. | rtc_set_time, a day in 2026 | `0x51`, register `0x02`, byte 6 | `0xC6` | `0x26` | commit message; PCF8563 data sheet, table 17 |
| 121 | [`1c2d7f48ee`](https://github.com/zephyrproject-rtos/zephyr/commit/1c2d7f48eeed562b6ec8662c654619ce2967afd6), Marcelo Cunha, 2025-11-03 | `bq274xx` | The design energy is worked out with 3.7 V instead of the voltage of the battery. | init, battery of 1800 mAh and 3800 mV | `0x55`, register `0x40`, byte 13 | `0x04` | `0xB8` | commit message; 1800 mAh x 3.8 V = 6840 mWh = 0x1AB8 |

Register and byte: "register `0x40`, byte 13" means the byte with index 13 after the register address in one message.
The wrong byte in the table was worked out by reading the old code. A run may show another one. That would be reported.
Number 8 depends on the processor: C does not say what a shift by 32 bits does. A RISC-V processor shifts by 0.
The commit message of number 106 names `0x7E` as the wrong byte. The function `bin2bcd` gives `0xC6` for 126.

## The breakpoint

Each breakpoint is written from the table above and not from the fix:
*stop when this register gets a byte other than the right one.* For most bugs it is set when the program reaches the call in the table. For numbers 22, 38, 74 and 121 it is set from reset.

It needs somebody who knows which byte is wrong. That is the starting point, and not a result.

## The scoring

The **named statement** is the innermost line of the call stack that is in the driver, that is in the driver's own folder. Where many drivers share one folder (`rtc`, `gpio`, `led`), it is the driver's own file. `score.py` compares it with the lines that the fix changed. Nobody types a result.

| Result | Means |
|---|---|
| **Line** | The fix changes the very statement that the call stack names |
| **Function** | The fix changes the function that the call stack names, at another line |
| **Definition** | The fix changes a macro or a table that the named statement uses |
| **Elsewhere** | The fix is somewhere else |
| **Not run** | With the reason: a missing part of the kernel, too large for the memory, or anything else |

Details that `score.py` follows:

- A statement ends at `;`, `{` or `}` outside of parentheses.
- Lines are counted in the file before the fix. Where a fix only adds lines, the place between two old lines counts as changed.
- "Uses" goes through macros that use other macros. It does not go through variables.
- The first result that fits, from the top, is the score.

**The number that counts** is how many bugs score Line, Function or Definition.

**A second number**, fixed here as well: the same comparison for each line of the driver in the call stack, not only the innermost one. It gives the best result and how many calls up it was. The reason: many drivers send everything through one small function that writes a register. The innermost line is then in that function, and the score is Elsewhere even if the next line of the call stack is the wrong one. Both numbers will be on the page, and the strict one comes first.

## The control

The same program runs with the driver after the fix. The breakpoint must not stop, and the right byte must be on the wire.

## Looked at twice and left out

| No. | Fix | Driver | Why not |
|---|---|---|---|
| 13 | `d378e7eecf` | bmi08x | The driver refused the rates that the device has, and there is no right byte for the ones it accepted. Point 6 |
| 26 | `accc932f26` | tmag5273 | The wrong variable is never sent. Point 5 |
| 32 | `3192189c11` | dacx0501 | A new setting and a check of the status. No accepted setting sent a wrong byte. Point 5 |
| 44, 46, 47, 56, 57 | `aa6b64cfa3`, `37ae749c70`, `6841c49535`, `156fbcdc49`, `0430be12f4` | icp201xx, icm566xx, lsm6dso16is | The bus calls are in a library from another repository. Point 4 |
| 67 | `853acb1c1e` | tsl2591 | The right behaviour is an error message. Point 6 |
| 68 | `9da6555515` | adxl367 | The driver never asks for more than 128 samples, and the change matters from 256 on. Point 5 |
| 86 | `3c131d740a` | bmp581 | The accepted values give the same byte before and after. Point 5 |
| 4, 90, 91 | `41e5ef1335`, `e03e40aec4`, `e547b8d8dd` | pcf857x, max32664c, ads1112 | No register address of one byte. Point 3 |
| 96 | `456baea0d3` | si7210 | The wrong addresses are defined, and no code uses them. Point 5 |
| 20 | `ba9e1c17b4` | tmp11x | A missing wait and no wrong byte. Point 5 |
| 97 | `f62e280b20` | adt7420 | The change to the threshold gives the same byte apart from rounding. The real change is to the reading. Point 5 |
| 101 | `e0f7d6ee6b` | adt7420 | Only the answer to the caller was wrong. Point 5 |
| 102 | `218484b36b` | pca_series | The right behaviour is an error message. Point 6 |
| 103 | `c6fa8294dd` | tsl2540 | The byte is wrong on big-endian processors only. Ours is little-endian. Point 5 |
| 107 | `bf8749007b` | hdc302x | Commands of two bytes. Point 3 |
| 116 | `049d368524` | bmm350 | The bytes are right, split into two messages. Point 5 |
| 117 | `6fbff921c7` | pca9533 | It goes wrong up to 3 ms, and the driver refuses less than 7 ms. Point 5 |

The rest up to 121 change how a reading is converted, a build, an emulator, SPI, a lock, or a wait.

Six fixes were known here before the list was made. Four of them are on it: `e41dcbe532`, `afcddd0864`, `0d103eaed4` and `1048d9d9fe`. The fifth, `d378e7eecf`, is number 13 above. The sixth, `ed610400bc`, is number 233 and was not reached.

Eleven of the 20 fixes carry an `Assisted-by` line in their commit message, which says that an AI helped their authors.
