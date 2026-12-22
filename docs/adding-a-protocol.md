# Adding a protocol

Every protocol added after the RTL freeze (CAN, WS2812, JTAG, SWD, PS/2, USB receive) went through the same four steps, with no change to the chip. This page walks through them with the PS/2 device as the example. The files are in [programs/ps2](../programs/ps2) and [test/test_ps2_chip.py](../test/test_ps2_chip.py).

## 1. Decide what the engine does and what a lane does

A lane is worth it when a protocol needs bit-level work at a high rate: CRC, bit stuffing, NRZI or Manchester, clock recovery or a sync pattern. Everything else is engine code. PS/2 runs at 10 to 16.7 kHz and has one parity bit, so it is engine only. CAN is a lane job: the lane does CRC15 and stuffing after 5 identical bits from register settings ([programs/can](../programs/can)).

## 2. Write the program

Programs are `.cham` files in the assembler syntax of [isa.md](isa.md) section 5. For PS/2, the program has three parts. It keeps both output latches at 0 and drives a line low by turning its output enable on, which gives open drain. It folds the byte with `shr` and `xor` to get the odd parity bit. And it waits for CLK to be high before a frame, which respects a host inhibit.

```bash
cd tools && python -m chameleon.asm ../programs/ps2/ps2_device.cham   # prints config and every word
```

The assembler reports the program's entry, wrap points and side-set count; the host combines them with the clock divider and pin bases.

## 3. Load and run it from the host

`tools/chameleon/host.py` computes every address and configuration word. The host writes the program to the shared SRAM, writes the engine configuration, routes the pins and starts the engine:

```python
prog = asm.assemble_file('programs/ps2/ps2_device.cham')[0]
spi.write(prog.base, prog.words)
spi.write(host.engine_addr(1, host.CFG0),
          host.cfg_words(prog.config(), 0x3840, out_base=1, in_base=0))
spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
spi.write(host.engine_addr(1, host.TX_FIFO), [0x1C, 0xF0, 0x1C])   # 'A' make, break
```

In a cocotb test each `spi` call is awaited. `0x3840` is the 16.8 fixed-point clock divider: 56.25 slots of 4 clocks gives a 3.75 us tick. Engine 1 drives the bidirectional pins by default; `host.route` moves any engine pin to any output pin.

## 4. Test it through the chip pins with an independent judge

A chip test in `test/` runs the generated Verilog with the SRAM model and drives it only through the pins, the way the demo board will. Each test needs a judge that does not share code with the program. Use a sigrok decoder where one exists (`chameleon.oracle.decode`), and a model of the other device written from the protocol's spec:

- PS/2: an open-drain bus model, the datasheet clock timing, and sigrok's `ps2` decoder for every frame and its parity;
- SWD: a debug-port model that answers WAIT and sends a bad parity bit on purpose;
- JTAG: a TAP state machine with IDCODE and BYPASS.

Test what happens around a frame too. The PS/2 program above passed its first test and still broke two timing rules, and most of the [11 faults](firmware-verification.md) that a second session found in this library were outside the frame:

- two frames queued together: is the gap between them long enough;
- the start after an error, a retry, or the other side letting go of the bus;
- a frame that breaks off in the middle: does the next one still arrive;
- two values that are equal in the easy case, such as the two sender addresses of an ARP request: which one does the standard ask for;
- more than one random seed.

Add the test module to `COCOTB_TEST_MODULES` in `test/Makefile` and run `scripts/check.sh`. Protocols from the sealed list go in `BLIND_TEST_MODULES` instead ([programs/_template](../programs/_template)).

## Where the limits are

- An engine issues at most one instruction every 4 clocks (15 M per second at 60 MHz), and most bit loops take two instructions per bit. Lanes work on every clock.
- The FIFOs hold 2 words each way, so a host must keep up with fast streams. The sniff test drains the RX FIFO after every byte for this reason.
- There are 4 engines and 2 lanes, shared by every protocol running at once.
