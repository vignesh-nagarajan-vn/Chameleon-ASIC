# From Byte to Code on one FPGA board

In [demos/wire-to-code](../../demos/wire-to-code/README.md) and [demos/real-bugs](../../demos/real-bugs/README.md), GDB stops an
I2C bus at a wrong byte and shows the line of C that sent it. Both are simulation. This folder puts the same thing on a
real board: the frozen chip, the microcontroller that it debugs, and the devices on the bus. **On 2026-12-31 one board ran all of it.** The chip
stopped at all 18 wrong bytes, and each of the 20 bugs ended as the simulation had predicted ([results](#results)). The [rules](#what-counts)
and the [prediction](#what-the-simulation-predicts) were pushed before the run.

**What it does not show.** The microcontroller and the devices are in the same FPGA as the chip, and the devices are models. So the
I2C bus and the JTAG port are wires inside one FPGA. The four wires to the Raspberry Pi are outputs only: they are a
recording, and nothing outside takes part in the bus.

## What is in the FPGA

One bitstream for all programs, for the Artix-7 200T of a SQRL Acorn ([top.v](top.v)):

| Part | What it is | Clock |
| --- | --- | --- |
| The chip | `src/chameleon.v` of the tag `rtl-freeze-2`, not changed. One engine is the JTAG port to the processor, one sits in the middle of the I2C bus | 60 MHz |
| The microcontroller | [Hazard3](https://github.com/Wren6991/Hazard3), a RISC-V core, with the RAM and the I2C pins of [demos/jtag-gdb](../../demos/jtag-gdb/README.md). Its RAM is made of the FPGA's block memories ([ram.v](ram.v)) | 30 MHz |
| The device | 256 registers with start values, fixed values and up to two answers, loaded over JTAG before each run. They come from [devices.h](../../demos/real-bugs/devices.h). The thermostat has two: an EEPROM and a sensor | 60 MHz |
| The host port | makes the SPI frames for the chip from scans of the FPGA's own JTAG port, with a CRC and a number for each command | 60 MHz |

60 MHz is the clock of the real chip. The microcontroller gets half of it, because it does not fit the timing of 60 MHz in this FPGA with free tools.
The two clocks come from one PLL, and every signal between them goes through two flip-flops.

GDB, OpenOCD and the scripts of the demos run on the board's Raspberry Pi. [main.cpp](main.cpp) takes the place of the simulator and
answers the same commands. So [the debugger](../../demos/wire-to-code/debugger.py), the breakpoints, the judges and the scoring are used as they are.
GDB loads each program into the microcontroller through the chip.

Both sides of the bus also go out on the four wires between the FPGA and the Pi. The Pi samples them every 200 ns
([witness.h](witness.h)), and sigrok reads that recording. The FPGA counts the edges on the same wires. If the two counts differ, the
recording has a hole, and the run says so.

## What counts

Written before any board was used. What was changed after that is in the history of this file.

**1. What is run.** [pi/all.sh](pi/all.sh) runs these steps in this order, on one board. More boards may follow, and each gets its own row.

| Step | What | Passes if |
| --- | --- | --- |
| Self-test | 20,480 random words into the chip's memory and back, and a counter on the four wires | No word is wrong, and the Pi saw every edge |
| Thermostat, 7 scenes | [demos/wire-to-code](../../demos/wire-to-code/README.md): GDB stops at a wrong limit and goes back to the write that caused it, on our driver and on Zephyr's. For both, the repaired program is a control. In the other scenes GDB connects to a running program, and the debugger lets go of the bus | Every check of [its judge](../../demos/wire-to-code/judge.py) |
| Planted device | The first scene again, with a sensor that holds a wrong value | The judge reports a failure |
| Planted list | `pcf8523` with the right and the wrong byte swapped | GDB runs past the bug and stops in the repaired driver, so a stop in a control is noticed |
| 20 bugs | [demos/real-bugs](../../demos/real-bugs/list.md), each before and after its fix. 18 send a wrong byte | Every check of [its judge](../../demos/real-bugs/judge.py). For the two that send nothing: no stop |

Each run also needs a complete recording, and no moment in which two sides drove the same wire to different levels.
The score of a bug (Line, Function, Definition, Elsewhere) is not a pass or a fail. It is a result, from [score.py](../../demos/real-bugs/score.py).

**2. The first complete run counts**, on the first board where every step was run. A bad result in it stays.

**3. Every run is published**, with its raw logs, in `results/`. That includes runs that were cut off and boards on which the design did not start.

**4. A step is repeated only for a cause that is named.** The script does that by itself, at most twice, for these four causes, and keeps the spoiled run:
the FPGA did not answer over JTAG, another program held the JTAG pins, the recorder did not start, the recorder lost samples. A step that was cut
off, by a lost connection or a restart of the Pi, is run again. For any other cause, `all.sh again STEP "WHY"` writes the reason
into the file, and it is printed below. A wrong answer or a run past its time limit is not a cause.

**Two repairs of the script on 2026-12-31, after the first starts on boards.** The self-test began its pattern before the recorder kept what it saw, so
six starts stopped there ([what they said](results/before-the-repair/README.md)). And each step was judged about half a second before the board had
written its recording, which a slower simulation showed. The script waits now. The design, the programs, the judges and the scoring are the same.
A run that was begun before the second repair keeps its recordings, and only the two planted steps run again.

**That is what happened** ([how the run went](results/p43-notes/README.md)). It also showed a third fault: for a scene and for `planted-device`,
`all.sh again` put the old files aside and left the mark that the step was done, so nothing ran. The mark was moved by hand then. The script is
repaired since, and the workflow below tries it.

**5. Nobody types a number.** [results.py](results.py) judges the raw logs again and writes the tables.

**6. Separate counts.** These runs are never added to the 12,203 of [fpga/acorn](../acorn/README.md#results) or to any other number.

**7. The last day** for a run on a board is 2027-01-08.

## What the simulation predicts

From [results.json](../../demos/real-bugs/results.json), which is older than this folder. The microcontroller is slower here than there, but the programs and
the bytes are the same. So I expect the same table.

<!-- prediction: results.py -->
| Bug | Wrong byte | Line of the driver | Innermost line | Call stack | After the fix |
|---|---|---|---|---|---|
| `mcp9600` | `0x20` | `mcp9600.c:83` | Elsewhere | Elsewhere | GDB does not stop, `0x10` |
| `pcal6524` | `0x01` | `gpio_pca_series.c:397` | Elsewhere | Function | GDB does not stop, `0x00` |
| `max30210` | `0x00` | `max30210.c:49` | Elsewhere | Function | GDB does not stop, `0x64` |
| `adxl367` | `0x00` | `adxl367_i2c.c:33` | Elsewhere | Function | GDB does not stop, `0x3E` |
| `2smpb_02e` | `0x25` | `2smpb_02e.c:134` | Line | Line | GDB does not stop, `0xB5` |
| `mmc56x3` | `0x01` | `mmc56x3_i2c.c:24` | Elsewhere | Line | GDB does not stop, `0x00` |
| `bmi270` | `0xCC` | `bmi270_i2c.c:44` | Elsewhere | Elsewhere | GDB does not stop, `0x99` |
| `bma4xx` | `0x08` | `bma4xx_i2c.c:69` | Elsewhere | Elsewhere | GDB does not stop, `0x38` |
| `lsm9ds0_mfd` | `0x14` | `lsm9ds0_mfd.c:134` | Elsewhere | Elsewhere | GDB does not stop, `0x10` |
| `pac194x` | `0x40` | `pac194x.c:855` | Function | Function | GDB does not stop, `0x00` |
| `icm40627` | none | GDB does not stop | | | GDB does not stop |
| `pcal9539` | `0x08` | `gpio_pca_series.c:396` | Elsewhere | Function | GDB does not stop, `0xF7` |
| `lp5562` | `0xFF` | `lp5562.c:855` | Elsewhere | Line | GDB does not stop, `0x00` |
| `tmag5273` | `0x02` | `tmag5273.c:1091` | Function | Function | GDB does not stop, `0x00` |
| `rv8263` | `0xF6` | `rtc_rv8263.c:642` | Function | Function | GDB does not stop, `0x76` |
| `pcf8523` | `0xF6` | `rtc_pcf8523.c:178` | Elsewhere | Function | GDB does not stop, `0x76` |
| `lsm9ds0_gyro` | none | GDB does not stop | | | GDB does not stop |
| `tsl2540` | `0x03` | `tsl2540.c:141` | Line | Line | GDB does not stop, `0x14` |
| `pcf8563` | `0xC6` | `rtc_pcf8563.c:142` | Function | Function | GDB does not stop, `0x26` |
| `bq274xx` | `0x04` | `bq274xx.c:182` | Elsewhere | Function | GDB does not stop, `0xB8` |

So on the board I expect 18 stops, 14 of them with the changed code on the call stack and 6 with the innermost line of the driver in it.
<!-- end of prediction -->

I also expect all 7 scenes of the thermostat to pass, and both planted faults to be noticed.

## Results

<!-- results: results.py -->
| Run | Started (UTC) | Steps | Self-test | Scenes | Bugs as judged | Planted faults noticed | Edges recorded | Put aside | Minutes |
|---|---|---|---|---|---|---|---|---|---|
| `pi-sw2-p43` | 2026-12-31T21:49:04Z | all | pass | 7 of 7 | 20 of 20 | 2 of 2 | 1,050,904 | 2 | 7 |
| `pi-sw2-p46` | 2027-01-02T19:17:20Z | all | pass | 7 of 7 | 20 of 20 | 2 of 2 | 1,050,904 | 0 | 7 |

Put aside on `pi-sw2-p43`: `planted-device`, because the script moved the folder before the recording was written.

Put aside on `pi-sw2-p43`: `planted-list`, because the script judged it before the recording was written.

The first complete run, on `pi-sw2-p43`:

| Bug | Wrong byte | Line of the driver | Innermost line | Call stack | As the simulation | Checks |
|---|---|---|---|---|---|---|
| `mcp9600` | `0x20` | `mcp9600.c:83` | Elsewhere | Elsewhere | yes | all 11 |
| `pcal6524` | `0x01` | `gpio_pca_series.c:397` | Elsewhere | Function | yes | all 11 |
| `max30210` | `0x00` | `max30210.c:49` | Elsewhere | Function | yes | all 11 |
| `adxl367` | `0x00` | `adxl367_i2c.c:33` | Elsewhere | Function | yes | all 11 |
| `2smpb_02e` | `0x25` | `2smpb_02e.c:134` | Line | Line | yes | all 11 |
| `mmc56x3` | `0x01` | `mmc56x3_i2c.c:24` | Elsewhere | Line | yes | all 11 |
| `bmi270` | `0xCC` | `bmi270_i2c.c:44` | Elsewhere | Elsewhere | yes | all 11 |
| `bma4xx` | `0x08` | `bma4xx_i2c.c:69` | Elsewhere | Elsewhere | yes | all 11 |
| `lsm9ds0_mfd` | `0x14` | `lsm9ds0_mfd.c:134` | Elsewhere | Elsewhere | yes | all 11 |
| `pac194x` | `0x40` | `pac194x.c:855` | Function | Function | yes | all 11 |
| `icm40627` | none | GDB did not stop | |  | yes | all 8 |
| `pcal9539` | `0x08` | `gpio_pca_series.c:396` | Elsewhere | Function | yes | all 11 |
| `lp5562` | `0xFF` | `lp5562.c:855` | Elsewhere | Line | yes | all 11 |
| `tmag5273` | `0x02` | `tmag5273.c:1091` | Function | Function | yes | all 11 |
| `rv8263` | `0xF6` | `rtc_rv8263.c:642` | Function | Function | yes | all 11 |
| `pcf8523` | `0xF6` | `rtc_pcf8523.c:178` | Elsewhere | Function | yes | all 11 |
| `lsm9ds0_gyro` | none | GDB did not stop | |  | yes | all 8 |
| `tsl2540` | `0x03` | `tsl2540.c:141` | Line | Line | yes | all 11 |
| `pcf8563` | `0xC6` | `rtc_pcf8563.c:142` | Function | Function | yes | all 11 |
| `bq274xx` | `0x04` | `bq274xx.c:182` | Elsewhere | Function | yes | all 11 |

18 wrong bytes stopped with every check passed. The changed code was on the call stack in **14** and held the innermost line of the driver in **6**. 20 of 20 bugs ended as the simulation predicts.

| Scene | Checks |
|---|---|
| Thermostat, GDB goes back to the earlier write | all 8 |
| The repaired thermostat, a control | all 6 |
| The same on Zephyr's I2C driver | all 11 |
| Its repaired program, a control | all 7 |
| GDB connects while the program runs | all 6 |
| The debugger lets go of the bus | all 4 |
| The same on Zephyr's I2C driver | all 4 |
| Planted: the sensor holds a wrong value | all 2 |
| Planted: right and wrong byte swapped in the list | all 1 |
<!-- end of results -->

## Without a board

The workflow [`fpga debugger`](../../.github/workflows/fpga-debugger.yaml) runs all of the above on a Verilator model of the whole `top.v`, through the same
[pi/all.sh](pi/all.sh). It has a model of the Pi's pins, so it says nothing about the real link, the real PIO, or the timing of the FPGA.

```bash
fpga/debugger/build.sh sim
SIM=~/.cache/chameleon/debugger/board LIMIT=850 bash fpga/debugger/pi/all.sh check session pcf8523
```

Two more faults were planted there. With a wrong bit in every 50th scan the self-test passes, because the scans are
repeated. With a recorder that is deaf for 40 us in every 2 ms it fails.

## The bitstream

The committed one is seed 103 of 160. nextpnr reports 61.63 MHz for the clock of 60 MHz and 41.13 MHz for the one of 30 MHz. [pi/BITSTREAM.txt](pi/BITSTREAM.txt) has its SHA-256, the tools, the seed and the timing. The workflow
[`fpga debugger bit`](../../.github/workflows/fpga-debugger-bit.yaml) makes it with free tools. The chip is placed alone first, and the microcontroller around it.

[pi/programs.tar.xz](pi/programs.tar.xz) has the 44 compiled programs and the driver sources that GDB shows. [kit.sh](kit.sh) makes them, and the workflow
checks that they are the ones of these sources. The drivers and the files of Zephyr are under the Apache License 2.0, and its text is in the archive.

## Again: the repaired programs

After the runs of [fpga/acorn](../acorn/README.md), six programs of the chip were repaired. [again/README.md](again/README.md) has the rules and the
results of running them on a board again, with the bitstream from there: 13 of 13 recordings without a difference.
