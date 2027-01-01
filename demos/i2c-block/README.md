# When hardware moves the bytes

`demos/wire-to-code` stops an I2C bus at a byte, and GDB then shows the line of C that sent it. There, the program moves the two lines of the bus itself. Most products do not. They have an I2C controller in hardware, an operating system, interrupts and often DMA. When such a bus stops, the processor is busy with something else. Our pages said that the method ends there.

It does not have to. The processor has moved on, but the **caller** often has not. A driver whose call returns only when the transfer has ended keeps its caller inside that call. I looked at two drivers of Zephyr. `i2c_litex_litei2c.c` puts the calling thread to sleep, and `i2c_sifive.c` lets it ask in a loop. I made no survey. Code without an operating system that uses interrupts or DMA often has no thread that waits, and then this does not help. The chip holds the clock line, so the transfer cannot end, and the thread still sleeps inside its call. Its stack is the answer. This demo finds that thread.

All of it is a simulation: the Hardcaml chip, a RISC-V processor, two open I2C controllers in Verilog, a small DMA engine of mine and models of the devices. Two drivers are unmodified ones of Zephyr, one of them behind a lock of mine. The driver of the DMA engine is mine too. The kernel is the real one of Zephyr, with its scheduler, threads, timer and interrupts.

```
$ bash demos/i2c-block/run.sh scenes story
```

```
(gdb) watch *(unsigned char *) 0xc0500020            the limit in the EEPROM, a place on the bus
(gdb) reverse-continue
Thread logger_thread waits for the end of this transfer (sem_rx_ready). It sleeps.
(gdb) backtrace
#0  do_swap ...                                      the kernel
#5  i2c_litex_transfer ...                           the driver of Zephyr
#9  i2c_reg_write_byte ...
#10 log_reading (entry=2) at story.c                 the line with the bug
#11 logger ...
```

`monitor who` says more: who waits for this transfer, who holds the lock of the bus, and who stands behind that lock. Those threads want the bus and have nothing to do with this byte.

## How it finds the thread

1. The chip stops the bus at a byte and holds the clock line. The debugger halts the processor. That takes about 1.5 ms of bus time.
2. For a byte that is only recorded, the chip lets go at once. The processor stands still, so no thread moves on, and the debugger reads the kernel's memory after that. A DMA engine does not stand still. It can still write received bytes into a buffer, so a buffer that you print may be newer than the byte you look at. This is why the record works with a controller that has little patience. A stop that you see in GDB holds the wire longer.
3. `kernel.py` takes from the ELF file which semaphores and locks the I2C drivers in the program own. If the program has more than one I2C bus, it names nobody until you say which one the chip holds: `monitor bus NAME`. It reads over JTAG which threads wait for them. A thread that waits for the **end** of a transfer is the caller. Threads that wait for the **lock** are not.
4. If the driver polls, nobody waits for an end. Then the owner of the lock is the caller, and it runs, or it was interrupted.
5. The registers of a sleeping thread are in the kernel's memory. GDB gets those, so a plain `backtrace` shows the right stack.
6. If neither exists, the debugger says that no thread waits. It refuses in the cases that it recognizes: no thread that waits, more than one, a name that does not say what a semaphore is for, a worker of Zephyr, the middle of an interrupt or of a switch, and more than one bus. A case that it does not recognize can still give a wrong answer, such as the last call that became a jump.

OpenOCD 0.12 can list the threads of Zephyr on other processors. On RISC-V it refuses: "Could not find target in Zephyr compatibility list". A list would not say which thread a byte belongs to either.

## The three cases

| Case | Controller | Driver | What the caller does |
| --- | --- | --- | --- |
| `sleep` | LiteI2C | `i2c_litex_litei2c.c` of Zephyr, unchanged | sleeps on a semaphore, and an interrupt wakes it |
| `poll` | OpenCores I2C | `i2c_sifive.c` of Zephyr, unchanged, behind a lock of mine | asks the controller in a loop |
| `dma` | OpenCores I2C, fed by a small DMA engine of mine | mine | sleeps until the whole transfer is through |

## Random programs

