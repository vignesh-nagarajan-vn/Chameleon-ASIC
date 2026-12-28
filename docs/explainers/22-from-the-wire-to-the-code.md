# 22. From the Wire to the Code

**The question.** A breakpoint on a wire shows a wrong byte. The next question
is always the same: which line of the program did that? The wire does not know.

**The trick.** On I2C a device may hold the clock line low, and the controller
has to wait. A small processor that makes the bus with two pins and a loop
waits in that loop. So while the chip holds the line, the program is stuck in
the call that moves this byte. It is stuck however long we take. The same chip
also speaks JTAG, the debug port of processors. It holds the bus with one
engine and halts the processor with another. Then the call stack is the answer.

**Why the hold matters.** Halting a processor over JTAG takes milliseconds
here. A byte takes 0.1 ms. Without the hold, the program is somewhere else by
the time it stops. The demo shows that as a control: the chip lets the byte go
first, and the call stack names a later transfer.

**Two debuggers behind one GDB.** GDB can talk to one target. So a program on
the host sits between GDB and two others: OpenOCD for the processor, and our
server for the bus. Addresses from 0xC0000000 up are bus registers. All others
are the memory of the processor. When a byte hits a breakpoint, the program in
the middle halts the processor and tells GDB about one stop, not two.

**The step that must not happen.** GDB believes that a RISC-V processor stops
before the access that a watchpoint caught. So after each such stop it takes the
watchpoint away, moves on by one instruction and looks again. Here that would
let the byte go before anyone has seen it. The program in the middle recognizes
this one step and answers it without moving anything.

**Going back.** Halting at the wrong byte shows who reads it. Who wrote it was
earlier, and a processor cannot run backwards. So with `monitor record writes`
the chip stops at every byte the program writes to a device, and the host copies
the registers, the variables and the stack. `reverse-continue` then finds the
byte on the wire, and GDB gets the copy that belongs to it. It draws the call
stack of that moment. Anything that was not copied is an error. A value from
today would look right and be wrong.

**Why not a watchpoint in the processor?** The processor has watchpoints on its
own memory. The limit is not in its memory. It is in an EEPROM on the bus, and
the program that spoils it believes that it writes to a log.

**Where it does not work.** Many processors have a block that moves the bytes by
itself, with interrupts or DMA. The program goes on, and the call stack shows
what runs meanwhile. Holding the wire helps only if the program waits for it.

**What is new and what is not.** Debuggers and logic analyzers that trigger each
other are old. We searched the pages of the other entries on 2026-12-25 and
found none that shows the line of code behind a byte on a wire. That search
covers public pages only.

**What was not needed.** No new chip program. `jtag` has three words and
`i2c_break` 230. They run next to each other on the frozen hardware, which has
four engines.

## Without the chip

Let a spare microcontroller hold the clock line as soon as it sees the byte, and halt
your processor with any debugger. If the program waits for that line, then it is still
inside the call that sent the byte, or asked for it. Nobody has tried this here.

## Files

[demos/wire-to-code](../../demos/wire-to-code/README.md) (`debugger.py`,
`judge.py`). Try it with `bash demos/wire-to-code/run.sh play`. The same on code
that is not ours: [explainer 23](23-code-we-did-not-write.md).
