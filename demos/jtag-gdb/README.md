# H2: GDB debugs a RISC-V core through Chameleon

GDB loads a C program into a Hazard3 RISC-V core, stops at a breakpoint
twice, prints a backtrace, single-steps and continues. Every JTAG clock the
debugger needs comes out of Chameleon's pins, driven by `programs/jtag` on
engine 0. Nothing in the chain was written for Chameleon except the host
driver: OpenOCD, GDB and Hazard3's debug module are used as they are.

```
GDB --(RSP, TCP 3333)--> OpenOCD --(remote_bitbang, TCP 9824)--> harness.cpp
    --(host SPI: ui_in[7:5], uo_out[7])--> Chameleon (src/chameleon.v)
    --(engine 0 TX FIFO)--> programs/jtag --(uo_out[2:0], ui_in[3])--> Hazard3 JTAG-DTM
```

The `demos` workflow runs it [on GitHub](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/demos.yaml) and
keeps the logs.

Run it:

```bash
demos/jtag-gdb/run.sh
```

It builds what is missing, runs the session in `session.gdb`, prints the
transcript and the counters below, and ends with `run.sh: PASS` or `FAIL`.
Needs Verilator (5.0 or later), a C++ compiler, Python 3, OpenOCD 0.12,
`gdb-multiarch` and a RISC-V GCC (`riscv64-unknown-elf-gcc`). The first run
fetches Hazard3 from GitHub at a pinned commit into `build/hazard3`.

## What each part does

| Part | File | Role |
|---|---|---|
| Top | `rtl/h2_top.v` | The generated chip `src/chameleon.v` next to Hazard3 (core, debug module, JTAG-DTM, 16 KiB RAM). The only links are four wires on the chip's pins |
| Program memory | `rtl/sram_macro.v` | Behavioral 1024 x 32 SRAM with the macro's port and cycle behavior, for Verilator |
| RAM | `rtl/ahb_ram.v` | Hazard3's memory. Every word starts as `j .` |
| Host driver | `harness.cpp` | Plays the host board: drives only `HOST_MOSI`, `HOST_SCK`, `HOST_CS_N` and reads `HOST_MISO` at 5 MHz SCK (the documented limit). Loads the program, then serves OpenOCD |
| Load file | `mkload.py` | Assembles `programs/jtag` with `tools/chameleon` and writes CFG0 to CFG3 from the program's README |
| Target program | `fw/counter.c` | A loop that calls `report(n)` with n = 0, 1, 2, ... |
| Debugger | `openocd.cfg`, `session.gdb` | Stock OpenOCD (`remote_bitbang`) and a GDB batch script |

Pin wiring, all at the crossbar's reset values, so the host only loads the
program:

| Signal | Chameleon pin | Engine 0 pin |
|---|---|---|
| TCK | `uo_out[0]` | 0 (side-set) |
| TMS | `uo_out[1]` | 1 |
| TDI | `uo_out[2]` | 2 |
| TDO | `ui_in[3]` | input 3 |

The harness never drives these wires. It only counts TCK edges on them.

## How OpenOCD's bits become Chameleon words

OpenOCD's `remote_bitbang` sends a character per pin change (`0` to `7` for
TCK, TMS, TDI) and `R` when it wants TDO. Each TCK rising edge is one JTAG
clock, so the harness turns it into one (TMS, TDI) pair and packs 16 pairs
per TX word as `programs/jtag/README.md` defines. The engine shifts them out,
samples TDO on each rising edge, and pushes one RX word with 16 TDO bits.
The harness returns the bits OpenOCD asked for, in order.

**Whole words only.** The engine clocks 16 pairs per word, but OpenOCD often
waits for a TDO bit in the middle of a word. The harness then sends the
partial word padded with clocks that change nothing:

1. Pairs after the last bit OpenOCD is waiting for are held back for later.
2. That last bit was shifted in Shift-DR or Shift-IR. If it stays there
   (TMS 0), it is sent with TMS 1 instead. The bit still shifts, and the TAP
   moves to Exit1.
3. From Exit1, TMS 0 moves to Pause, and more TMS 0 holds Pause until the
   word is full.
4. When OpenOCD continues, the harness rejoins its path through Exit2: back to
   Shift (TMS 1, 0) or on to Update (TMS 1, 1).

Pause, Exit1 and Exit2 never capture, shift or update a register, so the TAP
sees exactly OpenOCD's scans plus idle clocks in Pause. The harness checks
after every pair that its TAP state matches OpenOCD's and stops if not.

**No status polling.** With `DIV` 1.0 the engine ticks every 4 clocks and
spends 4 ticks per pair, so a word takes 256 clocks. The harness keeps at most
2 words in flight (the RX FIFO depth, so the engine never stalls), waits 256
clocks plus a 32-clock margin per word, and reads the RX words in one frame.
`--check-timing` reads `FIFO_STATUS` before every RX read and stops if a word
is missing. A full session passed with it. At the end the harness checks that
`TX_DROP` is clear and both FIFOs are empty, so no word was lost or read out
of order.

## A real run

`run.sh` on 2026-12-21, in a Linux container with 4 cores, on the chip at tag
`rtl-freeze` plus B-01 (ID reads interface version 1). GDB transcript
(`build/gdb.log`, `+` lines are the commands from `session.gdb`):

**Rerun on the v1.4 chip.** After ISA v1.4 merged to `main` the same
`run.sh` passed again: chip ID `0x43480002`, wall 75.2 s, 58,538,538
clocks, 578,368 JTAG clocks, 36,148 words through engine 0, `HOST_STATUS`
0 and both FIFOs empty. The GDB transcript was the same as below. The
v1.4 chip simulates a little slower in Verilator (0.78 M clocks/s against
0.84 M). The numbers below are from the first run.