Three random C programs run in three threads and share the bus. Each makes 3 to 5 data bytes. The C compiler on this computer says on which line each call stands. [rules.md](rules.md) has the rules, the seeds and my prediction. I pushed it before the first scored run, which began at 12:39 UTC on 2027-01-01. One program here means one seed, with its three threads.

<!-- random -->

| Case or optimization | Programs | Right line | Right call stack | Right thread | Wrong thread named | Wrong line, no warning | It said that it cannot tell | Register unknown | Stops backwards |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| polls | 20 | 237 of 248 | 237 of 248 | 238 of 248 | 0 | 0 | 11 | 1 | 20 of 20 |
| sleeps until an interrupt | 20 | 245 of 246 | 245 of 246 | 246 of 246 | 0 | 1 | 0 | 8 | 20 of 20 |
| DMA, sleeps until it is through | 20 | 237 of 237 | 237 of 237 | 237 of 237 | 0 | 0 | 0 | 8 | 18 of 20 |
| `-O0` | 15 | 180 of 186 | 180 of 186 | 180 of 186 | 0 | 0 | 6 | 3 | 15 of 15 |
| `-Og` | 15 | 171 of 174 | 171 of 174 | 172 of 174 | 0 | 0 | 3 | 3 | 13 of 15 |
| `-Os` | 15 | 186 of 187 | 186 of 187 | 187 of 187 | 0 | 1 | 0 | 0 | 15 of 15 |
| `-O2` | 15 | 182 of 184 | 182 of 184 | 182 of 184 | 0 | 0 | 2 | 11 | 15 of 15 |
| **all** | 60 | 719 of 731 | 719 of 731 | 721 of 731 | 0 | 1 | 11 | 17 | 58 of 60 |

Runs that ended with an error: none.

<!-- end -->

"Right line" is the line of the random program that made the I2C call. "Register unknown": the chip keeps one register pointer, the last it saw. A read without a pointer of its own, after the transfer of another thread, has no address. The line can still be right. These numbers are not added to those of `demos/wire-to-code` or of the boards.

**What I predicted, and what came out.** I said that the thread would be right for every byte. It was not: 10 bytes of the polling case got no answer, because the processor was in an interrupt each time the debugger looked. It said so and named nobody. For one more byte it named the right thread, and said that it was not sure and had no stack. I said that the line would be right for every byte at `-O0` and `-Og`. The same bytes broke that, 9 of them. I expected 95% at `-Os` and `-O2`, and more came out. One line there is wrong without a warning: the compiler had turned a last call into a jump, so the stack ends one function too early. I expected 55 of 60 stops backwards. The two that failed looked for an address that the chip did not know.

The run was stopped once by a restart of the computer, after 59 seeds. Seed 60 ran three hours later. 18 seconds after the first start I had stopped it to write the time of each seed into the file. No seed had ended by then.

**After a repair.** An interrupt leaves the registers of the thread on its stack, and the kernel knows where. The debugger now reads them there. I ran the six polling programs again that had lost bytes, and one more, and no others for lack of time. The first table stays the one that counts, because I knew these programs by then.

<!-- repaired -->

| Case or optimization | Programs | Right line | Right call stack | Right thread | Wrong thread named | Wrong line, no warning | It said that it cannot tell | Register unknown | Stops backwards |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **all** | 7 | 89 of 89 | 89 of 89 | 89 of 89 | 0 | 0 | 0 | 1 | 7 of 7 |

Runs that ended with an error: none.

<!-- end -->

## Scenes

`story` is a thermostat. One thread keeps a limit in an EEPROM, one logs temperatures next to it, and one counts hours in another EEPROM. The limit gets lost. `fixed` is the repaired program. In `let-go` the chip does not hold the byte, but the next one. Then most threads that the debugger names have to be wrong. It is still right when the next byte belongs to the same transfer. My first version of this control filed an answer under the wrong byte, and so it could look right. That was a fault of the control, and the debugger with the hold does not use this code. In `late` I look at a stop for longer than the controller waits. `callback` and `rtio` are calls that return at once.

<!-- scenes -->

