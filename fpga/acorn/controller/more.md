# Rules for More Runs: Shorter Stops, More Boards, Programs of Others

Written after the [first exam](RESULTS.md) and before each run below. The boards, the wires and the chip are those of [rules.md](rules.md). None of these numbers is added to another one, and a new seed is a new program.

**What was tried before.** I made the scripts on two boards with the seeds 9101 to 9114 and 9201 to 9206, the first 8 commands of the i2c-tools list, and single rounds of `kernel`, `limits` and `steady` (one minute). `limits` and `kernel` ask the same questions again in the run that counts, so for these two the result is known before. A fourth driver, for lights, is left out: its device tree entry did not load on the board. The trials count nowhere. They showed two faults of mine that matter:

- I sent the stop signal to the process. Linux then gave it to another thread, and the thread that waited went on to its next call: 4 of 20 lines were wrong, all in programs with threads. Now the signal goes to the waiting thread.
- One call of `I2C_RDWR` to two devices is refused by this controller's driver (`EINVAL`), and the bus did not work after it. I did not look into it further. My programs talk to one device per call.

## What Is New: a Short Stop

In the first exam the chip held the wire until GDB was inside the process, and the driver was told to wait 10 s. Now the host finds the thread that waits for the wire, sends it `SIGSTOP`, and lets the wire go. The transfer ends as usual, and the thread stops where the call returns. GDB looks at it afterwards. The driver keeps its own timeout of 1 s.

## The Runs

| Plan | Board | Seeds | What | Expected |
| --- | --- | --- | --- | --- |
| `short` | `p43`, `p46`, `p47` | 4001 to 4200, 4201 to 4400, 4401 to 4600 | The exam of rules.md with the short stop, 1,000 bytes on each board | On each: 1,000 processes, 990 to 1,000 lines, 965 to 998 stacks. Half of the holds under 20 ms, all under 100 ms |
| `repeat` | `p43` | 4601 to 4800 | The first exam again, with the long hold, on another board | 1,000 processes, 990 to 1,000 lines, 965 to 998 stacks |
| `fast` | `p46` | 4801 to 5000 | As `short`, with the controller set to 400 kHz | As `short`. The chip measures the rate on the wire |
| `crowd` | `p47` | 5001 to 5050 | Six programs at once on the same four registers, 10 stops for each seed | 500 stops: at least 495 processes, 495 threads, 490 lines |
| `tools` | any | none | i2c-tools 4.4, 60 commands that a fixed seed draws, up to 4 bytes of each | All processes, at least 98 % of the lines |
| `python` | any | 5101 to 5200 | 100 random Python scripts with smbus2 0.6.1, 5 bytes of each | 500 processes, at least 495 lines of Python |
| `kernel` | any | none | Linux's drivers for a thermometer, an EEPROM and a clock, 7 questions, 5 times | 35 of 35: the process that asked, and the functions of the kernel |
| `limits` | any | none | Three cases where the answer cannot be right, 5 times | See below |
| `steady` | any | none | The debugger in the bus for 3 hours without a breakpoint, two programs write and read all the time | No error, no wrong byte |

One run of each counts, by the rules of rules.md for runs that break off. If a board is not free, another one takes its place.

**Where the truth comes from.** `short`, `repeat`, `fast`: a second build of the program, as before. `crowd`: each program notes its own transfers with `__LINE__`, and every value on the bus is there only once. Each call has its line as an argument, so the compiler cannot join two of them. That makes this exam easier in one point. `tools`: a small library in front of `ioctl()` notes the call stack in a run without a stop, and `addr2line` gives the lines. It reads the same debug information as GDB. `python`: the same script and the same smbus2 run with a kernel made of Python, which asks the interpreter for the line. `kernel`: the kernel's own trace of the same transfer.

**What is built how.** i2c-tools is compiled from its unchanged source with `-O2 -g`, two flags for better tables, and its own library inside. The EEPROM of the chip is never busy in `tools`, `python`, `kernel` and `limits`, because these programs do not ask again. py-spy 0.4.4 reads the Python line from the stopped process.

## Where It Must Fail

| Case | Expected |
| --- | --- |
| A client asks a server, and the server writes the byte | The debugger names the server and its line. It says nothing of the client, which wanted the byte |
| The same server without debug information | The right process, and no line |
| Two equal calls in two branches. The compiler makes one instruction of them | GDB names one line for both, so it is wrong in one of the two cases. My script looks for other lines with the same text in that function and has to name both |
