# Who Computed This Byte?

The call stack shows who **sent** a byte. Often the mistake was made earlier, in another function that has returned since. In the exam with [20 bugs of Zephyr](../real-bugs/README.md), the repaired code was on the call stack in 14 of 18 cases. In the other four, the wrong value had been worked out before.

![The call stack shows who sends the byte. The way back finds the table that it came from](../../docs/images/who-computed.svg)

`rewind` goes on from there. It answers with a short chain, from the wire backwards:

```text
sent 0x08 at bma4xx_i2c.c:69, in bma4xx_i2c_write_reg
...
computed and stored 0x30 at bma4xx.c:193, in bma4xx_attr_set_bwp
the number 0x03 at app.c:12, in call
```

## How It Works

**The wire is the recording.** What a simple driver does depends on what it reads from its device. That went over the bus, and the chip wrote it down. Anything else that it reads is a [limit](#what-it-does-not-do). So nothing has to be recorded inside of the processor.

1. The program runs again, on the host, in a [simulator of its processor](cpu.py). What it reads from the bus comes [from the recording](wire.py).
2. This second run has to send exactly the bytes of the recording. If one is different, the answer is "I do not know", with the byte where they part.
3. In the second run every instruction is known. The wrong byte is followed backwards, from the pin to the register, to the memory, to the instruction that made the value ([`slice.py`](slice.py)). It goes bit by bit. If you say which value was right, only the wrong bits are followed: with 0x4F on the wire and 0x66 expected, bits 0, 3 and 5.
4. The instructions become lines of C, through the debug information. Tables and constants lead to the line where they stand.

**The second run may use another build of the same source.** An optimized program has lines that do nothing any more, because the compiler worked the value out itself. A build with `-O0` still has them. Step 2 decides whether it may stand in for the program that ran. That is a strong hint and no proof: two builds can send the same bytes for different reasons. With such a build 39 of 3,667 lines were still wrong.

## Use It

In GDB, after the chip has stopped the wire at a byte ([the debugger](../wire-to-code/README.md)):

```text
(gdb) monitor author            the chain behind this byte
(gdb) monitor author 0x38       the same, and only for the bits that should have been others
(gdb) monitor author register   why the byte went to this register
```

On a saved recording, without a board and without GDB:

```bash
python3 demos/author/rewind.py PROGRAM.elf trace.json              # the bytes, with numbers
python3 demos/author/rewind.py PROGRAM.elf trace.json 18 --right 0x38
```

It needs `pyelftools`. The ELF file is the program as the compiler writes it, and it needs debug information (`-g`).

## Random Programs

One function computes, another one sends later. The C compiler's own line numbers are the truth. The [rules and my predictions](rules.md) were pushed before each run. The rows are different exams and are not added up.

<!-- random -->
| Programs | How many | The line that computed the byte | I do not know | Wrong line | One changed byte noticed |
|---|---|---|---|---|---|
| I2C, the file that ran | 100 | **3510 of 3685** | 0 | 175 | 100 of 100 |
| of these, built with `-O0` | 25 | 885 of 893 | 0 | 8 | 25 of 25 |
| of these, built with `-Og` | 25 | 834 of 868 | 0 | 34 | 25 of 25 |
| of these, built with `-Os` | 25 | 897 of 962 | 0 | 65 | 25 of 25 |
| of these, built with `-O2` | 25 | 894 of 962 | 0 | 68 | 25 of 25 |
| I2C, a second build with `-O0` | 100 | **3628 of 3667** | 0 | 39 | 100 of 100 |
| SPI, only listening, first run | 20 | **0 of 740** | 740 | 0 | 20 of 20 |
| SPI, only listening, new seeds after a repair | 20 | **770 of 776** | 0 | 6 | 20 of 20 |
| UART, only listening | 20 | **799 of 813** | 0 | 14 | 20 of 20 |
<!-- end -->

The first run on SPI failed completely, by a mistake of mine that [the rules explain](rules.md#part-4-spi-once-more). The second one has other programs.

The true line is never on the call stack here. The programs are made that way, so this does not say anything about the debugger.

## Bugs That Others Made

24 bugs that were repaired in public, 15 in Zephyr and 9 in NuttX and esp-idf-lib. None was used here before. [One session made the list](exam/list.md) without seeing `rewind`, and [another one made the tool](exam/list.md#how-the-tool-is-asked) without running the list. Both were pushed before the run, and this is the first complete run. It is a simulation, as for the [first 20 bugs](../real-bugs/README.md). The chip stops the wire at the wrong byte, and the question is asked with the right byte known. I had predicted 20 of 24 for the chain.

<!-- bugs -->
| Where the repaired code is | Bugs | Of these, a changed line or the definition of a changed constant |
|---|---|---|
| The line that sent the byte | 6 of 24 | 3 |
| Anywhere on the call stack | 16 of 24 | 7 |
| **In the chain** | 23 of 24 | 19 |

In 7 bugs the chain has the repaired code and the call stack does not. The other way round: 0. "I do not know": 0.
A chain has 3 to 8 steps, half of them up to 7, and it names more lines than a call stack does. In 6 of the 23, the step that the fix changed is in a function that is nowhere on the call stack.

| Bug | Sent by | Call stack | Chain |
|---|---|---|---|
| [`bq27427`](https://github.com/zephyrproject-rtos/zephyr/commit/35608e295ddaa304077ef6457364c0e6daa7e711) | Elsewhere | Function | Line, step 2 of 7 |
| [`as6212`](https://github.com/zephyrproject-rtos/zephyr/commit/b921db6608bb779d16dba6b8b73b6c033f143cbb) | Elsewhere | Function | Function, step 6 of 8 |
| [`adxl345`](https://github.com/zephyrproject-rtos/zephyr/commit/f8416de09ea1cf24eaa21862c8c391641f786954) | Elsewhere | Elsewhere | Definition, step 6 of 7 |
| [`pcal6534`](https://github.com/zephyrproject-rtos/zephyr/commit/a1edfb41fd2f746ff1521bf9413ea28a43eba488) | Elsewhere | Elsewhere | Definition, step 2 of 5 |
| [`adp5585`](https://github.com/zephyrproject-rtos/zephyr/commit/c87900aa4090fac09a7592e222d58c2c55a1979c) | Line | Line | Line, step 1 of 8 |
| [`rx8130ce`](https://github.com/zephyrproject-rtos/zephyr/commit/467e15ddd3ea1c58c5f3f514480e63a04e58d5e3) | Function | Function | Line, step 2 of 5 |
| [`ds1307`](https://github.com/zephyrproject-rtos/zephyr/commit/a2e920cf968979ab634d9232ad39d36aefb96905) | Line | Line | Line, step 1 of 3 |
| [`rv3028`](https://github.com/zephyrproject-rtos/zephyr/commit/7ff72ee55e4a593c27d6d538165c618da1bc654e) | Elsewhere | Function | Line, step 2 of 7 |
| [`ads1119`](https://github.com/zephyrproject-rtos/zephyr/commit/ba90f160b9865530e6b8d66bbc23d024849a7c9c) | Elsewhere | Elsewhere | Definition, step 2 of 8 |
| [`bmi160`](https://github.com/zephyrproject-rtos/zephyr/commit/c743e727566cb7454583c1e657ff98ed2b36dbe1) | Elsewhere | Elsewhere | Definition, step 2 of 6 |
| [`max17055`](https://github.com/zephyrproject-rtos/zephyr/commit/22fbd73fab83a6f4f012221d00d4d445b1c5096e) | Elsewhere | Function | Line, step 3 of 6 |
| [`bmi08x_gyro`](https://github.com/zephyrproject-rtos/zephyr/commit/7b6b1328a0cb96fe313a5e2bfc57047471df236e) | Elsewhere | Elsewhere | Elsewhere |
| [`lp5012`](https://github.com/zephyrproject-rtos/zephyr/commit/ce674d90985560c4cba0d3539f08d70b58233598) | Elsewhere | Elsewhere | Line, step 7 of 8 |
| [`bq274xx_energy`](https://github.com/zephyrproject-rtos/zephyr/commit/71bd63d0071b0c136fcf23624fc9969447e8bc89) | Function | Function | Line, step 3 of 8 |
| [`lsm6dsl`](https://github.com/zephyrproject-rtos/zephyr/commit/38e81e38f92d1d3b55a65fb0df7fd2a0be99ac22) | Elsewhere | Line | Line, step 2 of 8 |
| [`nx_lis2mdl`](https://github.com/apache/nuttx/commit/31c7fa0bc996230023acb8b9cc6f63b540b0d627) | Elsewhere | Line | Line, step 4 of 8 |
| [`nx_mcp23x17`](https://github.com/apache/nuttx/commit/db50f0445ad281ed3b469961f530e80862a9a143) | Elsewhere | Line | Line, step 2 of 7 |
| [`nx_tca64xx`](https://github.com/apache/nuttx/commit/710bd199e5430d3786da050b2f74ec146c96c261) | Elsewhere | Elsewhere | Function, step 2 of 8 |
| [`nx_mpu60x0`](https://github.com/apache/nuttx/commit/e155af891a88c97fd27a7ea94ebf77bd9699d6f5) | Elsewhere | Elsewhere | Definition, step 2 of 8 |
| [`esp_ads111x_queue`](https://github.com/UncleRus/esp-idf-lib/commit/0c2302f648bf04bb326edf241aba9f544d8c2e7f) | Elsewhere | Definition | Definition, step 3 of 5 |
| [`esp_ads111x_start`](https://github.com/UncleRus/esp-idf-lib/commit/e17c1b4c97f438cf79d6583b45b4a4a22ea66c3e) | Elsewhere | Function | Function, step 3 of 7 |
| [`esp_pca9557`](https://github.com/UncleRus/esp-idf-lib/commit/0d33b08a2b6387242358e99332b51fdd1c0603d4) | Line | Line | Line, step 2 of 3 |
| [`esp_pcf8563`](https://github.com/UncleRus/esp-idf-lib/commit/523b0c40851b9e1b4d2dc8c365d96994dcef8917) | Function | Function | Function, step 4 of 8 |
| [`esp_ccs811`](https://github.com/UncleRus/esp-idf-lib/commit/f4fb6e18c4af6e4e621512ed04588da5e2c361f6) | Elsewhere | Function | Line, step 2 of 8 |
<!-- end -->

## From a Protocol That Was Just Invented

The same way back works when the wire speaks a protocol that the chip has only learned by listening. In a second run, 342 of 399 values led to the right line, and I had predicted more. The first run was spoiled by my bench, with 167 of 351 ([both runs](invented/README.md)).

## What It Does Not Do

- **Inputs that are not on a recorded wire.** A button, an ADC, a second bus, a random number: the second run does not have them. Then it usually sends something else, and the answer is "I do not know".
- **Interrupts whose moment matters, other threads and other cores.** The second run has one program and no interrupts.
- **Time.** The clock of the second run is not the one of the board. A program that sends how late it is sends something else here.
- **Hardware inside of the microcontroller.** The program here moves the pins itself. With a UART, SPI or I2C block, `cpu.py` needs a model of its registers. It has none.
- **Other processors.** It is RV32IMAC and nothing else.
- **Long programs.** It runs about a million instructions per second, keeps all of them, and gives up after 20 million.
- **Optimized code** without a second build: the compiler moves the computing to another line, or does it itself. The table shows how often.
- **A number that is only compared.** In `bmi08x_gyro`, the one miss, the configuration has a wrong number, and a loop compares it with a table. The chain has the table and the condition, and not the line where the number of the configuration stands.
- **It does not know what is right.** It says where a value came from, and not which step of the chain is the mistake.

## Where the Ideas Are From

Running a program again from a recording of its inputs, and following a value backwards through one run, are old and well known. I used these ideas, and wrote the code from the ideas and not from theirs:

- following a value backwards through one run: B. Korel and J. Laski, [Dynamic program slicing](https://doi.org/10.1016/0020-0190(88)90054-3), 1988, and H. Agrawal and J. Horgan, [Dynamic program slicing](https://doi.org/10.1145/93548.93576), 1990
- which branch decides about a line: J. Ferrante, K. Ottenstein and J. Warren, [The program dependence graph](https://doi.org/10.1145/24039.24041), 1987
- recording a run and repeating it: R. O'Callahan and others, [Engineering record and replay for deployability](https://arxiv.org/abs/1705.05937), 2017 (the debugger `rr`)
- asking a program why it did something: A. Ko and B. Myers, [Debugging reinvented](https://doi.org/10.1145/1368088.1368130), 2008

What I add is that the wire is the recording.

## Files

| File | What |
|---|---|
| [`rewind.py`](rewind.py) | The tool: the second run, the chain, the words |
| [`cpu.py`](cpu.py), [`slice.py`](slice.py), [`image.py`](image.py) | The processor, the way back, and what the ELF file says |
| [`wire.py`](wire.py) | Recordings of I2C, SPI and UART, and the bus of the second run |
| [`author.py`](author.py) | `monitor author` in the debugger |
| [`record.py`](record.py), [`random/listen.py`](random/listen.py) | Record a program on the simulated board |
| [`random/`](random) | The random programs, the exam and its results |
| [`rules.md`](rules.md), [`page.py`](page.py) | The rules from before the runs, and the tables of this page |
