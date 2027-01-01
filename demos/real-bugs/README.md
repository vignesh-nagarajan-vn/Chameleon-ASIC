# Real Driver Bugs, From Byte to Code

I took 20 bugs that Zephyr had already fixed, from its public history, by a rule that was written down first. 18 of them sent a wrong byte over I2C. **The chip stopped at the wrong byte in all 18, and in 14 the repaired code was in the call stack it showed.** In 6 of these it was in the function that sent the byte, which is the strict score.

**Why these are two numbers.** A driver is like a post office. Most of its bytes leave through one small function, so the innermost line is often the post office. The code that wrote the letter is one to four calls further up, mostly one. So the stack is the answer, not only its last line. [`lp5562`](#one-of-them-in-full) shows it best: one line of the stack sends the byte, and the next one up is the bug.

The results on this page are simulation: the chip, the microcontroller, and the devices on the bus. **The 20 bugs then ran on [an FPGA board](../../fpga/debugger/README.md#results),** and each one ended the same way, so it was 14 and 6 again. There, too, the devices were models, and they and the microcontroller were in the same FPGA as the chip.

```bash
bash demos/real-bugs/run.sh             # all of them, judged
bash demos/real-bugs/run.sh pcf8563     # one, by name
```

`run.sh` names what it needs, and fetches the drivers at fixed commits. One bug takes about 3 minutes, three run at once.

## Why

The main demo, [from a byte on a wire to a line of C](../wire-to-code/README.md), debugs a program that we wrote, with a bug that we put in. These bugs were made by other people, in drivers that others wrote, and others repaired them. The repair says which code was wrong. So the answer key is not ours either.

Zephyr is an operating system for microcontrollers. Its history is public. Each driver here is **the file as it was one commit before its fix**, unchanged.

**The list came first.** The rule, the 20 bugs, the wrong byte, the right byte and the scoring were [written down](list.md) and pushed as the branch [`real-bugs-first`](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/tree/real-bugs-first) before any of the drivers was run. The rule takes the fixes newest first. No bug was swapped afterwards, and the workflow checks that the list and the scoring are still those of that branch.

## What Happens in a Run

1. A small program calls the driver through its public interface, the way the commit message describes. It runs on a RISC-V microcontroller, and Zephyr's own I2C driver makes the bus.
2. Chameleon sits in the middle of the I2C bus and on the JTAG port of the processor. GDB gets one breakpoint, from the list and not from the fix: *stop when this register gets a byte other than the right one*.
3. The chip holds the clock line at that byte, and halts the processor. `backtrace` shows who is sending it.
4. [`score.py`](score.py) compares the innermost line of the driver with the lines that the fix changed. Nobody types a result.
5. sigrok reads the recorded wires, and has to find the same byte at the same place.
6. **The control:** the same program and the same breakpoint, with the driver after the fix. GDB must not stop, and sigrok must read the right byte.

## The Result

**Line**: the fix changes the very statement. **Function**: another line of the same function. **Definition**: a macro or a table that the statement uses. **Elsewhere**: something else, which is a miss. Line numbers are those of the file before the fix.

<!-- table zephyr: judge.py --write -->
| Driver and fix | Wrong byte | Right byte | Chameleon named | The fix changed | Score | Best line in the call stack |
|---|---|---|---|---|---|---|
| [`mcp9600`](https://github.com/zephyrproject-rtos/zephyr/commit/0d103eaed4574fcb07f5205dceb63edf41ad96bb) | `0x20` | `0x10` | `mcp9600_reg_write`, mcp9600.c:83 | mcp9600.c: 48 | **Elsewhere** | none |
| [`pcal6524`](https://github.com/zephyrproject-rtos/zephyr/commit/06eca95404a7254c5d3f5be25339a27168dd868f) | `0x01` | `0x00` | `gpio_pca_series_reg_write`, gpio_pca_series.c:397 | gpio_pca_series.c: 1599, 1602, 1605 | **Elsewhere** | **Function**, 1 call up: `gpio_pca_series_pin_interrupt_configure_extended`, line 1612 |
| [`max30210`](https://github.com/zephyrproject-rtos/zephyr/commit/8d271e9e27cf4f711ed659645de63656441eb2c5) | `0x00` | `0x64` | `max30210_reg_write`, max30210.c:49 | max30210.c: 333-334, 337-341, 381-382, 385-389, new lines after 331 | **Elsewhere** | **Function**, 1 call up: `max30210_attr_set_temp_inc_fast_thresh`, line 343 |
| [`adxl367`](https://github.com/zephyrproject-rtos/zephyr/commit/cf1d22070c555246849d1bdfa5159340d5fae4dd) | `0x00` | `0x3E` | `adxl367_bus_access`, adxl367_i2c.c:33 | adxl367.c: 806-808, new lines after 800, 803 | **Elsewhere** | **Function**, 4 calls up: `adxl367_attr_set_thresh`, line 825 |
| [`2smpb_02e`](https://github.com/zephyrproject-rtos/zephyr/commit/a5f35984410a9970354d77740bfe264dee323eda) | `0x25` | `0xB5` | `o2smpb_02e_sample_fetch`, 2smpb_02e.c:134 | 2smpb_02e.c: 133, 135 | **Line** | the same |
| [`mmc56x3`](https://github.com/zephyrproject-rtos/zephyr/commit/863b9b035cd1d7f08adfbb2946a311e61a3f9f8b) | `0x01` | `0x00` | `mmc56x3_reg_write_i2c`, mmc56x3_i2c.c:24 | mmc56x3.c: 141-147 | **Elsewhere** | **Line**, 2 calls up: `mmc56x3_chip_set_decimation_filter`, line 147 |
| [`bmi270`](https://github.com/zephyrproject-rtos/zephyr/commit/cfa54f59e4a266adebc928327078294aae1ae4cd) | `0xCC` | `0x99` | `bmi270_reg_write_i2c`, bmi270_i2c.c:44 | bmi270.c: 635-636; bmi270.h: 114-115 | **Elsewhere** | none |
| [`bma4xx`](https://github.com/zephyrproject-rtos/zephyr/commit/5d38922a5ccc12f02e5f4d123cf79101da5fc60e) | `0x08` | `0x38` | `bma4xx_i2c_write_reg`, bma4xx_i2c.c:69 | bma4xx.c: 193 | **Elsewhere** | none |
| [`lsm9ds0_mfd`](https://github.com/zephyrproject-rtos/zephyr/commit/4deb62cf196a54a4467ea59932946a56c2ea2978) | `0x14` | `0x10` | `lsm9ds0_mfd_magn_set_odr_raw`, lsm9ds0_mfd.c:134 | lsm9ds0_mfd.c: 143-144 | **Elsewhere** | none |
| [`pac194x`](https://github.com/zephyrproject-rtos/zephyr/commit/1048d9d9fefafbf389d4f610c4469b1b8d23576d) | `0x40` | `0x00` | `pac194x_configure_channels`, pac194x.c:855 | pac194x.c: 827, 839 | **Function** | the same |
| [`icm40627`](https://github.com/zephyrproject-rtos/zephyr/commit/cc1effbeee5dc1d327bb01da1f3f46b227fa7adc) | `0x06` | `0x26` | | | **Not run** | The driver sends nothing, so there is no byte to stop at ([why](#the-misses)) |
| [`pcal9539`](https://github.com/zephyrproject-rtos/zephyr/commit/4ecf2a9f837c423b6dc22eb56d2f2d659693ce52) | `0x08` | `0xF7` | `gpio_pca_series_reg_write`, gpio_pca_series.c:396 | gpio_pca_series.c: 1447-1448 | **Elsewhere** | **Function**, 1 call up: `gpio_pca_series_pin_interrupt_configure_standard`, line 1482 |
| [`lp5562`](https://github.com/zephyrproject-rtos/zephyr/commit/7bdd9031b40fab4b8c8c77204b9fb8c016fabc8e) | `0xFF` | `0x00` | `lp5562_led_set_brightness`, lp5562.c:855 | lp5562.c: 794-795, 885 | **Elsewhere** | **Line**, 1 call up: `lp5562_led_off`, line 885 |
| [`tmag5273`](https://github.com/zephyrproject-rtos/zephyr/commit/75f9205fcbaf3d07aaeaab3a5e936e9b05f5a1ec) | `0x02` | `0x00` | `tmag5273_init_sensor_settings`, tmag5273.c:1091 | tmag5273.c: 1081 | **Function** | the same |
| [`rv8263`](https://github.com/zephyrproject-rtos/zephyr/commit/afcddd0864e62586b8e1ddc9f825c21936820fb2) | `0xF6` | `0x76` | `rv8263c8_calibration_set`, rtc_rv8263.c:642 | rtc_rv8263.c: 597, 609, 615, 620, 622, 625, 628, 632, 637, new lines after 58, 602 | **Function** | the same |
| [`pcf8523`](https://github.com/zephyrproject-rtos/zephyr/commit/e41dcbe53294a988b82da427b220b8aa93ffa766) | `0xF6` | `0x76` | `pcf8523_write_regs`, rtc_pcf8523.c:178 | rtc_pcf8523.c: 721, 728 | **Elsewhere** | **Function**, 2 calls up: `pcf8523_set_calibration`, line 736 |
| [`lsm9ds0_gyro`](https://github.com/zephyrproject-rtos/zephyr/commit/adf539509a831764a6cd4259c6c72b7e4f1e5655) | `0x0F` | `0xCF` | | | **Not run** | The driver sends nothing, so there is no byte to stop at ([why](#the-misses)) |
| [`tsl2540`](https://github.com/zephyrproject-rtos/zephyr/commit/0f2e48108e37680d78ab38edd93cd699f47fd006) | `0x03` | `0x14` | `tsl2540_attr_set_gain`, tsl2540.c:141 | tsl2540.c: 133, 141, new lines after 107, 112, 116, 120, 124, 128 | **Line** | the same |
| [`pcf8563`](https://github.com/zephyrproject-rtos/zephyr/commit/59b753094a8b47f9703ff19bb7d5fc922a489df7) | `0xC6` | `0x26` | `pcf8563_set_time`, rtc_pcf8563.c:142 | rtc_pcf8563.c: 139, new lines after 192 | **Function** | the same |
| [`bq274xx`](https://github.com/zephyrproject-rtos/zephyr/commit/1c2d7f48eeed562b6ec8662c654619ce2967afd6) | `0x04` | `0xB8` | `bq274xx_write_block`, bq274xx.c:182 | bq274xx.c: 421 | **Elsewhere** | **Function**, 1 call up: `bq274xx_gauge_configure`, line 468 |

20 bugs on the list, 18 with a wrong byte on the bus. The innermost line of the driver is in the code that the fix changed in **6 of 18**. Some line of the call stack is in **14 of 18**. There, the nearest changed line is 0 to 47 lines away, and 5 or less in half of them. The functions have 13 to 119 lines.
<!-- end of table -->

## One of Them in Full

`lp5562` is a driver for a chip with four LEDs. A program switches the red one off, and it goes to full brightness. The register of its brightness has to get `0x00`. This is all of the session after `load`, as [`run.py`](run.py) types it. `$written()` is a small function in [`stop.py`](stop.py). It is true while a byte is written, and not while it is read.

```text
(gdb) tbreak call
Temporary breakpoint 1 at 0xa7c: file demos/real-bugs/cases/lp5562.c, line 8.
(gdb) continue
Temporary breakpoint 1, call () at demos/real-bugs/cases/lp5562.c:8
8	int call(void) { return led_off(&driver, RED); }
(gdb) awatch *(unsigned char *) 0xc0300400 if *(unsigned char *) 0xc0300400 != 0x00 && $written()
Hardware access (read/write) watchpoint 2: *(unsigned char *) 0xc0300400
(gdb) tbreak finished
Temporary breakpoint 3 at 0xb76: file demos/wrong-bytes/target.c, line 82.
(gdb) continue
Hardware access (read/write) watchpoint 2: *(unsigned char *) 0xc0300400
Value = 255 '\377'
0x00000c14 in i2c_set_scl (context=context@entry=0x119c <bitbang>, state=state@entry=1) at drivers/i2c/i2c_bitbang.c:86
86			WAIT_FOR(context->io->get_scl(context->io_context) != 0,
(gdb) backtrace
#0  0x00000c14 in i2c_set_scl (context=context@entry=0x119c <bitbang>, state=state@entry=1) at drivers/i2c/i2c_bitbang.c:86
#1  0x00000cb4 in i2c_read_bit (context=context@entry=0x119c <bitbang>) at drivers/i2c/i2c_bitbang.c:171
#2  0x00000d46 in i2c_write_byte (context=context@entry=0x119c <bitbang>, byte=255 '\377') at drivers/i2c/i2c_bitbang.c:190
#3  0x00000e8c in i2c_bitbang_transfer (context=0x119c <bitbang>, msgs=0xff14, num_msgs=1 '\001', target_address=48) at drivers/i2c/i2c_bitbang.c:263
#4  0x00000b34 in transfer (dev=<optimized out>, msgs=<optimized out>, num=<optimized out>, address=<optimized out>) at demos/wrong-bytes/target.c:32
#5  0x00000058 in z_impl_i2c_transfer ()
#6  0x00000068 in i2c_transfer (dev=<optimized out>, msgs=msgs@entry=0xff14, num_msgs=num_msgs@entry=1 '\001', addr=<optimized out>) at generated/zephyr/syscalls/i2c.h:36
#7  0x000000d6 in i2c_write (dev=<optimized out>, buf=buf@entry=0xff3c "\004\377", num_bytes=num_bytes@entry=2, addr=<optimized out>) at include/zephyr/drivers/i2c.h:1544
#8  0x000000f0 in i2c_reg_write_byte (dev=<optimized out>, dev_addr=<optimized out>, reg_addr=<optimized out>, value=value@entry=255 '\377') at include/zephyr/drivers/i2c.h:1853
#9  0x0000016e in i2c_reg_write_byte_dt (spec=spec@entry=0x1124 <lp5562_config_0>, reg_addr=<optimized out>, value=value@entry=255 '\377') at include/zephyr/drivers/i2c.h:1872
#10 0x0000084e in lp5562_led_set_brightness (dev=dev@entry=0x1114 <driver>, led=led@entry=2, value=value@entry=100 'd') at drivers/led/lp5562.c:855
#11 0x00000896 in lp5562_led_off (dev=0x1114 <driver>, led=2) at drivers/led/lp5562.c:885
#12 0x00000a3a in z_impl_led_off (dev=<optimized out>, led=led@entry=2) at include/zephyr/drivers/led.h:398
#13 0x00000a62 in led_off (dev=<optimized out>, led=led@entry=2) at generated/zephyr/syscalls/led.h:41
#14 0x00000a8a in call () at demos/real-bugs/cases/lp5562.c:8
#15 0x00000aca in app () at demos/real-bugs/board.c:18
#16 0x00000b98 in main () at demos/wrong-bytes/target.c:88
```

Line #10 is where the driver sends the byte, the post office. It is the innermost line of the driver, so the strict score is Elsewhere. Line #11 wrote the letter, and it is the bug:

```c
return lp5562_led_set_brightness(dev, led, LED_BRIGHTNESS_MAX);
```

[The fix](https://github.com/zephyrproject-rtos/zephyr/commit/7bdd9031b40fab4b8c8c77204b9fb8c016fabc8e) changes `MAX` to `0` here, and the same in one more place.

## A Second Project

Does it only work on Zephyr? The same rule, applied to [RIOT](https://github.com/RIOT-OS/RIOT), another operating system for microcontrollers, finds two bugs. [Their list](riot.md) was also pushed before they ran. The drivers are RIOT's, unchanged. The bus below them is still made by Zephyr's I2C driver.

<!-- table riot: judge.py --write -->
| Driver and fix | Wrong byte | Right byte | Chameleon named | The fix changed | Score | Best line in the call stack |
|---|---|---|---|---|---|---|
| [`stmpe811`](https://github.com/RIOT-OS/RIOT/commit/cbae0186ca69ccff988bca3e3edea8088eb94c52) | `0x01` | `0x03` | `stmpe811_init`, stmpe811.c:172 | stmpe811.c: 165, 173 | **Line** | the same |
| [`tcs37727`](https://github.com/RIOT-OS/RIOT/commit/d188293b15cdfbe26390bf4475d553d6794584b2) | `0x00` | `0xAD` in register `0x81` | `tcs37727_init`, tcs37727.c:84 | tcs37727.c: 84-85 | **Line** | the same |

2 bugs on the list, 2 with a wrong byte on the bus. The innermost line of the driver is in the code that the fix changed in **2 of 2**. Some line of the call stack is in **2 of 2**. There, the nearest changed line is 0 to 1 lines away, and 0 or less in half of them. The functions have 42 to 120 lines.
<!-- end of table -->

## The Misses

Most drivers send everything through one small function that writes a register. The innermost line of the driver is then in that function, and the strict score is Elsewhere, even when the next line of the call stack is the wrong one. That is why the table has two results. Both were fixed before the runs.

In four cases no line of the call stack is in the code that was fixed:

- **`mcp9600`.** The fix changes a macro, the number of bits to shift. The driver uses it a few lines above the line that GDB names, in the same function, and keeps the result in a variable. GDB prints it: `register_value = 32`, where 16 is right. A reader is close. The rule only counts a macro in the named statement itself, so this is a miss.
- **`lsm9ds0_mfd`.** The fix takes one row out of a table. The function one call up walks through the table and hands over the number of the row. The table is outside of every function, so this is a miss too.
- **`bma4xx`** and **`bmi270`.** One function of the driver works out the value and stores it. Another one sends it later. The call stack shows who sends it, and nothing in it points back to the first one. This is what these misses taught me, and the real limit of the method: the stack shows the sender, and not always the author. The next step is a watchpoint in the memory of the processor, and that is not part of the score.

Two bugs of the list sent no wrong byte at all:

- **`icm40627`** and **`lsm9ds0_gyro`.** Both shift a value to the wrong place and then cut it off with the right mask. So the new byte is the old one. Zephyr's function `i2c_reg_update_byte` leaves out a write that changes nothing, and the setting is silently not made. There is no byte to stop at. The list expected the old byte to be sent again. That was a mistake in reading the code, and the two should not have passed point 5 of the rule. They stay on the list. For them the judge checks something else: the repaired driver writes to that register once more than the old one, and this byte is the right one.

## Going Back in Time

The other way round: nobody looks at the write. The program sets a clock with the driver of the PCF8563 to 27 December 2026, and reads it later. The year comes back wrong. Who wrote it?

GDB stops at the read. `reverse-continue` goes back to the write that put the byte there, with the registers and the stack that the program had at that moment. This is the session, as `python3 demos/real-bugs/run.py --back pcf8563` types it. Lines of the call stack that say nothing new are left out:

```text
(gdb) load
Loading section .text, size 0x910 lma 0x0
Loading section .data, size 0xc lma 0x910
Start address 0x00000000, load size 2332
Transfer rate: 247 bytes/sec, 1166 bytes/write.
(gdb) monitor record writes
The program halts for a moment at every byte it writes to a device.
(gdb) rwatch *(unsigned char *) 0xc0510206 if *(unsigned char *) 0xc0510206 != 0x26
Hardware read watchpoint 1: *(unsigned char *) 0xc0510206
(gdb) tbreak finished
Temporary breakpoint 2 at 0x494: file demos/wrong-bytes/target.c, line 82.
(gdb) continue
Hardware read watchpoint 1: *(unsigned char *) 0xc0510206
Value = 198 '\306'
k_cycle_get_32 () at demos/wrong-bytes/target.c:43
43		return now;
(gdb) backtrace
...
#3  0x00000606 in i2c_read_byte (context=context@entry=0x91c <bitbang>) at drivers/i2c/i2c_bitbang.c:199
...
#11 0x0000015c in pcf8563_get_time (dev=<optimized out>, timeptr=0xffa8) at drivers/rtc/rtc_pcf8563.c:157
...
#14 0x000003cc in later () at demos/real-bugs/cases/pcf8563.c:21
...
(gdb) delete
(gdb) watch *(unsigned char *) 0xc0510206
Hardware watchpoint 3: *(unsigned char *) 0xc0510206
(gdb) reverse-continue
The bus stays held. This is the past: it can be read, not changed.
Hardware watchpoint 3: *(unsigned char *) 0xc0510206
Old value = 198 '\306'
New value = <unreadable>
0x0000046c in get_scl (context=0x0 <_start>) at demos/wrong-bytes/target.c:22
22	static int get_scl(void *context) { return (PINS & SCL) != 0; }
(gdb) monitor here
in the past, byte 8 of 15: write 0x510206, 198
(gdb) backtrace
...
#3  0x00000664 in i2c_write_byte (context=context@entry=0x91c <bitbang>, byte=198 '\306') at drivers/i2c/i2c_bitbang.c:190
...
#10 0x00000286 in pcf8563_set_time (dev=<optimized out>, timeptr=0x89c <now>) at drivers/rtc/rtc_pcf8563.c:142
...
#13 0x000003b8 in call () at demos/real-bugs/cases/pcf8563.c:14
...
(gdb) frame function pcf8563_set_time
#10 0x00000286 in pcf8563_set_time (dev=<optimized out>, timeptr=0x89c <now>) at drivers/rtc/rtc_pcf8563.c:142
142		ret = i2c_write_dt(&config->i2c, raw_time, sizeof(raw_time));
(gdb) print timeptr->tm_year
$1 = 126
(gdb) print/x raw_time
$2 = {0x2, 0x56, 0x34, 0x12, 0x27, 0x0, 0x11, 0xc6}
(gdb) monitor history 0x510206
byte 8: write 0x510206, 198
byte 15, on the live bus: read 0x510206, 198
```

`tm_year` counts from 1900, so 2026 is 126. The driver turns 126 into two decimal digits, and the clock gets `0xC6`. [The fix](https://github.com/zephyrproject-rtos/zephyr/commit/59b753094a8b47f9703ff19bb7d5fc922a489df7) writes `tm_year % 100`, three lines above the line that GDB names. The month next to it, `0x11`, is one too low. That was another fault of this old driver, and Zephyr [repaired it later](https://github.com/zephyrproject-rtos/zephyr/commit/0f4cc3fb135).

`python3 demos/real-bugs/judge.py --back pcf8563` compares this with sigrok's reading of the wires: the read is byte 15, the last write to this place is byte 8.

## What a Person Sees Further Up

GDB can also print what the driver held when the byte left. In [`pcal9539`](https://github.com/zephyrproject-rtos/zephyr/commit/4ecf2a9f837c423b6dc22eb56d2f2d659693ce52), a program asks for an interrupt from pin 3. The byte `0x08` goes into the mask register, where a 1 means *no interrupt*. One call up, the names tell the story:

```text
(gdb) frame function gpio_pca_series_pin_interrupt_configure_standard
(gdb) print int_mask
$1 = 8
(gdb) print/x input_latch
$2 = 0xfffffff7
```

The two values belong to each other's registers. The fix swaps them.

## From the Symptom

Up to here somebody knew which byte is wrong. [Blind readers](blind.md) started from the symptom and the data sheet. They were AI agents and not people, and got nine of these bugs. The page has their steps and their score, and a control that takes the shine off it: **an AI that only read the source code did just as well**. So the test says nothing about how much the wire helps. What Chameleon adds, and what is shown there, is a check of a guess before anybody changes the driver. In `bma4xx`, a reader changed one variable in GDB, and the right byte came out on the bus. Nothing was compiled. It also shows a way from a symptom to the byte.

## How It Is Checked

[`judge.py`](judge.py) prints seven checks for each bug, and a bug has a score only if all seven pass. The [workflow](../../.github/workflows/real-bugs.yaml) runs the whole list on seven machines. It fails if a run says anything else than [`results.json`](results.json) and the table above.

[`plant.py`](plant.py) puts faults in, and the checks have to notice each one: another wrong byte in the list, another right byte, another register, a GDB that reports another byte than the wires, and a recording that is cut off. One more fault gets a simulation of its own: a list with the right and the wrong byte swapped. Then GDB runs past the bug, stops in the repaired driver, and the judge fails.

```bash
python3 demos/real-bugs/plant.py pcf8563          # after run.sh, on its recordings
python3 demos/real-bugs/plant.py --run pcf8563
```

## What Is Ours, and What Is Not

| Part | From |
|---|---|
| The drivers, before and after the fix | Zephyr, unchanged. [`files.lock`](files.lock) has the commit and the SHA-256 of each file |
| The I2C driver below them and the headers | Zephyr at `475e3623`: `i2c_bitbang.c`, `i2c.h`, `sensor.h`, `gpio.h` and what they include, unchanged |
| The processor | [Hazard3](https://github.com/Wren6991/Hazard3), an open RISC-V core |
| GDB, OpenOCD, sigrok | Unchanged. sigrok's I2C decoder reads the wires |
| The kernel | **Ours**: [`shim/`](shim), a stand-in. One thread, semaphores and locks that never wait, work that runs at once, sleeps that are 1,000 times shorter. No interrupts and no RTIO |
| The devicetree and Kconfig settings | **Ours**: one small header for each bug in [`cases/`](cases) |
| The programs | **Ours**: one or two calls of the public interface each, in [`cases/`](cases) |
| The devices | **Ours**: [`devices.h`](devices.h). Registers that hold what is written, with an ID and a "ready" bit where the driver asks for one |
| The board, the server for GDB, the chip's two programs | Those of [wire-to-code](../wire-to-code/README.md) and [wrong-bytes](../wrong-bytes/README.md), not changed for this |

Zephyr is under the Apache License 2.0, copyright of its authors. [The list](list.md) names the author of each fix. The files in [`web/`](web) hold short excerpts for the website, with the same license.

## What This Does Not Show

- **Finding an unknown bug.** All of these were known. The breakpoint needs somebody who knows which byte is wrong, from a data sheet or a logic analyzer. The breakpoints of the table go from the byte to the code, and not from the symptom to the byte. [This page](blind.md) has the way from the symptom.
- **All of Zephyr's bugs.** The rule asks for a wrong byte on an I2C bus with register addresses of one byte. Bugs in readings, locks, interrupts and power are out.
- **Real hardware.** None of these runs was on a board, and there is no chip yet. The devices are tables, and the kernel is a stand-in. A bug that needs two threads would not show.
- **A bus made by hardware.** The processor makes the bus with its own instructions here. With an I2C block, interrupts or DMA the processor has moved on when the byte is on the wire ([what helps then](../i2c-block/README.md), [limitations](../../docs/limitations.md)).
- **A program built for speed.** All of this is compiled with `-Og -fno-inline`. With inlined functions the call stack has fewer lines to name.
- **The exact line.** "Function" says that the fix is somewhere in the function that GDB names. The sentence below the table says how far away.
- **A judge without a judgement.** A script applies the first two points of the rule. Whether a wrong byte goes over the bus was decided by reading, by an AI, before the runs.
