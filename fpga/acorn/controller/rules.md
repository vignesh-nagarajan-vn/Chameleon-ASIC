# Rules: The Line of C on a Bus of the Pi's Own I2C Controller

Written before any run on a board. Nothing on this page was measured on a board, except in the part about the first start. The results are in [RESULTS.md](RESULTS.md).

**The question.** In the [earlier runs](../README.md#what-counts-for-the-lines-of-c-written-before-its-run) Linux made the I2C bus itself, with the driver `i2c-gpio`. That driver looks at the clock line again and again, and it was told to wait 10 s. Most computers have a controller in hardware for this. Does my debugger work there too? It holds the clock line until GDB is in the right process, so the controller has to wait.

**The setup.** The controller `i2c3` of the RP1, the I/O chip of a Raspberry Pi 5, at 100 kHz on GPIO 14 (SDA) and GPIO 15 (SCL). The chip is in an FPGA, between the controller and an EEPROM and a thermometer. It plays these two itself. The chip, its bitstream and its program `i2c_break` are those of the last run, with a register position for each of the 128 addresses.

## Part 1: How Long Does the Controller Wait?

The chip holds SCL low at one data byte, for 0.01, 0.1, 0.5, 0.9, 1.1, 2 and 5 s, once in a write and once in a read. Then again with `I2C_TIMEOUT` at 0.1 s, and at 10 s with holds up to 12 s. After the second give-up in a series the longer holds are left out. Each hold gets one of these:

| Result | When |
| --- | --- |
| waited | The call ends after the hold, without an error and with the right byte |
| gave up | The call ends with an error. The time from the stop to the error is noted |
| did not wait | The call ends without an error while the chip still holds SCL |
| waited, wrong byte | The call ends after the hold, and the byte is wrong |

Before it, two transfers without a stop: one with the EEPROM alone on the wires, which never holds the clock, and one through the debugger, which holds it a little after each byte. If only the first one is right, the controller does not wait for a held clock at all.

**The wires.** The script pulls each wire low and asks the Pi which pin is low. Then the chip measures how long a wire needs to get high after it lets go, in steps of 67 ns. That is the time to the threshold of its input, not the rise time from 30 to 70 % of the I2C specification, and the two cannot be compared directly. There are no resistors on these wires that I know of, only the pull-ups inside the RP1 and the FPGA. I expect less than 1,000 ns.

**What I expect, read and not measured.** From the branch `rpi-6.12.y` of `raspberrypi/linux`, read on 2027-01-01. The boards ran 6.12.119.

- `i2c-core-base.c`, `i2c_register_adapter`: a driver that sets no timeout gets 1 s. `i2c-designware-master.c` sets none.
- `i2c-designware-master.c`, `i2c_dw_wait_transfer`: the process sleeps for at most that time. It counts for the whole call, not for one byte. Then the driver writes `controller timed out`, starts the controller again and returns `ETIMEDOUT`. The core repeats a call only after `EAGAIN`, so the program gets the error.
- `i2c-dev.c`, `I2C_TIMEOUT`: units of 10 ms, and it holds for the bus, not only for the program that asked.
- `rp1.dtsi` gives `i2c3` no GPIO for a recovery of the bus, so there is none.
- `i2c_dw_init_master`: newer controllers can report a clock that is low for 10 ms. The driver does not listen to that. They can also end a transfer if **SDA** is low for 10 ms. My program lets SDA go while it holds SCL, and the script notes both levels.
- No file of Linux says if the hardware waits for SCL. That is the real question.

So I expect: holds up to 0.9 s wait, from 1.1 s on it gives up after about 1 s. With 0.1 s it gives up at 0.2. With 10 s it waits for 9 s and gives up at 12.

**No exam** if the controller does not survive a hold of 2 s with the timeout at 10 s. Then that is the result.

## Part 2: The Exam

The test is [who.py](../pi/who.py), with the generator, truth and score of the earlier runs. Two other programs read the thermometer all the time and must not be blamed.

- **Programs:** seeds 3001 to 3200, five random bytes of each, 1,000 bytes. No earlier exam used these seeds. They are compiled as usual, by seed with `-O0`, `-Og`, `-Os` or `-O2`.
- **Score:** each byte counts three times: the right process, the right line, the whole call stack. A byte where GDB does not stop, or stops elsewhere, is a miss in all three. So is a byte that is not reached in 75 minutes.
- **What is different from before:** the wires, the bus, and the error for "nobody answers" (`EREMOTEIO`, not `ENXIO`). And the way to find the process: with `i2c-gpio` it was the one that ran. Here it sleeps, and the kernel says that it sleeps inside `i2c_dw_...`, while the others wait for the lock of the bus.
- **The control "let go":** seeds 3001 to 3040 again, 200 bytes. One word of the chip's program changes, so the chip reports the byte and does not hold the wire, and its trace is off. Then the debugger has to lose the line. If it names more than 20 of 200 right, the exam does not show that the hold matters.
- **The thermostat** of `who.py`, once. It passes if GDB names the process and the line that wrote over the limit.

**Prediction.** 1,000 bytes with the right process, 990 to 1,000 with the right line, 970 to 995 with the whole stack. The control: at most 10 of 200 lines. The thermostat passes.

**A known limit:** with optimization the compiler may join two equal calls into one instruction. Then GDB can name the other line. That cost 2 of 1,000 [before](../again/RESULTS.md).

## For Both Parts

- **One run counts.** If the board or the network breaks it off, it goes on with the seeds that are missing, and the cause is written down. A seed with a result does not run again.
- If a mistake is in my script and not in the chip or the controller, I correct it, and the result of the first try stays here.
- The numbers are never added to those of earlier runs.
- **No work on a board after 2027-01-08.** The script refuses it.

## What the Simulation Shows, and What Not

`python3 sim/test.py` runs the same scripts with the chip in Verilator, in eleven cases: one where all is well, and ten with something wrong. It takes five to seven minutes. Seeds 9001 to 9007 were used for that and count nowhere. The files of `/sys` and `/proc`, programs such as `pinctrl`, and the controller are stand-ins that I wrote.

- **It shows** that each step works and stops for the right reason, that the debugger finds a process that sleeps and not runs, and that everything is given back.
- **It does not show** what the controller of the RP1 does, if the real kernel names the functions as I read them, how fast a real wire rises, or if Linux hands over the pins. The model gives up when I tell it to, so its times say nothing about a Pi. In the control the simulated bus is far slower than a real one and GDB is not, so now and then GDB comes in time by luck: 1 of 12 bytes while I made this.

## A First Start That Did Not Get the Pins

On 2027-01-02 at 19:08 UTC the kit ran on `pi-sw2-p47` and stopped at the step "bus", before the controller did anything ([log](results/p47-first/log.txt)). I had expected that the driver of the UART can be unbound. On this kernel it has no file for that. So nothing was measured, and no seed was used.

By hand I then tried an overlay that turns the UART off. The kernel crashed in it (`__fw_devlink_link_to_consumers`), and the board had to be switched off and on. The kit does not do that.

**What changed:** only how the two pins get to the controller. The UART stays as it is. An overlay turns i2c3 on, at the same 100 kHz, and `pinctrl` connects it to GPIO 14 and 15, each with its pull-up. Afterwards the UART gets the pins back. Seeds, holds, scores and predictions are those from before.
