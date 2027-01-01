# Nobody Knows Which Byte Is Wrong

The debugger of [wire-to-code](../wire-to-code) stops a bus at a byte and shows the code behind it. But somebody has to say at which byte. Here only the symptom is known: the light is too bright, the clock is wrong. `suspect` looks at every byte while the chip holds it, and stops at the first one that is not as in a good run, or that breaks a rule.

There are three ways to know what should be there. All of this is simulation.

```
(gdb) monitor suspect good.json
(gdb) continue
Suspicious: byte 3, write, device 0x40, register 0x00, value 0x38: the good runs had 0x39 here.
(gdb) backtrace
(gdb) monitor author
```

## How to Use It

| Way | In GDB | With a recording |
|---|---|---|
| Against runs that were right | `monitor suspect good.json` | `suspect.py good good.json trace.json` |
| Against the data sheet | `monitor suspect sheets/lp5562.txt` | `suspect.py sheet sheets/lp5562.txt trace.json` |
| Against the rules of I2C | | `suspect.py bus lines.txt program.elf` |

- `suspect.py learn good.json a.json b.json` makes the first file. What differs between good runs may differ again: readings, the number of polls, bits that the driver keeps.
- `monitor suspect` alone says what the good runs did next, for a program that sends nothing.
- A [sheet](sheets) has the rules in my own words, each with its section. [`sheet.py`](sheet.py) explains the language.
- The third way finds a missing acknowledge or STOP (a device may refuse a byte on purpose, as a memory does while it writes, so this is a hint), SDA that changes while the clock is high, and times that are too short. It names the line of C by a second run ([author](../author)).
- `build.sh` builds the board, and [`runs.py`](runs.py) makes the recordings.

## Results

The [rules](rules.md) were pushed before the first scored run. The bugs are real ones that others had already fixed.

**The good runs are the repaired driver.** So the first way is for a regression: it worked in the last release. For a bug that was there from the start no good run exists. It is also an easy case: the two programs differ in the fix only.

<!-- summary -->
|  | the 20 of [real-bugs](../real-bugs/list.md) | predicted | the 24 of [author](../author/exam/list.md) | predicted |
| --- | --- | --- | --- | --- |
| **Good runs:** at the byte | 17 | 17 or 18 | 19 | 21 to 24 |
| the byte that is missing is named | 2 | 2 | 0 |  |
| earlier, useful: the fix is in the code there | 1 |  | 3 |  |
| earlier, harmless: it is not | 0 |  | 2 |  |
| later | 0 |  | 0 |  |
| nothing, or something else | 0 |  | 0 |  |
| at the byte, as scored first ([why](#results)) | 14 |  | 19 |  |
| the same stop in GDB, live | 20 of 20 |  | 24 of 24 |  |
| the fix is on the call stack there | 14 of 20 |  | 16 of 24 |  |
| on the stack, or in the chain of `monitor author` | 18 of 20 |  | 21 of 24 |  |
| programs whose two good runs differ at all | 4 of 20 |  | 3 of 24 |  |
| *false stops: runs of the repaired driver* | 0 of 60 | 0 to 2 of 60 | 0 of 72 | 0 to 4 of 72 |
| *false stops: after a warm start* | 5 of 20 | 2 to 6 of 20 | 7 of 24 | 2 to 6 of 24 |
| **Data sheet:** at the byte | 0 of 3 |  | 0 of 1 |  |
| nothing, because the wrong value is legal | 3 of 3 |  | 1 of 1 |  |
| *false stops: runs of the repaired driver* | 0 of 9 | 0 | 0 of 3 | 0 |
| **Rules of the bus:** bugs that break one | none |  | none |  |
| recordings in which one is named | 0 of 20 | 0 | 0 of 24 | 0 to 2 |
| *the same with the repaired driver* | 0 of 20 | 0 | 0 of 24 | 0 to 2 |
<!-- end -->

**The score had a fault, and I repaired it after the run.** The first list does not say which one of several equal bytes is the wrong one. My score took the first. In `lp5562` that was the light going on, which is right. Now it takes the byte where GDB had stopped in [real-bugs](../real-bugs/results.json), days before. Four results changed. The tool and the recordings did not.

<!-- early -->
First stops that were not at the byte: `pcal9539` at 37, before 39, `pcal6534` at 1, before 73 (harmless), `max17055` at 19, before 20, `nx_mcp23x17` at 5, before 6, `nx_tca64xx` at 1, before 2 (harmless), `esp_pca9557` at 1, before 2.
<!-- end -->

**The false stops say little.** Most of these programs only set up a device, so their good runs are the same byte for byte. After a warm start the driver finds other registers and does other things. So I also counted with drivers that read values, 8 runs each.
<!-- readings -->
The four drivers that I wrote the tool with (`ina219`, `bmp180`, `th02`, `dht20`): 0 of 32 runs stopped. Four others (`ens210`, `max17262`, `pmsa003i`, `bq27z746`): 0 of 32 runs stopped, predicted 0 to 6.
<!-- end -->

**The data sheet** noticed none of the wrong values, because all are legal. To see what a sheet can notice, I changed each byte of the repaired driver to its 255 other values.
<!-- sheets -->
It refuses 24% for `lp5562`, 46% for `tmag5273`, 31% for `bq274xx`, 60% for `bq274xx_energy`. I predicted 10% to 50%.
<!-- end -->

**The rules of the bus.** None of the 44 breaks one. These five real bugs and four planted faults do. I ran them while I wrote the tool, so this is no exam:

<!-- bus -->
| driver | rule | named | places before | places after the fix |
| --- | --- | --- | --- | --- |
| LTC2451 | acknowledge | yes | 1 | 0 |
| CF1133 | acknowledge | yes | 1 | 1 |
| BQ274xx | bus free | yes | 13 | 7 |
| FXAS21002 | acknowledge | yes | 1 | 0 |
| HDC302x | acknowledge | yes | 1 | 0 |
| planted by me: bus busy, data, low, setup |  | 4 of 4 | 4 | 0 |
<!-- end -->

The repaired CF1133 driver asks until the device answers, so that is a false alarm. The repaired BQ274xx driver still leaves less time in some places than the data sheet asks for.

## What It Does Not Do

- It says where to look first, not what is wrong. It sees nothing that never reaches the bus.
- An intended change between two releases is a stop too. I did not measure how many.
- A byte that differs between the good runs, and does not follow the device, is not checked. `learn` says how many there are.
- Of the five sheets, LP5024 and TLA2024 met no bug. They were only tried with bytes that I made up.
- Times are judged by the limits for 100 and 400 kHz. The chip in the middle adds some of its own.
