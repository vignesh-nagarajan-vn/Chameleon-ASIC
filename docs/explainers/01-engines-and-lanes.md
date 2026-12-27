# Explainer 1: engines, lanes and time-slicing

The reasons for decisions D-13, D-15 and D-16, in plain words.

## The problem with one fast processor per protocol

A protocol has two kinds of work.

1. **Control flow**, which is slow and varied. "Send an address, wait for ACK, if NACK then stop, else send data." This changes from protocol to protocol, so it must be programmable.
2. **Bit-level work**, which is fast and repetitive. Shift bits out at exactly the right moments, compute a CRC over them, insert a stuffed bit after six ones, turn 0s into line transitions (NRZI). This is the same handful of operations for nearly every serial protocol, with different parameters.

The RP2040 PIO does both with tiny instructions: each bit costs at least one instruction. That is a real way to speak USB: in [Pico-PIO-USB](https://github.com/sekigon-gonnoc/Pico-PIO-USB) the state machines move and decode the bits, and a processor beside them computes the checksums and prepares what is sent. Chameleon's engines have no processor beside them, only a host behind an SPI link. So Chameleon splits the two: **engines** do control flow, **lanes** do the bit-level work in hardware that is configured, not programmed.

## Why the lanes are not "USB hardware"

Every lane block has parameters instead of a fixed protocol:

- The CRC takes any polynomial up to 32 bits. USB uses two, CAN one, Ethernet another.
- The stuffer takes any run length and bit kind. USB stuffs after 6 ones, CAN after 5 identical bits, HDLC after 5 ones.
- The codec does NRZ, NRZI and both Manchester conventions.

The matrix in `architecture.md` section 4.4 shows each block serving several protocols. That is the argument for flexibility: a protocol nobody planned for can still use them.

## Why the engines take turns (D-15)

Program memory sits in an SRAM macro, a dense block of memory the foundry provides. An SRAM macro can do one read per clock. Four engines each wanting one instruction per clock would need four macros. Measured from the PDK: four 256-word macros take 0.198 mm², one shared 1024-word macro takes 0.140 mm². The difference is about 6% of our 1 mm² die, so this is a real trade-off, not a forced choice:

- **Taking turns:** less area, one shared memory that long and short programs split freely, 15 million instructions per second per engine.
- **Independent engines:** 4x the instruction rate per engine, but each program is capped at 256 words, and there are four decoders and ALUs instead of one.

The recommendation is taking turns, because the lanes already handle anything that needs per-bit speed. The four engines share one pipeline: engine 0 runs on clock 0, engine 1 on clock 1, and so on. Each engine gets one instruction every 4 clocks, which is 15 million instructions per second at 60 MHz.

Is that enough? USB low-speed sends a bit every 40 clocks, which is 10 engine instructions per bit, and the lane does the per-bit work anyway. SPI at 7.5 MHz needs 2 instructions per bit. UART and I2C are far slower.

Each engine still has exact timing: its turn comes every 4 clocks, no matter what the others do. That keeps the "cycle-exact" claim true and provable.

Sharing one decoder and one ALU also saves area, which we can spend on lanes, FIFOs and memory instead.

## What you might be asked

- "Why not just use PIO's design?" PIO spends instructions on every bit, has only 32 instructions of memory for four state machines, and leaves checksums to a processor next to it. We have no such processor. Our engines have 1024 words, an ALU, timeouts, and lanes for bit work.
- "Why not a small CPU?" A CPU's timing depends on what it executes, so protocols need careful cycle counting. Our timing rule is one tick per instruction plus its delay, and the formal proofs check it.
- "What does time-slicing cost?" Peak instruction rate per engine drops from 60 to 15 million per second. Protocols that need faster bit handling use a lane.
