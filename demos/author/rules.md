# Rules: Who Computed This Byte?

These rules were pushed to `main` before the first scored run. The first complete run counts. A run that breaks for a cause outside of the tool, such as a full disk, may be repeated. It then stays in the results, with the cause.

## Part 1: Random C Programs

**What is asked.** One function computes a value, and another one sends it later. `rewind.py` gets the ELF file and what the chip recorded on the bus. Does it name the line that computed the byte?

**The programs.** Seeds 1 to 100 of [`random/randomc.py`](random/randomc.py). Seed n is built with `-O0`, `-Og`, `-Os` or `-O2`, by n modulo 4. A seed whose program sends fewer than 20 or more than 90 bytes is drawn again as n.1, n.2 and so on. No seed below 1000 was run before this push. I developed with 1001 to 1024.

**The truth.** The same C text also runs on this computer. There each value carries the number of the line that made it, which the C compiler fills in (`__LINE__`, [`random/values.h`](random/values.h)). Neither the chip nor `rewind.py` has a part in it.

**The score, for each byte that is written:**

| Result | When |
|---|---|
| Right | The first step of the chain that makes a value is the true line. Steps before it that only send or store the value do not count as an answer |
| I do not know | The tool says so, with a reason |
| Wrong | Any other line, or an error |

A table and a variable that still has its first value count with the line where they stand.

**For comparison:** how often the true line is anywhere on the call stack when the byte is sent. The generator makes the programs so that this cannot happen often. So this number says what the exam is about. It does not measure the debugger.

**The control.** In each recording one written byte is changed. The tool has to say "I do not know", and that the second run differs at this byte.

**Known before the run.** With optimization the compiler works out constants itself and puts them where they are stored. Then no instruction belongs to the line that computed the value, and the tool names the line that stores it. Without optimization this also happens, for expressions such as `b - b + a`. These answers are wrong, and they count as wrong.

**Prediction.** 93% to 97% of the bytes are right: `-O0` and `-Og` above 96%, `-Os` and `-O2` between 86% and 95%. "I do not know" for less than 2%. The control: 100 of 100.

```bash
python3 demos/author/random/exam.py --seeds 1-100 --save demos/author/random/results.json
```

## Part 2: Another Build for the Second Run

Added after the first runs of part 1 were on the screen, and before any run of this part. Part 1 and its result stay as they are.

The program on the board was optimized. The second run does not have to be the same file: another build of the same source is good enough if it sends exactly the bytes of the recording, and that is checked. So here the second run uses a build with `-O0`, where a line does its own work.

**The programs.** Seeds 101 to 200, built for the board by the same rule as in part 1. Truth, score and control are the same. I developed this with the seeds 1003 and 1023.

**Prediction.** 97% to 99% right, "I do not know" for less than 2%, and the control 100 of 100.

```bash
python3 demos/author/random/exam.py --second=-O0 --seeds 101-200 --save demos/author/random/results-second.json
```

## Part 3: SPI and UART, and the Chip Only Listens

The same kind of program, with the bytes on SPI (seeds 201 to 220) and on UART (seeds 221 to 240). The chip runs `programs/spi_target` or `programs/uart_rx`, drives no wire and stops nobody. Each value is two bytes on the wire, its number and then the value. Only the second one is scored. `RECEIVE` computes here, because nothing answers. The second run uses a build with `-O0`. I developed this with the seeds 2001 to 2003.

**Prediction.** 97% to 99% right for both, and the control 40 of 40.

```bash
python3 demos/author/random/exam.py --bus spi --second=-O0 --seeds 201-220 --save demos/author/random/results-spi.json
python3 demos/author/random/exam.py --bus uart --second=-O0 --seeds 221-240 --save demos/author/random/results-uart.json
```
