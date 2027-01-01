# Nobody Knows Which Byte Is Wrong

The debugger of [wire-to-code](../wire-to-code) stops a bus at a byte and shows the code behind it. But somebody has to say at which byte. Here only the symptom is known: the light is too bright, the clock is wrong. `suspect` looks at every byte while the chip holds it, and stops at the first one that should not be there.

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

- `suspect.py learn good.json a.json b.json` makes the first file from two or more good runs. What differs between them may differ again: readings, the number of polls, bits that the driver keeps as the device had them.
- `monitor suspect` alone says what the good runs did next. That helps when the program sends nothing. `monitor suspect off` ends it.
- A sheet is a small text file, in my own words, with the section of the document behind each rule. [`sheet.py`](sheet.py) explains the language.
- The third way reads the two wires: nobody answers, no STOP, SDA changes at the wrong time, a time is too short. With the program it names the line of C, by a second run ([author](../author)).
- `trace.json` and `lines.txt` come from [`runs.py`](runs.py). `build.sh` builds the board.

## Results

The [rules](rules.md) were pushed before the first scored run. The bugs are real ones that others had already fixed.

**Read this first.** The good runs are the repaired driver with other readings. So the first way is for a regression: it worked in the last release. For a bug that was there from the start no good run exists, and it cannot help. It is also an easy case, because the two programs differ in the fix only.

<!-- summary -->
|  | the 20 of [real-bugs](../real-bugs/list.md) | the 24 of [author](../author/exam/list.md) |
| --- | --- | --- |
| good runs: where the first stop is, at the byte |  |  |
| good runs: where the first stop is, missing byte named |  |  |
| good runs: where the first stop is, earlier |  |  |
| good runs: where the first stop is, later |  |  |
| good runs: where the first stop is, never |  |  |
| good runs: where the first stop is, somewhere else |  |  |
| the same in GDB, live |  |  |
| the call stack there has code that the fix changed |  |  |
| the stack or the chain of `monitor author` has it |  |  |
| **false stops:** runs of the repaired driver with other readings that were stopped |  |  |
| **false stops:** the same after a warm start |  |  |
| bus: recordings with a broken rule, before the fix |  |  |
| **false stops:** the same with the repaired driver |  |  |
<!-- end -->

The first list, bug by bug:

<!-- each -->
| bug | good runs | first stop: byte | the wrong byte | code of the fix | false stops, of 4 | sheet, and its false stops of 3 |
| --- | --- | --- | --- | --- | --- | --- |
<!-- end -->

False stops with drivers that poll and read values:

<!-- readings -->
<!-- end -->

**The data sheet.** A wrong value that is legal looks fine to a sheet.

<!-- sheets -->
| bug | sheet | first stop | repaired driver stopped | of all other values, in any byte, the sheet refuses |
| --- | --- | --- | --- | --- |
<!-- end -->

**The rules of the bus.** I ran these while I wrote the tool, so they show what it says and are no exam.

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

## What It Does Not Do

- It does not say what is wrong in the program. It says where to look first.
- It does not see a wrong calculation after a read, or anything that never reaches the bus.
- A byte that differs between the good runs, and does not follow the device, is not checked. `learn` says how many there are.
- Only three of the five sheets met a bug. Those of LP5024 and TLA2024 have only been tried with bytes that I made up. Most other makers' sheets could not be opened from here.
- The times of the bus are judged by the limits for 100 and 400 kHz, and the chip in the middle adds some of its own.
