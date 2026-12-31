# The chip on real FPGA boards

The frozen chip (`src/chameleon.v`, tag `rtl-freeze-2`) on SQRL Acorn CLE-215+ cards. They are
M.2 cards with a Xilinx Artix-7 200T, each in its own Raspberry Pi 5, and
[fpgas.online](https://fpgas.online/) lends them to anybody over the internet. Four wires go
from the header of the Pi to pins of the FPGA. The tools are free: Yosys, nextpnr-xilinx and
Project X-Ray, in the workflow `fpga acorn`.

`hw/` and `src/` do not change for this. [top.v](top.v) puts the chip into the FPGA with a clock
and two ways to use it:

- **Live.** The four wires go to any four pins of the chip. The host port of the chip is driven
  through JTAG, so the wires stay free for the protocol. The Pi is the other end, with the
  drivers of its own Linux kernel.
- **Replay.** A recording of all 24 pins of a simulation is played into the chip. On every clock
  all 24 output bits (8 outputs, 8 bidirectional pins and their 8 directions) are compared.

## What counts, written before the first board was touched

This part was pushed before the chip was loaded into any board. Results go below it, also the
bad ones.

**1. Self-test.** `bringup/selftest/selftest.py`, the self-test for the fabricated chip, runs
unchanged. A board passes if every line says PASS.

**2. Linux drivers** ([pi/drivers.py](pi/drivers.py)). A stock kernel driver of the Pi talks over
the wires to a program of `programs/`. The values are random, from the seed 20270118.

| Test | Driver | Passes if |
| --- | --- | --- |
| serial | `pl011` | Random bytes go out on one wire and come back on the other, all of them, at 9600, 115200, 230400 and 460800 baud |
| eeprom | `at24` | Linux reads the 256 bytes in the chip, writes 256 others, and reads those |
| clock | `rtc-ds1307` | Linux sets the time, and 3 seconds later reads a time that is at most 1.1 s off |
| thermometer | `lm75` | Linux reads the exact temperature, and the limit it sets arrives |
| expander | `pca953x` | Linux reads eight inputs and sets four outputs |
| onewire | `w1_therm` | Linux finds the ROM code by its search. At least 4 of 5 readings have a good CRC, and each of those is right |
| humidity | `dht11` | At least 5 of 10 readings arrive, and each of those is right. Linux times this bus in software and misses some |
| infrared | `gpio-ir-recv` | Linux decodes four keys each of NEC, RC-5, RC-6 and Sony |
| flash | `spi-nor` | Linux finds the flash memory by its ID and reads the 256 bytes in the chip |

**3. GDB on a live bus** ([pi/debug.py](pi/debug.py)).

- `i2c`: GDB stops the bus while `at24` reads, and changes a byte. Linux gets the new byte, the
  memory keeps the old one, and the next read is right.
- `history`: GDB stops at a wrong byte and goes back to the write that put it there.
- `serial`: a shell gets a command over a serial line. GDB turns `rm -rf` into `ls -rl` on the wire.

**4. Replay.** The recordings come from the workflow `fpga pins`. Each one was first judged by its
own bench in simulation, and only those that passed there are played.

| Group | What |
| --- | --- |
| Sealed | The 37 test modules of the sealed protocols |
| Draw | The test modules of the public draw |
| Base | The other test modules of the chip |
| Random | The 927 random protocols that passed in simulation |
| Recordings | The 416 recordings of real devices |

A recording passes on a board if every clock of it was compared and none differs. A protocol or
module passes if all its recordings pass. A difference stays in the table, with the first clock
where it happened, also if a second run is good.

**Control.** Before and after the replay each board gets 20 recordings with one output bit
changed at a random place. The board has to report each of them, at that clock. If it misses
one, the replay of that board does not count.

**5. Boards.** Every board that is free gets the self-test, the drivers, and the sealed group. The
rest of the replay is divided between them. The clock is 60 MHz, the clock of the chip. If a board
fails at 60 MHz, that is a result too, and a lower clock is a separate row.

**What this cannot show.** An FPGA is not the fabricated chip. A replay shows that the hardware
does what the simulation did, clock for clock. It is not a meeting with 416 real devices.
The devices of parts 2 and 3 are played by the chip, and the computer at the other end is one
Raspberry Pi.

## What counts for the lines of C, written before its run

This test was added on the same day, after the results of parts 1 to 4 were known. These rules
were pushed before the programs below ran on any board. The test was made with the seeds 1001 to
1040, which do not count.

The big claim of this project is that a byte on a wire leads to the line of C that sent it. Here
the wire is real and the program is a process of Linux ([pi/who.py](pi/who.py)):

- A seed makes a random C program, by the generator of
  [demos/wire-to-code/lines](../../demos/wire-to-code/lines/randomc.py). It is compiled for the Pi
  with -O0, -Og, -Os or -O2, and talks to the bus through the I2C driver of Linux.
- The chip is in the middle of the bus. Behind it an EEPROM and a thermometer answer. The chip
  plays them too, on two more engines.
- Two other processes read the thermometer all the time. They are there to be blamed wrongly.
- One GDB is connected to the bus. It stops at the byte, and the chip holds the clock line. So the
  process that sent the byte is still inside its system call. `monitor who` finds that process, a
  second GDB attaches to it, and its call stack is read.
- The truth comes from a build of the same program in which the C compiler writes down its own
  line numbers. The debugger and the chip do not see it.

**The run.** Seeds 1 to 200, 50 on each of four boards, and five random bytes of each program. A
byte that the other two processes read as well (register 0 of the thermometer) is not picked. Each
byte is counted three times: the right process, the right line, and the whole call stack. A byte
where GDB does not stop, or stops at another one, is a miss in all three. There is one run. If a
board breaks off, its missing bytes are misses.

**A miss that is expected.** The chip keeps the register position of one device. A program can
send the address in one transfer and read in the next. If another process uses another device in
between, the chip does not know the address of the read, and GDB does not stop
([i2c_break](../../programs/i2c_break/README.md)).

## What counts for the second run of that test, written before it

The first run had 56 bytes at which GDB did not stop, all from the expected miss above. The
hardware is frozen, so the program in the chip was changed: with `wirebreak.positions` it keeps the
register position of each of the 128 addresses, in 160 more words of its memory
([i2c_break](../../programs/i2c_break/README.md)). While it was made, 28 of the programs with such
misses ran again. GDB found the line of all 140 bytes, but those programs were chosen, so they do
not count.

**The run.** The rules of the first run, with new programs: seeds 201 to 400, 40 on each of five
boards, five random bytes of each. No board has run any of them when this is pushed. There is one
run. The first run stays on this page, and the numbers of the two are never added together.

## What counts for Modbus and for keys from Linux, written before their run

These two tests were added last, after all the results below them were known. They had already
passed when this rule was pushed: with the seeds `dev1` to `dev3` on p47, and with the seed
20270118 on p41, p43 and p47 (a quarter of the size). None of that counts. The run that
counts has a new seed and is larger.

The programs were written for the sealed list, after the freeze and before any board. They do not
change for this. The software at the other end is not ours ([pi/sealed.py](pi/sealed.py)):

| Test | Other end | Passes if |
| --- | --- | --- |
| modbus | `pymodbus` on the serial port of the Pi | The chip is a server with 200 registers. 100 requests at 9600 baud and 100 at 19200: single and multiple writes, reads, and reads of registers that do not exist. Every answer is right, the registers are right after every write, and the chip reports no bad frame |
| remote | `ir-ctl` with the kernel driver `gpio-ir-tx` | Linux sends 16 random keys each of NEC, RC-5, RC-6 and Sony, without the carrier. The chip reads every one |

**The run.** One run on each of four boards, with the seed 20270116. One wrong answer or key fails
the test on that board.

## What counts for the memory on the card, written before its first run

In all tests above the chip plays the devices. But each card has a real one: the flash memory from
which its FPGA starts, a part of Spansion's S25FL family. This is the first time that the chip meets a part that
somebody else made.

- A second build ([top.v](top.v) with the macro `FLASH`) puts that memory on four pins of the chip. The
  chip itself is the same frozen file. No bitstream of this build exists yet as this is written.
- The chip runs [spi_stream](../../programs/spi_controller/README.md), which was written before the
  freeze of the hardware and does not change for this. The host is [pi/flash.py](pi/flash.py).
- The truth is what openFPGALoader reads from the same memory with a bitstream of its own.

**Nothing may write to it**, because the boards are borrowed. The host only sends commands that read. A guard
in the FPGA also stops the clock before the last bit of any other command. In simulation it stopped 16 of
16, and without it the same check failed.

**A board passes if**, at 1 MHz and at 5 MHz, the chip reads the maker and type that openFPGALoader
reports, and 100 of 100 random pieces of 1 to 128 bytes are the same as in the first 64 KB that
openFPGALoader read. The seed is 20270118. The answer to "read SFDP", the table in which such a
memory describes itself, is printed and does not count, because not every type has one. There is one run on each board. If the first board shows a
mistake in this test, not in the chip, it is corrected and that is written down here.

## What counts for learning from a real wire, written before its number

[docs/learning](../../docs/learning/README.md) is the hardest test of this project: a public random
number invents 1,000 protocols, the chip hears each one without its data sheet, a learner on
the host works out the rules, and then the chip has to speak. All of that was simulation. Here
is the same exam over two real wires.

**The other end.** The Raspberry Pi is the inventor and the judge. The programmable part of its I/O
chip plays the edges on one wire, in steps of 5 ns, and records the answer on the other
([wave.c](pi/wave.c)). It has its own crystal, so the two sides share no clock. In the simulation both
were one program.

**The exam** is sections 1 to 3 of that page, and its code runs unchanged: the traffic, the learner, the
compiler, the judge and the controls. The sender's clock is still off by up to 0.5 %, and each edge
moves by up to 5 % of a chip. Four things around it are different ([learn.py](pi/learn.py)):

- The host sits behind the JTAG port and is slower. So the line rests for 150 ms after each pair of
  frames and not 7.5 ms, and in the exam for 20 ms and not 1 ms.
- [The recorder](pi/learn/record.cham) of the chip stops by itself after about 1,000 edges, and the
  host reads them in the rest.
- The glitch filter of the chip is on, 4 clocks, as in the other tests here.
- The learner runs on the Pi, on three of its cores.

**The number.** drand quicknet, round **35243092**, due on 2026-12-29 at 08:24:00 UTC. This text is
pushed before that. Protocol `i` comes from it as on the other page, for `i` from 1 to 1,000.

**The run.** 200 protocols on each of five boards: p41 has 1 to 200, then p43, p44, p46 and p47.

- The result is Learned out of 1,000, next to gave up, wrong and refused.
- The Pi records its own wire too. If that shows that the Pi did not send what it should, the step
  is done again, at most three times, and the page says how often. After that it counts as wrong.
- Each board has 80 minutes. What it has not finished then counts as wrong. There is one run.
- The controls are for the first 10 of every 50, if they were learned. The exam has to notice each.
- The same 1,000 protocols go through the simulation too, by the workflow that ran the first 1,000.
  That shows which misses come from the wire and which from the learner.

**Known before the number.** The test was made with the keys `dev` and `rehearsal-wire-1`, on all five
boards. In the rehearsal 138 of the first 160 were learned. The simulation had finished 87 of these
when this was written, and says the same in every case, also why the 11 others failed. So about 870
of 1,000 are expected. A few protocols keep the learner busy for many minutes, here and in the
simulation.

## Results

2026-12-28, with the bitstream `bf8c8df8` (run [52422326457](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52422326457),
seed 18). Its timing report says 61.4 MHz, and it runs at 60 MHz. The program SRAM of
the chip is a block memory of the FPGA here. In a replay the clock of the chip stands still while the
next part of a recording is loaded. The chip cannot see that, and every clock that runs is compared. The tables are written by
[results.py](results.py) from what the boards said ([results/](results)). Everything was first played with an
earlier build (`5cae0657`), on the fifth board only in part, and no clock differed there either
([results/first/replay](results/first/replay)). The memory of the card needs the other build, `ae1df612`
(run [52433427547](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52433427547), seed 38, 61.9 MHz).

<!-- results -->
**In numbers:** 5 boards, and 12,203 recorded runs on them.

| Kind of run | Runs |
| --- | --- |
| Recordings played, 1,505 on each board | 7,525 |
| Recordings with one planted error, to see that a board notices | 2,400 |
| Tests with Linux, GDB and the self-test | 458 |
| Random C programs, traced from the wire to a line | 800 |
| Invented protocols to learn from the wire | 1,000 |
| Tests with the flash memory, `pymodbus` and `ir-ctl` | 20 |
| **Together** | **12,203** |

Rehearsals and the first build are not in it. The kinds are very different, so the sum says how much was run and not how well it went. The results follow.

**Linux and GDB**, run 6 of 7, the last one in which Linux had the pins of every board, at 60 MHz:

| Test | p41 | p43 | p44 | p46 | p47 |
| --- | --- | --- | --- | --- | --- |
| self-test | pass | pass | pass | pass | pass |
| serial | pass | pass | pass | pass | pass |
| eeprom | pass | pass | pass | pass | pass |
| clock | pass | pass | pass | pass | pass |
| thermometer | pass | pass | pass | pass | pass |
| expander | pass | pass | pass | pass | pass |
| onewire | pass | pass | pass | pass | pass |
| humidity | pass | pass | pass | pass | pass |
| infrared | pass | pass | pass | pass | pass |
| flash | pass | pass | pass | pass | pass |
| gdb-i2c | pass | pass | pass | pass | pass |
| gdb-history | pass | pass | pass | pass | pass |
| gdb-serial | pass | pass | pass | pass | pass |
| gdb-process | pass | pass | pass | pass | pass |

All runs, with the tests that failed:

| Run | Passed | Failed |
| --- | --- | --- |
| 1 | 40 of 44 on 4 boards | expander on p41, clock on p44, expander on p44, expander on p46 |
| 2 | 44 of 44 on 4 boards | none |
| 3 | 69 of 70 on 5 boards | flash on p43 |
| 4 | 60 of 60 on 4 boards | none |
| 5 | 55 of 56 on 4 boards | serial on p47 |
| 6 | 70 of 70 on 5 boards | none |
| 7 | 60 of 70 on 5 boards | clock on p41, thermometer on p41, expander on p41, onewire on p41, humidity on p41, infrared on p41, flash on p41, gdb-i2c on p41, gdb-history on p41, gdb-process on p41 (Linux did not get the pins there, [below](#what-went-wrong-on-the-way)) |

**Replay.** Every clock of a recording is compared, on all 24 output bits:

| Group | Recordings | No difference | p41 | p43 | p44 | p46 | p47 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Sealed | 37 | 37 | 37 | 37 | 37 | 37 | 37 |
| Draw | 75 | 75 | 75 | 75 | 75 | 75 | 75 |
| Base | 48 | 48 | 48 | 48 | 48 | 48 | 48 |
| Random | 927 | 927 | 927 | 927 | 927 | 927 | 927 |
| Recordings | 418 | 418 | 418 | 418 | 418 | 418 | 418 |
| **Together** | **1505** | **1505** | **1505** | **1505** | **1505** | **1505** | **1505** |

The columns of the boards say how many recordings each one played. Together they compared 37,351,569,840 clocks, and none differs. The 418 recordings of devices come from 416 files, because one long file is in two parts and one is there a second time with repaired pulses. The boards also got 2,400 recordings with one planted error, and reported every one at the right clock.

**The flash memory of the card**, a real part. Right pieces of 100:

| Speed | Maker and type | p41 | p43 | p44 | p46 | p47 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 MHz | `010219` | 100 | 100 | 100 | 100 | 100 |
| 5 MHz | `010219` | 100 | 100 | 100 | 100 | 100 |

Together 1000 of 1000 pieces, 61,885 bytes, are what openFPGALoader read.

**Modbus and keys from Linux:**

| Test | What | p41 | p43 | p44 | p46 | p47 |
| --- | --- | --- | --- | --- | --- | --- |
| modbus | 1000 requests of `pymodbus` answered | pass | pass | pass | pass | pass |
| remote | 320 infrared keys of `ir-ctl` read | pass | pass | pass | pass | pass |

**From a byte to the line of C, on Linux**, the first run:

| Board | Programs | Bytes | Right process | Right line | Whole call stack |
| --- | --- | --- | --- | --- | --- |
| p41 | 50 | 250 | 239 | 239 | 232 |
| p43 | 50 | 250 | 233 | 231 | 229 |
| p44 | 50 | 250 | 231 | 231 | 225 |
| p47 | 50 | 250 | 241 | 241 | 238 |
| **Together** | 200 | 1000 | 944 | 942 | 924 |

**From a byte to the line of C, on Linux**, the second run, with a register position for each device:

| Board | Programs | Bytes | Right process | Right line | Whole call stack |
| --- | --- | --- | --- | --- | --- |
| p41 | 40 | 200 | 200 | 200 | 192 |
| p43 | 40 | 200 | 200 | 200 | 200 |
| p44 | 40 | 200 | 200 | 200 | 197 |
| p46 | 40 | 200 | 200 | 200 | 197 |
| p47 | 40 | 200 | 200 | 200 | 199 |
| **Together** | 200 | 1000 | 1000 | 1000 | 985 |

**The programs that were repaired later**, by [rules of their own](again/README.md):

| Board | The tests of `all.sh` | GDB on I2C and `humidity`, ten times each |
| --- | --- | --- |
| p47 | 14 of 14 | 30 of 30 |

| From a byte to the line of C | Programs | Bytes | Right process | Right line | Whole call stack |
| --- | --- | --- | --- | --- | --- |
| compiled as before | 200 | 1000 | 1000 | 998 | 984 |
| compiled so that every call stays | 200 | 1000 | 1000 | 1000 | 1000 |

### Learning from a real wire

**Learning 1,000 invented protocols from a real wire.** Learned: **859**. The learner gave up on 69, 14 are wrong, and the compiler refuses 58. The simulation learned 864 of the same ones ([run 52481170824](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52481170824)). Randomness of round 35243092: `97029c86a195cef7e6d942a32de0af68e97f4efb9c8abcf76cbbc6ea2c325ac9`.

| Board | Learned | Gave up | Wrong | Refused | Of |
| --- | --- | --- | --- | --- | --- |
| p41 | 177 | 7 | 3 | 13 | 200 |
| p43 | 165 | 17 | 4 | 14 | 200 |
| p44 | 174 | 15 | 1 | 10 | 200 |
| p46 | 171 | 14 | 5 | 10 | 200 |
| p47 | 172 | 16 | 1 | 11 | 200 |
| **Together** | **859** | **69** | **14** | **58** | **1,000** |

| Line code | Of | Learned on the boards | Learned in the simulation |
| --- | --- | --- | --- |
| NRZ | 105 | 97 | 97 |
| NRZI | 101 | 85 | 85 |
| Manchester | 83 | 81 | 81 |
| Biphase | 81 | 75 | 75 |
| Miller | 48 | 45 | 47 |
| Two pulses | 225 | 195 | 198 |
| Random state machine | 198 | 190 | 190 |
| Random block code | 159 | 91 | 91 |

The boards and the simulation end the same way for **994 of 1,000** protocols. The others:

| Protocol | On the board | In the simulation |
| --- | --- | --- |
| 14, p41 | wrong: the inventor refuses a frame | learned |
| 402, p44 | gave up: a code with more than four words, and nothing tells what they mean | learned |
| 420, p44 | gave up: no line code and no fields that explain the recording | learned |
| 516, p44 | gave up: hearing: the runs are no multiples of one time | learned |
| 609, p46 | refused: speed: 30 chips would wait in the lane of the receiver | gave up: a code with more than four words, and nothing tells what they mean |
| 921, p47 | wrong: the chip reports 7 frames, the inventor 8 | learned |

- **Controls.** With one detail of the learned sheet changed the exam failed 168 of 168 times, and with the sheet of another protocol 168 of 168 times.
- **Damaged frames of the chip.** One payload bit was inverted in each frame that it had sent. Of the 3,076 frames with a check, the inventor refused 3,006. In the others the check does not notice that bit.
- **No check.** For 84 of the 859 learned protocols no check covers the damage in the frames that the chip heard, so the inventor accepts them too. That half of the exam shows nothing there.
- **Done again because of the Pi:** 4 times, and never more than 1 for one protocol.
- **Edges** that the chip timed on the real wire: 3,763,022.
<!-- end of results -->

### The first real part

The chip read a memory that somebody else made, on the first try, on all five boards. About a third of
the bytes there are not zero. Of the 200 pieces that each board read, 189 hold more than one value,
so they could not be right by luck. All five cards hold the same 64 KB. The answer to "read
SFDP" was all zeros, so this part seems to have no such table.

This is one kind of part, reached by a few short traces, and the chip only read from it.

### Programs that changed after these runs

The runs on this page are from 2026-12-28 and 29, apart from those with [the repaired programs](again/RESULTS.md). On 2026-12-30 six programs were repaired, because tests with
[slow wires](../../docs/slow-wires.md) showed faults in them
([FV-85 to FV-90](../../docs/firmware-verification.md#slow-wires)). The other numbers on this page are those of the
programs as they were. **Two of the six have run on one board since** ([results](again/RESULTS.md)), `i2c_break` and `am230x_sensor`:
in `gdb-i2c`, `gdb-history`, `gdb-process`, `humidity` and 400 C programs. The 13 recordings that use the six were made again from the repaired programs
and replayed on one board, without a difference ([rules and result](../debugger/again/README.md)). They are not in the counts of this page. These older runs used one of the six:

| Runs | Program | How many |
| --- | --- | --- |
| GDB on I2C: `gdb-i2c`, `gdb-history`, `gdb-process`, and the thermostat above | `i2c_break` | 64 of the 414 tests |
| From a byte to the line of C, both runs, 942 and 1,000 of 1,000 | `i2c_break` | all 400 programs |
| The Linux test `humidity` | `am230x_sensor` | 31 of the 414 tests |
| Replays of the chip tests of `cec`, `lin`, `am230x` and `sle44xx`, all four from the sealed list | `cec_rx`, `lin_node`, `am230x_sensor`, `sle44xx_reader` | 4 recordings on each board |
| Replays of the chip tests of `ps2` (two), `i2c_break` and `uart_break` | `ps2_device`, `i2c_break` | 4 recordings on each board |
| Replays of recordings of real CEC devices | `cec_rx` | 5 recordings on each board |

Together the replays are 65 of 7,525, and 39 of the 2,400 with a planted error. A replay compares the board with the
simulation of the same program, so what it says about the hardware does not depend on the repair. The learning,
the 927 random protocols, the flash memory, Modbus, the infrared keys and the other Linux tests used none of the six.

### What the 58 misses are

All 58 have the cause that was expected. In 54, the program reads without a register number, after
another process has used the thermometer. The chip then shows the byte with an unknown address, and
GDB does not stop. In the other four such a read came earlier in the same program. It was not
counted, so GDB waited for one byte too many at that address. **GDB never named another process.**
When it stopped, it named the right line 942 of 944 times.

### The second run

The limit behind these misses was in the program, not in the hardware. So the program got a table
with a register position for each device, and the rule for a second run was pushed (commit
`c5e6fb9`) before the run. **GDB stopped at all 1,000 bytes of 200 new programs and named the
right process and the right line each time.** In 15 bytes a call is missing further up the stack. All
15 are in programs built with -O2 or -Os, where the compiler removes calls.

The test is the same one, by the same author, and the cause was known when the program was
changed. So this run shows that the cause was the right one. The first run shows what the test
found before anybody had seen it, and it stays the number to judge that by.

### The six protocols that differ

The simulation learned 5 protocols more, and 6 ended in another way. After the run I looked at each,
on its own board ([outputs](results/learn/after)). **Nothing here changes the count.**

- **14 and 609 come out the same each time,** in 5 of 5 more runs. The chip had heard other frames there than in the
  simulation. The recorder for the boards stops after about 1,000 edges, and in protocol 14 one
  pair of frames has more. So it heard 12 frames, and the simulated chip heard 24.
- **402, 420 and 516 were learned in 5 of 5 more runs,** all on p44. There the host's fast way to read
  the memory of the chip over JTAG gives a wrong word about once in a million: one of 277,018 edges
  that were compared with the truth, and one of 1,085,000 words of a fixed pattern. Four other
  boards had none in 5.5 million. One wrong time is enough for the learner to give up. So this is
  probably a fault of my way to read the chip, and not of the wire or the chip. The slower way to read
  had none in 170,000 words on that board, which is too few to say that it has none.
- **921 was learned in 14 of 14 more runs.** In the run that counts, the host saw 7 of the 8 frames. I do not know why.

### A thermostat on a real wire

`who.py thermostat` is the bug of [wire-to-code](../../demos/wire-to-code/README.md), in
[the program](../../demos/wire-to-code/zephyr/thermostat.c) that was written for Zephyr. Here it is
a process of Linux. Its limit is 80, and then something writes 21 over it. From board p47, shortened:

```text
GDB on the bus
(gdb) awatch *(unsigned char *) 0x500018 if *(unsigned char *) 0x500018 == 21
(gdb) continue
Old value = 80 'P'
New value = 21 '\025'
(gdb) monitor here
on the live bus, byte 76 of 76: write 0x500018, 21
(gdb) monitor who
process 13684 (thermostat). The byte goes on when a debugger has attached.

GDB on process 13684
(gdb) backtrace
#0  __GI___ioctl (request=1799) at ioctl.c:36
#1  i2c_transfer (count=2) at linux.c:50
#2  i2c_burst_write (to=80, start=29, n=4) at i2c.h:38
#3  save_reading (degrees=<optimized out>) at thermostat.c:30
#4  main () at thermostat.c:48
30              i2c_burst_write(bus, EEPROM, READING, reading, sizeof(reading));
reading = "\031\t)\025"
```

Four bytes go to address 29. The EEPROM writes in pages of 8, so the fourth one lands on 24, where
the limit is.

### What went wrong on the way

- **A fault in a program.** Four tests of the first run failed on the expander and the clock. SDA
  has a weak pull-up and needs 0.4 us to rise. `i2c_target` let SCL go 0.13 us after it, so Linux
  read 0xFF. No simulation had shown that. It is
  [FV-84](../../docs/firmware-verification.md#a-real-wire), and it is fixed.
- **Noise on one board.** The wires of p43 have short spikes. Without the glitch filter of the chip
  6 of 24 reads of the EEPROM were wrong, and with it none. The first flash test there failed too
  (run 3). The wires of the flash have had the filter since then.
- **Lost bytes that were not the chip's.** In run 5 the serial test failed on p47: 15 of 8,192 bytes
  at 230,400 baud were missing. The chip had not received them. So [loopback.py](pi/loopback.py) sent
  bytes through the loopback inside the Pi's own serial port, with no chip and no wire. The same
  15 bytes got lost there in 10 runs, on all four boards ([output](results/loopback)). Linux counts no error.
  The test keeps its rule, and it fails about once in 700 tries.
- **Two faults of the free tools.** nextpnr-xilinx 0.8.2 left out the ninth bits of the block
  memories, and one address bit of another shape of them. They held the recordings, not the
  chip's program, and [top.v](top.v) avoids both shapes.
- **A fault in the recorder.** One recording, `test_sdcard_sd_chip`, differed in its last 4 clocks,
  first at clock 394,209, on two boards and in the simulated board. The simulator had stopped
  inside a step, and the last line was written twice. The recorder was fixed, and all recordings
  of that part were made again. The first result is in [results/first](results/first).
- **Board p46 was away for a while.** After a test that was killed with the clock line held low, a
  process hung in its kernel, and its Raspberry Pi did not come back from a restart. It came back
  by itself later that day, in time for the last tests. Since then the wires are let go before anything is stopped.
- **Pins that Linux did not hand over.** In run 7 the kernel of the Raspberry Pi of p41 gave two pins
  of the wires to no driver, so ten tests failed there. The other four boards passed everything.
- **A package that was not there.** The Pis of p44 and p46 had just restarted, so `pymodbus` could
  not be installed at once, and the Modbus test ended there before its first request. It ran after the
  list of packages was refreshed ([the first output](results/first/others)).

## Run it yourself

You need no board of your own. [fpgas.online](https://fpgas.online/) lends an Acorn with its
Raspberry Pi for free. Other people can log in to the same board, also during your claim. So first
see on its page, or with `fpgas-online status BOARD`, that nobody uses it. In a terminal on that Pi:

```bash
git clone --depth 1 https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC
bash Chameleon-ASIC/fpga/acorn/pi/all.sh
```

[all.sh](pi/all.sh) loads [the bitstream](chameleon.bit.xz) of the results above and runs parts 1 to 3
and the thermostat, 14 tests in about three minutes. It uses `sudo`, because the drivers belong
to Linux. Nothing is written to the flash memory of the card. If you stop it with Ctrl+C, it lets
go of the wires first.

`bash Chameleon-ASIC/fpga/acorn/pi/flash.sh` lets the chip read the flash memory of the card, in half
a minute. It puts [the other bitstream](chameleon-flash.bit.xz) into the FPGA, so run all.sh again before the rest.

`bash Chameleon-ASIC/fpga/acorn/pi/learn.sh WORD 10` invents ten protocols from any word that you
type. The chip hears each one on the wire and has to speak it. [learn.sh](pi/learn.sh) takes about two minutes, and
it loads the first bitstream by itself.

After all.sh, `cd Chameleon-ASIC/fpga/acorn/pi` and `sudo python3 who.py 1 2 3` for three of the random
programs. `sudo python3 sealed.py` runs the Modbus and infrared tests, if `python3-pymodbus` and
`v4l-utils` are installed. [replay.py](replay.py) plays the recordings, from a computer that reaches the Pi over ssh.

Without a board, on Linux with Verilator:

```bash
fpga/acorn/build.sh sim          # the same host program on a Verilator model of all this
CHAMHOST=~/.cache/chameleon/acorn/sim python3 fpga/acorn/pi/selftest.py
fpga/acorn/build.sh              # lists the steps of the real build
```