```
+target extended-remote 127.0.0.1:3333
_start () at start.S:5
5	    la   sp, __stack_top
+load
Loading section .text, size 0x3e lma 0x0
Start address 0x00000000, load size 62
Transfer rate: 496 bits in <1 sec, 62 bytes/write.
+break report
Breakpoint 1 at 0x20: file counter.c, line 7.
+continue
Disabling abstract command writes to CSRs.

Breakpoint 1, report (value=value@entry=0) at counter.c:7
7	    counter = value;
+print value
$1 = 0
+backtrace
#0  report (value=value@entry=0) at counter.c:7
#1  0x00000036 in main () at counter.c:19
+continue

Breakpoint 1, report (value=value@entry=1) at counter.c:7
7	    counter = value;
+print value
$2 = 1
+next
main () at counter.c:20
20	        n = next(n);
+print counter
$3 = 1
+stepi
0x00000038	20	        n = next(n);
+info registers pc
pc             0x38	0x38 <main+14>
+continue

Breakpoint 1, report (value=value@entry=2) at counter.c:7
7	    counter = value;
+print value
$4 = 2
+print counter
$5 = 1
+detach
[Inferior 1 (Remote target) detached]
```

OpenOCD (`build/openocd.log`):

```
Info : JTAG tap: hazard3.cpu tap/device found: 0x1ca30fff (mfg: 0x7ff (<invalid>), part: 0xca30, ver: 0x1)
Info : datacount=1 progbufsize=2
Info : Disabling abstract command reads from CSRs.
Info : Examined RISC-V core; found 1 harts
Info :  hart 0: XLEN=32, misa=0x40801104
Info : Listening on port 3333 for gdb connections
```

Harness:

```
harness: chip ID 0x43480001 ("CH", interface version 1)
harness: loaded programs/jtag (3 words at 0x000) into engine 0 over host SPI, started
harness: wall 68.0 s (session 67.8 s), 57048726 clocks simulated (0.951 s of chip time at 60 MHz, 0.84 M clocks/s)
harness: 577216 JTAG clocks (TCK rising edges at the pins), 36076 words through engine 0, 53955 SPI frames
harness: pairs: 516136 from OpenOCD, 52101 pad in Pause, 8987 path back from Pause; 8986 early flushes; 368919 TDO bits returned
harness: HOST_STATUS 0x0 (no TX word dropped), FIFO_STATUS 0x20 (both FIFOs empty: every RX word was read in order)
run.sh: PASS
```

| Measure | Value |
|---|---|
| Wall time, session | 68 s (plus about 10 s for the first Verilator build) |
| JTAG clocks at the pins | 577,216 |
| From OpenOCD / padding in Pause / path back from Pause | 516,136 / 52,101 / 8,987 |
| Words through engine 0 | 36,076 |
| Host SPI frames | 53,955 |
| Chip time simulated | 0.95 s at 60 MHz (57.0 M clocks) |
| Simulation speed | 0.84 M clocks/s |

The 0.95 s of chip time is the time this session would take on silicon with
a host at 5 MHz SCK. Host SPI sets the pace: a TX word costs 32 SCK bits and
an RX word 32 more, about 770 clocks, against 256 clocks of engine time.

## Limits

- **Simulation only.** This session has not run on a board. The same processor and the same
  JTAG program did, in one FPGA with the chip ([fpga/debugger](../../fpga/debugger/README.md)). Here the chip is the RTL
  (`src/chameleon.v`) with a behavioral SRAM, not the gate-level netlist.
- **Hazard3 shares Chameleon's clock.** Both run on the 60 MHz simulation
  clock. TCK is Chameleon's pin output, so the DTM sees a real, separate TCK.
- **Idle hint raised to 7.** Hazard3's DTM crosses into the core clock and
  back through synchronizers clocked by TCK, about 9 TCK edges per DMI access.
  The JTAG-DTM's `DTMCS_IDLE_HINT` parameter is set to 7 so OpenOCD idles long
  enough. With the default 4, every DMI access reported busy.
- **Padding is extra clocks.** 10% of JTAG clocks are Pause padding or the
  path back, because the engine clocks whole words. They are visible to the
  target as idle time in Pause.
- **No TRST or SRST.** OpenOCD's reset commands are ignored. Resets go through
  the debug module (`ndmreset`).
- **The host timing model** assumes `DIV` 1.0 and the program as written. A
  different program would need its own word time, or `--check-timing`.
- **Throughput.** 577,000 JTAG clocks in 68 s of wall time. The wall time is
  set by Verilator's speed (0.84 M clocks/s for Chameleon plus Hazard3). The
  0.95 s of chip time is set by host SPI. The G5 spike estimated about 287,000
  JTAG clocks for a short session; this one is twice that, with two more stops
  and a single step. Each stop reads the registers through Hazard3's program
  buffer, since its debug module has no abstract CSR access.
- **OpenOCD's IDCODE line** says `mfg: 0x7ff (<invalid>)` on purpose: the
  IDCODE names no JEP106 vendor.

## Files written by a run

`build/` holds the Verilator model, `jtag.load`, `counter.elf`, and the logs
`harness.log`, `openocd.log`, `gdb.log`. Debug options of the harness:
`--selftest` reads IDCODE without OpenOCD, `--check-timing` polls
`FIFO_STATUS`, and `H2_VCD=file.vcd` dumps a waveform when the model is built
by hand with Verilator's `--trace`. `H2_HARNESS_ARGS` passes options through `run.sh`.
