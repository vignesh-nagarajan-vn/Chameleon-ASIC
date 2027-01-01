# The rules for the random programs

I push this file before the first scored run. Times and seeds are in the results file.

## The question

Three threads of the real Zephyr kernel share one I2C bus. The bus is made by a controller in hardware, so the processor does something else while a byte is on the wire. Does the debugger name the right thread and the right line of C for every data byte?

## The programs

- Seeds 1 to 60 count. I used seeds from 1001 on while I built it, and no seed from 1 to 60.
- One seed gives three random C programs, one for each thread. They come from `demos/wire-to-code/lines/randomc.py`, which is unchanged. Each makes 3 to 5 data bytes on the bus. A program with more or fewer is drawn again before the chip sees it.
- Each thread has an EEPROM and a sensor of its own. This is how the score knows whose byte it is. The debugger does not know it.
- The priorities of the threads are random, from 4 to 6. Equal ones share the processor in slices of 1 ms.
- The seed fixes the case: `poll`, `sleep` or `dma`, 20 programs of each. It fixes the optimization too: `-O0`, `-Og`, `-Os` or `-O2`, 5 of each in each case.
- The compiler gets the same flags from Zephyr as always, and `-gno-statement-frontiers`, which changes the debug information only. I do not forbid it to turn a last call into a jump. Such a call leaves no trace in the stack.

## The score

The same C text runs on the computer first. There the C compiler itself says on which line each call stands.

For each data byte, in the order of its thread:

1. **Line**: direction, address, value and a counter in the memory of that thread agree, and the innermost line of the random program on the call stack is the line that made the I2C call.
2. **Call stack**: all lines of the random program on the stack agree.
3. **Thread**: the debugger names the right thread.
4. **Named wrong**: it names a wrong thread and does not say that it is unsure.
5. **Backwards**: one address for each seed. GDB goes back from the end to the last access to it.

The chip remembers one register pointer, the last one it saw. If a program sends the pointer alone, and another thread uses the bus before the read, the chip does not know the register and says so. Then the device has to agree instead of the address, and I count these bytes in a column of their own. They can cost a stop backwards, because GDB looks for an address.

A byte that is missing counts as wrong in all of them. sigrok reads the same wire, and its bytes must be the same ones.

The main number is the first one, for each case. I do not add it to the numbers of `demos/wire-to-code` or of the boards.

## One run

- The first complete run counts. A seed runs again only for a cause that I can name and that lies outside the debugger, such as a full disk or a stopped computer. The spoiled run stays in the file.
- If time runs out, the seeds that are done count, from 1 up, and I say how many are missing. The cases alternate by seed, so each gets its share.
- A mistake that the run shows stays in the score. I may repair it afterwards, and then I give both numbers.

## My prediction

While I built it, I ran seeds 1001 to 1007: 169 bytes, all with the right line and thread, in the end. Seed 1007 first lost 4 bytes, because my score did not know a read without a register. The rule above for these bytes comes from that.

- Thread: all right, in all three cases.
- Line: all right at `-O0` and `-Og`. At `-Os` and `-O2` the compiler may turn a last call into a jump, or split a function. I expect 95% or more there, and the same in the three cases.
- Named wrong: 0.
- Backwards: about 55 of 60. The rest fail for the unknown register.

## What this does not test

- Each byte stops the clock for about 1.5 ms until the processor has halted, and the stack is read while it stands still. The time in which GDB and OpenOCD think is not counted. On a real board it would be.
- The devices are models. All of it is a simulation.
- The programs are short, because each takes minutes of simulation. Those of `demos/wire-to-code` are longer.
- Calls that return before the transfer ends are in the scenes, not here.
