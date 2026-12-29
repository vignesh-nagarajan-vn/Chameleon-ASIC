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

## Results

<!-- results -->
**Linux and GDB**, the last of 3 runs, at 60 MHz:

| Test | p41 | p43 | p44 | p46 | p47 |
| --- | --- | --- | --- | --- | --- |
| self-test | pass | pass | pass | pass | pass |
| clock rate | pass | pass | pass | pass | pass |
| serial | pass | pass | pass | pass | pass |
| eeprom | pass | pass | pass | pass | pass |
| clock | pass | pass | pass | pass | pass |
| thermometer | pass | pass | pass | pass | pass |
| expander | pass | pass | pass | pass | pass |
| onewire | pass | pass | pass | pass | pass |
| humidity | pass | pass | pass | pass | pass |
| infrared | pass | pass | pass | pass | pass |
| flash | pass | **fail** | pass | pass | pass |
| gdb-i2c | pass | pass | pass | pass | pass |
| gdb-history | pass | pass | pass | pass | pass |
| gdb-serial | pass | pass | pass | pass | pass |

All runs, with the tests that failed:

| Run | Passed | Failed |
| --- | --- | --- |
| 1 | 40 of 44 on 4 boards | expander on p41, clock on p44, expander on p44, expander on p46 |
| 2 | 44 of 44 on 4 boards | none |
| 3 | 69 of 70 on 5 boards | flash on p43 |

**Replay.** Every clock of a recording is compared, on all 24 output bits:

| Group | Recordings | No difference | p41 | p43 | p44 | p46 | p47 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Sealed | 37 | 37 | 37 | 37 | 37 | 0 | 37 |
| Draw | 75 | 75 | 75 | 75 | 75 | 0 | 75 |
| Base | 48 | 48 | 48 | 48 | 48 | 0 | 48 |
| Random | 927 | 927 | 927 | 927 | 927 | 0 | 927 |
| Recordings | 418 | 418 | 418 | 418 | 418 | 313 | 418 |
| **Together** | **1505** | **1505** | **1505** | **1505** | **1505** | **313** | **1505** |

The columns of the boards say how many recordings each one played. Together they compared 33,869,885,664 clocks, and none differs. The 418 recordings of devices come from 416 files, because one long file is in two parts and one is there a second time with repaired pulses. The boards also got 2,040 recordings with one planted error, and reported every one at the right clock.
<!-- end of results -->

## Run it

```bash
fpga/acorn/build.sh sim          # the same host program on a Verilator model of all this
CHAMHOST=~/.cache/chameleon/acorn/sim python3 fpga/acorn/pi/selftest.py
fpga/acorn/build.sh              # lists the steps of the real build
```