| Scene | Case | What was checked | So? |
| --- | --- | --- | --- |
| `callback` | dma | GDB stopped at a byte of it | yes |
| `callback` | dma | the debugger says that no thread waits | yes |
| `callback` | dma | the line that started it is not on the stack | yes |
| `story-poll` | poll | the limit on the wire was wrong | yes |
| `story-poll` | poll | GDB went back to the byte that broke it | yes |
| `story-poll` | poll | logger_thread is named | yes |
| `story-poll` | poll | its stack has the line of the bug, log_reading:53 | yes |
| `story-poll` | poll | no byte of the session got a wrong thread | yes |
| `story-poll` | poll | it runs the transfer itself | yes |
| `story-dma` | dma | the limit on the wire was wrong | yes |
| `story-dma` | dma | GDB went back to the byte that broke it | yes |
| `story-dma` | dma | logger_thread is named | yes |
| `story-dma` | dma | its stack has the line of the bug, log_reading:53 | yes |
| `story-dma` | dma | no byte of the session got a wrong thread | yes |
| `story-dma` | dma | it sleeps in its call | yes |
| `rtio` | sleep | GDB stopped at a byte of it | yes |
| `rtio` | sleep | the debugger says that a worker of Zephyr waits, and not who asked | yes |
| `rtio` | sleep | the line that started it is not on the stack | yes |
| `late` | sleep | the debugger knows when the stop gets longer than the 24 ms of the controller | yes |
| `late` | sleep | control_thread is named | yes |
| `late` | sleep | its stack has the line that stores the limit, store_limit:35 | yes |
| `late` | sleep | the bus works again, and the next stop is right, too | yes |
| `let-go` | sleep | the wrong byte is still seen | yes |
| `let-go` | sleep | without the hold, most bytes of the session get a wrong thread, here 11 of 13 | yes |
| `story` | sleep | the limit on the wire was wrong | yes |
| `story` | sleep | GDB went back to the byte that broke it | yes |
| `story` | sleep | logger_thread is named | yes |
| `story` | sleep | its stack has the line of the bug, log_reading:53 | yes |
| `story` | sleep | no byte of the session got a wrong thread | yes |
| `story` | sleep | it sleeps in its call | yes |
| `fixed` | sleep | the repaired program reads the limit eight times and ends well | yes |

<!-- end -->

With a callback there is no stack to find. The call has returned, and the debugger says so. With RTIO, Zephyr's queue for transfers, a worker thread of Zephyr makes the transfer for somebody else. The debugger names the worker and says that it does not know who asked. In both cases `backtrace` still prints a stack. It is the one of the processor or of the worker, and the message above it says that.

## Patience

How long may the chip hold the clock? `patience/` measures it on the wire. It holds one byte longer and longer until the controller gives up, and then halves the distance. For the DMA case it tried only just below and just above the timeout in my driver. This needs no new program on the chip: `programs/i2c_break` holds for as long as its host likes.

<!-- patience -->

| Controller | Driver | Longest hold that was fine | Shortest that was not |
| --- | --- | --- | --- |
| OpenCores I2C | `i2c_sifive.c`, behind my lock | 1000.0 ms | none, I stopped there |
| LiteI2C | `i2c_litex_litei2c.c`, unchanged | 24.8 ms | 25.0 ms |
| OpenCores I2C and my DMA | mine | 498.3 ms | 501.7 ms |

<!-- end -->

The 25 ms of LiteI2C are a constant in its source. `i2c_sifive.c` asks in a loop without an end. The limit of the DMA case is the 500 ms that I wrote into my driver. I did not measure other controllers, and not the driver of Linux.

`monitor patience 24000` gives the debugger this number, in microseconds. Every stop then says how long the wire has been held and how much the controller puts up with, before the limit is reached:

```
The wire has been held for 15.6 ms. The controller puts up with 24.0 ms.
```

After the limit, `monitor patience` says "too long, this transfer will fail". GDB shows such words only at a stop or after a command, so the debugger cannot call out while you read. The stack stays right, but the transfer of the program fails. Then the debugger starts the program on the chip anew. With LiteI2C the bus works again after that. In the DMA case it did not come back in the 100 ms that I waited. I did not look for the reason.

