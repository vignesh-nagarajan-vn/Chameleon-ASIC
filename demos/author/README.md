# Who Computed This Byte?

The call stack shows who **sent** a byte. Often the mistake was made earlier, in another function that has returned since. In the exam with [20 bugs of Zephyr](../real-bugs/README.md), the repaired code was on the call stack in 14 of 18 cases. In the other four, the wrong value had been worked out before.

`rewind` goes on from there. It answers with a short chain, from the wire backwards:

```text
sent 0x08 at bma4xx_i2c.c:69, in bma4xx_i2c_write_reg
...
computed and stored 0x30 at bma4xx.c:193, in bma4xx_attr_set_bwp
the number 0x03 at app.c:12, in call
```

## How It Works

**The wire is the recording.** What a driver does depends on what it reads. All of that went over the bus, and the chip wrote it down. So nothing has to be recorded inside of the processor.

1. The program runs again, on the host, in a [simulator of its processor](cpu.py). What it reads from the bus comes [from the recording](wire.py).
2. This second run has to send exactly the bytes of the recording. If one is different, the answer is "I do not know", with the byte where they part.
3. In the second run every instruction is known. The wrong byte is followed backwards, from the pin to the register, to the memory, to the instruction that made the value ([`slice.py`](slice.py)). It goes bit by bit: with the right value known, only the wrong bits are followed.
4. The instructions become lines of C, through the debug information. Tables and constants lead to the line where they stand.

**The second run may use another build of the same source.** An optimized program has lines that do nothing any more, because the compiler worked the value out itself. A build with `-O0` still has them. Whether it may stand in for the program that ran is decided by step 2.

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

It needs `pyelftools`. The ELF file needs debug information.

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
| SPI, only listening | 20 | **0 of 740** | 740 | 0 | 20 of 20 |
<!-- end -->

The true line is never on the call stack here. The programs are made that way, so this does not say anything about the debugger.

## Bugs That Others Made

<!-- bugs -->
Not run yet.
<!-- end -->

## What It Does Not Do

- **Inputs that are not on a recorded wire.** A button, an ADC, a second bus, a random number: the second run does not have them. Then it usually sends something else, and the answer is "I do not know".
- **Interrupts whose moment matters, other threads and other cores.** The second run has one program and no interrupts.
- **Time.** The clock of the second run is not the one of the board. A program that sends how late it is sends something else here.
- **Hardware inside of the microcontroller.** The program here moves the pins itself. With a UART, SPI or I2C block, `cpu.py` needs a model of its registers. It has none.
- **Other processors.** It is RV32IMAC and nothing else.
- **Long programs.** It runs about a million instructions per second, keeps all of them, and gives up after 20 million.
- **Optimized code** without a second build: the compiler moves the computing to another line, or does it itself. The table shows how often.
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
