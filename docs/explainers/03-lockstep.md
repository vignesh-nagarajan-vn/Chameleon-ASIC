# Lockstep: the chip and the model, clock by clock

## What it is

`test/lockstep/` runs two things side by side on the same inputs:

- the engine block of the real design, as Verilog generated from `hw/` (four engines, their FIFOs, flags, pins and debug port), simulated in Icarus Verilog;
- the golden model in `tools/chameleon/model.py`, written from the spec by an agent that never read the RTL.

Every clock, both get the same program writes, configuration, start, stop and resume pulses, FIFO pushes and pops, and input pin values. Then the harness compares what comes out. This is level L2 of the verification plan (PLAN section 7).

## What is compared

Every clock:

- pin values and output enables;
- each engine's run state;
- the trace port: whether a tick, an issue or a retire happened, for which engine and at which PC;
- FIFO full and empty flags, the overflow flag, received data, the IRQ lines and the shared flags.

Every 97 clocks and at the end of each test, all eight debug registers of all four engines: PC, X, Y, both shift registers, status, timeout counter and delay counter. That catches state that has not reached a pin yet.

On the first difference the run stops. It prints the clock, the engine, the signal, both values and the last eight trace entries, so the failure can be found in a waveform quickly.

## The tests

| Test | What it runs |
|---|---|
| `lockstep_uart_tx` | The UART transmitter program on engine 0 sending five bytes. Besides the comparison, the RTL's pin is decoded as a serial line and must carry the right bytes |
| `lockstep_four_engines` | Four different programs at once: a UART, a counter that signals events, a sampler that waits on a flag and pushes input bits, and a shifter that uses call, return, side-set, IRQ and halt. The host pushes, pops and toggles pins at random |
| `lockstep_random` | 20 random programs per engine, 2,000 clocks each, with random configuration and random host traffic, including commands mid-run. Every opcode must be issued at least once |
| `lockstep_self_check` | Breaks the model on purpose three ways (no side-set, X off by one, a missing retire) and checks that each break is caught. A harness that cannot fail proves nothing |

The random test takes its seed from `LOCKSTEP_SEED` (default 1) and prints it on failure, so any failure can be replayed exactly:

```
LOCKSTEP_SEED=7 LOCKSTEP_PROGRAMS=50 LOCKSTEP_CLOCKS=5000 scripts/lockstep.sh
```

`scripts/check.sh` runs the default set before every commit. It takes about 40 seconds.

## What it found

So far the RTL and the model agree on everything the runs reached: about 46,000 clocks across the directed and random tests. Two things were not in the spec and had to be assumed by the harness. They are logged as provisional entries V-22 (ports that architecture.md does not describe, such as the program SRAM interface) and V-23 (whether a faulting instruction counts as issued or retired). If a run ever disagrees, the rule is: the model is not changed to hide it. The case is logged with both behaviors and the spec text, and the test is marked as an expected failure with its V-number until the owner rules.

## Limits

- Lane instructions are left out of the random programs, because the lanes need a helper model on both sides. They are tested separately later.
- The harness had to read the engine block's port list to connect to it. That is the only part of the generated Verilog the verification agent has seen, and the exception is recorded in `docs/ai-log.md`.
- The program memory in the testbench is a simple behavioral SRAM, not the real macro.