## What is mine and what is not

| Part | From | License |
| --- | --- | --- |
| Processor | [Hazard3](https://github.com/Wren6991/Hazard3), unchanged | Apache-2.0 |
| I2C controller | [OpenCores I2C](https://github.com/olofk/i2c) by Richard Herveille, unchanged | his own, permissive |
| I2C controller | [LiteI2C](https://github.com/litex-hub/litei2c), with [LiteX](https://github.com/enjoy-digital/litex) and [Migen](https://github.com/m-labs/migen), unchanged | BSD-2-Clause |
| Kernel, drivers, build system | [Zephyr](https://github.com/zephyrproject-rtos/zephyr) v4.5.1, unchanged | Apache-2.0 |
| Bus between them, interrupt wires, 192 KiB of RAM, a port for prints | mine, `rtl/soc.v` and `rtl/ram.v` | as this repository |
| DMA engine and its driver | mine, `rtl/i2c_dma.v` and `zephyr/drivers/i2c_dma.c` | as this repository |
| Lock in front of the polling driver | mine, `zephyr/drivers/i2c_locked.c` | as this repository |
| Definition of the board for Zephyr | mine, `zephyr/soc`, `zephyr/boards` | as this repository |
| The debugger | mine: `waiting.py` and `kernel.py` add to `demos/wire-to-code/debugger.py` | as this repository |

`build.sh` fetches the others at fixed commits. None of them is in this repository.

## What I learned

- **`i2c_sifive.c` needs help.** It has no lock, so three threads would mix their bytes. It puts the 7-bit address on the wire without a shift, and it sends a START before every message, which breaks a register write in two parts. My lock in front of it evens this out. The driver itself is the one of Zephyr.
- **A later version of the OpenCores controller loses a STOP here.** It has a slave mode. The chip lets SDA change 0.3 us before it releases SCL, which I2C allows. That controller samples both lines every 0.5 us, sees a START that is none, and resets its byte machine. I use the revision before the slave mode.
- **25 ms is short.** A stop that somebody looks at gets longer. Recording does not, because the wire is free again as soon as the processor stands still.

## Limits

- It needs a thread that waits. A callback, or RTIO with a driver that has no thread, leaves none.
- Somebody has to name the wrong byte.
- The stack says who asked for the transfer, not who computed the value.
- It knows a lock from the end of a transfer by the names in the driver's source, such as `lock`, `mutex`, `sync` or `done`. With other names it says that it is not sure.
- It reads the kernel objects of Zephyr. Another kernel needs another `kernel.py`.
- The compiler may turn a last call into a jump. Such a call is on no stack, and the debugger does not notice. It happened at 1 of 731 bytes.
- The time in which GDB and OpenOCD think is not counted. JTAG clocks are. On a real board a stop takes longer.
- Each thread of the random programs has devices of its own. In the story two threads share one.
- I ran two unmodified drivers of Zephyr, one of them behind a lock of mine, and a DMA engine with a driver of mine. All of it is a simulation with one processor. None of it ran on a board.
- With two I2C buses in one program, you have to say which one the chip holds. `test_two_buses.py` checks this on a memory that the test makes up. I did not simulate a second bus.
- While a debugger holds the processor, `rtl/soc.v` stops the timer of the kernel. Without that, sleeps and timeouts would run out during a stop. Many microcontrollers need a setting for this. I did not try a watchdog.
- While the processor stands still, the DMA engine goes on.

## Files

| File | What |
| --- | --- |
| `run.sh`, `scenes.py`, `page.py` | run it, judge it, write the tables above |
| `waiting.py`, `kernel.py`, `bench.py` | the debugger, and the board around it |
| `random/` | the random programs and their results |
| `test_two_buses.py` | two controllers, and a thread that sleeps on the wrong one |
| `patience/` | how long a controller puts up with a held clock |
| `rtl/`, `harness.cpp` | the microcontroller, and its simulation |
| `zephyr/` | board, drivers and programs for Zephyr |
