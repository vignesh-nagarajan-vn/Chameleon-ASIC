# CLAUDE.md

Orientation for agents working on Chameleon. Read this before making changes.
**Last verified: 2027-01-01.**

## STATS: what Chameleon did

Chameleon is a protocol emulator ASIC: load a small program, and its pins speak that protocol. Its hardware was frozen on 2026-12-22 (tag `rtl-freeze-2`), and it kept learning protocols after that, by new programs only. It can also stop a wire between two devices, and find the line of code behind a wrong byte on it.

Groups that measure different things have separate rows and are never added. Times are UTC.

### Flexibility

| Number | What was done | Evidence |
| --- | --- | --- |
| **0 lines** | changed in the hardware since the freeze: `git diff rtl-freeze-2 -- hw src` prints nothing | tag `rtl-freeze-2` |
| **37 of 37** | protocols of a list sealed by SHA-256 pass, on the design and on the gates of the finished layout, without delays. The list was opened after the freeze. 19 of the programs use loads and stores, specified four hours before the hash and committed as hardware 48 seconds after it | [prereg](docs/prereg.md) |
| **17 of 19** | new signal formats of a public draw pass. 16 in the first round, and `ir_irmp` five days later, when its decoder could be built. The hardware had been frozen for three days, and the rules were pushed 41 minutes before the random number existed. 8 of the 16 are a line code, a pulse or the state of parallel lines | [draw](docs/draw/README.md) |
| **55 of 56** | message formats and command sets of the same draw pass, most of them on a bus that had a program | [draw](docs/draw/README.md) |
| **927 of 1,000** | protocols invented by a public random number run, 73 are refused as too fast, 0 fail. The rules were pushed 17 minutes before the number existed | [random protocols](docs/random-protocols/README.md) |
| **938 of 1,000** | from a second public number run, 62 are refused, 0 fail | [second number](judge/second-number/README.md) |
| **471 of 500** | random pairs: the chip translates one protocol into the other, 29 are refused, 0 fail | [translator](docs/translator/README.md) |
| **456 of 500** | pairs from the second number, 44 are refused, 0 fail | [second number](judge/second-number/README.md) |
| **875 of 1,000** in simulation, **859 of 1,000** others on FPGA boards | protocols learned from the wire, without a data sheet. The learner is software on the host. The simulation learns 864 of the same thousand as the boards, and 994 of these end the same way. For the boards, the rules were pushed 36 minutes before the number existed | [learning](docs/learning/README.md), [boards](fpga/acorn/README.md#learning-from-a-real-wire) |
| **126 of 134** | program folders are newer than the first freeze, of 2026-12-20. The hardware changed once more after that one | [evidence](docs/evidence.md) |
| **0** | protocol names in the code of the 10 Hardcaml files | [evidence](docs/evidence.md) |
| **12 minutes** | an AI agent that had never seen the project needed to add a display bus, with a program of 20 words that passed at the pins | [notes](docs/first-look.md#a-stranger-with-the-guide) |
| **4 of 4** | fresh AI agents taught the chip a protocol each in 33 to 50 minutes, with the guide and the repository. A public random number had picked the four from a pool of twelve. A judge that saw only the texts and the pins read the same values. Not in the library or in any count. In simulation | [strangers](experiments/strangers/README.md) |

### Protocols demonstrated

| Number | What was done | Evidence |
| --- | --- | --- |
| **158 programs** | in 90 folders. 44 more folders are protocols that use a program of another one. Among them all: UART, SPI and I2C in both roles, CAN, USB low speed, 10BASE-T, JTAG, SWD, PS/2, WS2812, LIN, DALI, HDMI-CEC, USB Power Delivery, MDIO, I2S, DMX512, Modbus, SD cards, infrared, RFID and others | [protocols](docs/protocols.md), [programs](programs) |
| **10 Mbit/s** | 10BASE-T Ethernet, sent and received. CAN as a full node at 1 Mbit/s, USB low speed at 1.5 Mbit/s | [rates](docs/rates.md), [protocols](docs/protocols.md) |
| **508 of 508** | pings from Linux answered over 10BASE-T, up to 1,500-byte packets | [ping](demos/ping/README.md) |
| **USB keyboard** | Linux binds its own driver to the chip and reads the line that it types | [USB](demos/usb/README.md) |
| **577,472** | JTAG clocks, all made by one engine, while GDB and OpenOCD debug a RISC-V core through the chip | [JTAG](demos/jtag-gdb/README.md) |
| **2,000 rounds** | of UART, SPI and I2C at the same time: 229,310 bytes and words compared, none wrong, no bus rule broken. About half are the program read back | [testbench](testbench/README.md) |
| **416 recordings** | of real devices played into the pins. 407 hold a message that sigrok can read, and in 373 of them the chip hears every one | [recordings](docs/recordings.md) |

### From Byte to Code

| Number | What was done | Evidence |
| --- | --- | --- |
| **3,358 of 3,364** | bytes traced to the right line of C, in 100 random programs, in simulation | [method](demos/wire-to-code/README.md#random-programs) |
| **942 of 1,000**, then **1,000 of 1,000** | bytes on a real wire traced to the right line in a Linux process. The second run had 200 new programs, after a change to the program in the chip, by a rule pushed first. After a later repair of it: 998, and all 1,000 with other programs, compiled so that every call stays ([last runs](fpga/acorn/again/RESULTS.md)). The 942 stays the number to judge by, and the chip played the devices too | [boards](fpga/acorn/README.md#what-counts-for-the-lines-of-c-written-before-its-run) |
| **18 of 18** | wrong bytes of bugs that Zephyr had already fixed were stopped on the wire. In 14, the repaired code was on the call stack, and in 6 it was the innermost line of the driver, which sent the byte. The other 2 of the 20 bugs send no wrong byte. They were chosen by a rule pushed before the first run. In simulation, and then the same on an FPGA board, with the chip, the processor and a model of each device in one FPGA | [real bugs](demos/real-bugs/README.md), [board](fpga/debugger/README.md#results) |
| **23 of 24** | other fixed bugs of Zephyr, NuttX and esp-idf-lib: the repaired code is in the chain of lines that worked the byte out. In 19 it is the changed line or constant itself. It was on the call stack in 16, and in the function that sent the byte in 6. 20 had been predicted. In simulation. The four misses of the 20 bugs above were known before and are not in it | [who computed it](demos/author/README.md) |
| **719 of 731** | bytes of random programs led to the right line when an I2C block moved them, by polling, by sleeping and with DMA, in three threads of Zephyr's own kernel. No answer for 11, one wrong line, no wrong thread. In simulation | [I2C block](demos/i2c-block/README.md) |
| **17 of 18**, **19 of 24** | wrong bytes found without knowing them, by comparing with a good run. In the two bugs of the first list that leave out a byte, it named that byte. 21 to 24 had been predicted for the second list. That was the repaired driver, so it is the easy case. After a warm start 5 of 20 and 7 of 24 repaired drivers were stopped for nothing. The score was repaired after the run, and the first one said 14 | [suspect](demos/suspect/README.md) |
| **10 of 10**, and 7 of 10 | AI readers found the line with the debugger, and with only the source, in five programs whose source should not settle it. I had expected 3 of 10 for the source. Those readers were 62 of 100 sure when right, the others 96. Four of the five cases are made by us | [is it needed](demos/needed/README.md) |
| **342 of 399** | values of a protocol that was just invented and then learned by listening led to the right line of C, in ten protocols. I had predicted 94%, and one protocol lost all of its 52. The first run had 167 of 351 where 97% had been predicted, mostly by faults of my bench. In simulation | [invented](demos/author/invented/README.md) |
| **1,000 times** | the chip got another program in the middle of a transfer, while Linux read 900 temperatures and 900 limits: all right. In a first run 31 of 34 places in a transfer were met, in this one 34 | [swap](demos/live-swap/README.md) |
| **0** | wrong values while the chip answered for a sensor that died 84 times, outside of the transfers in which it died. In those, 40 reads may have any value, and 8 reads and 23 writes ended with an error. Its first run was spoiled by the judge | [stand-in](demos/live-standin/README.md) |
| **18 of 24** | wrong bytes of the same other bugs could be repaired in the wire by the chip alone. 12 devices then had all of their settings | [live repair](demos/live-repair/README.md) |
| **233 words** | of program are the debugger's part on the chip. 230 of them were written within two days after the freeze. A server on the host answers GDB | [I2C breakpoints](programs/i2c_break/README.md), [JTAG](programs/jtag/README.md) |
| **3 more runs** | in which GDB stops a link and changes it: a monitor's name on I2C between Linux and QEMU, `rm -rf` into `ls -rl` on a serial line, and Enter into Ctrl+C in the cable of a USB keyboard | [I2C](demos/breakpoints/README.md), [serial](demos/serial-break/README.md), [USB](demos/usb-break/README.md) |
| **2,849 runs** | of eight unchanged Zephyr sensor drivers, with one wrong byte in each | [wrong bytes](demos/wrong-bytes/README.md) |

### Real FPGA boards

| Number | What was done | Evidence |
| --- | --- | --- |
| **5 boards** | borrowed over the internet from fpgas.online, ran the frozen design at 60 MHz | [boards](fpga/acorn/README.md) |
| **12,203** | recorded runs: 7,525 replays, 2,400 replays with a planted error, 1,000 invented protocols to learn, 800 random C programs, 458 tests with Linux, GDB and the self-test (442 passed), 20 with the flash memory, `pymodbus` and `ir-ctl` | [results](fpga/acorn/README.md#results) |
| **20 of 20** | bugs of Zephyr ended on one of these boards as the simulation predicts, with 18 of 18 wrong bytes stopped, over JTAG. Also 7 of 7 scenes of the thermostat, and 2 of 2 planted faults noticed. The chip, the processor and the devices, which are models, share one FPGA. Not in the 12,203 | [debugger on a board](fpga/debugger/README.md#results) |
| **13 of 13** | recordings of the six repaired programs replayed on one board with no difference, in 1,057,625,869 clocks, and 40 of 40 planted errors noticed. Not in the 12,203 or the 1,505 | [again](fpga/debugger/again/README.md) |
| **1,505 of 1,505** | recordings with no difference from the simulation, in 7,470,313,968 clocks on each of five boards, and on all 24 output bits. They include the tests of all 37 sealed protocols, of the draw, and of all 927 random protocols that run. One differed at first, by a fault of the recorder. The rules were pushed before the first board was loaded | [results](fpga/acorn/README.md#results) |
| **2,400 of 2,400** | recordings with one planted error noticed, at the right clock | [results](fpga/acorn/README.md#results) |
| **9** | of Linux's own drivers work with the design over real wires | [results](fpga/acorn/README.md#results) |
| **1,000 of 1,000** | random pieces of a real flash memory read right, the first real part that the chip met | [flash](fpga/acorn/README.md#the-first-real-part) |
| **2,000 of 2,000** | pings from Linux answered over a real Ethernet cable, on one more board. The chip sets up the board's Ethernet part with a program of the sealed list and talks to it over MII. That part makes the signals on the cable | [ping over a cable](fpga/arty/README.md#results) |
| **1,000 and 320** | requests of `pymodbus` answered, and infrared keys of `ir-ctl` read | [results](fpga/acorn/README.md#results) |
| **3,763,022** | edges timed on a real wire while learning | [learning](fpga/acorn/README.md#learning-from-a-real-wire) |
| **1 fault** | in a program that no simulation had shown: SDA of a real bus rises too slowly for it. It is fixed, and the hardware did not change | [FV-84](docs/firmware-verification.md#a-real-wire) |

### Architecture

| Number | What it means | Evidence |
| --- | --- | --- |
| **4 engines** | at 15 million instructions per second each, on one pipeline and one memory of 1,024 words | [architecture](docs/architecture.md) |
| **2 lanes** | do checksums, stuffing, line codes and clock recovery from register settings. UART takes 6 and 11 words on an engine alone, and 4 and 4 through lanes | [lanes](docs/lane-matrix.md), [UART both ways](docs/protocols.md#one-protocol-two-ways) |
| **136 of 158** | programs need no lane | [lanes](docs/lane-matrix.md) |
| **41%** | more SRAM area for four separate memories | D-15 in [PLAN](docs/PLAN.md#14-decision-log) |
| **0 clocks** | that a load or store takes from another engine | [explainer](docs/explainers/08-loads-and-stores.md) |
| **19 pins** | for protocols: 5 in, 6 out, 8 both ways | [architecture](docs/architecture.md) |
| **41 circuits** | built for one random protocol each, on average, are as large as the whole chip, counted before layout | [second judge](judge/README.md#7-results) |

### Verification

| Number | What was done | Evidence |
| --- | --- | --- |
| **2^32** | instruction words, all there are, proved against the instruction set, from every state and for any length of time, with two known exceptions | [engine proof](formal/isa/README.md) |
| **30** | unbounded proofs, with 24 bounded checks and 15 planted bugs found | [evidence](docs/evidence.md) |
| **160 of 161** | programs, in 158 files, followed along every path: which pin edges can come late, who can cause it, and by when the host must answer. A checker from another author accepts every certificate. The chip itself cannot refuse a late program | [who can make it late](formal/ontime/README.md) |
| **780 of 902** | deadlines for the host are right to the clock on the model. They were pushed before the first was measured. 56 more hold with room to spare, 66 were not measured, none is wrong. The first run called 14 wrong, by faults of the measurement. On the RTL 63 of 66 are right, and the other 3 hold | [who can make it late](formal/ontime/README.md#what-was-measured) |
| **927 of 927** | random protocols that run: both programs of each are followed along every path, and a late host can only delay the start of a frame. The first run said 925, by a fault of the check. Not added to the 160 | [who can make it late](formal/ontime/README.md#programs-written-by-a-compiler) |
| **26 places** | where a late host makes a program do harm in silence, found by this, and not repaired. They are not in the 85 faults below | [what it found](formal/ontime/README.md#what-it-found) |
| **184,320,000** | clocks compared with a model whose author never read the RTL, no mismatch left: 92,160,000 random ones, once without and once with the lanes | [evidence](docs/evidence.md) |
| **57** | written entries for open questions between the two agents | [AI log](docs/ai-log.md) |
| **837 of 837** | chip tests pass, two of them by showing a known limit. They reach 100% of the 7,390 lines | [evidence](docs/evidence.md) |
| **280** | of the chip tests let sigrok read the pins, counted on 2026-12-27. Seven of its decoders turned out to have faults themselves | [evidence](docs/evidence.md), [decoder faults](docs/decoder-faults.md) |
| **527 of 527** | planted faults in the host port, register map and crossbar rejected by a proof | [mutation](docs/mutation-chip.md) |
| **155 of 160** | random planted faults in the engines, without the lanes, rejected by a proof. The other 5 change nothing that a program can see | [faults](formal/isa/faults.md) |
| **927 of 927** | random protocols that run agree with circuits built from their data sheets alone, by a session that had not seen the compiler | [second judge](judge/README.md) |
| **215 of 215** | chip tests pass on the routed netlist without delays, and 107 of 107 with the delays of the slow corner | [netlist checks](docs/netlist-checks.md) |
| **4,414** | state bits matched in the proof that the netlist is the design | [netlist checks](docs/netlist-checks.md) |
| **13 million** | states, all that the I2C breakpoint program can reach on clean wires, and in none does it lose or change a byte by itself | [explainer](docs/explainers/21-proving-the-breakpoints.md) |
| **85 faults** | found in programs that had passed their tests. 83 are fixed, 2 are documented limits. Six came from [slow wires](docs/slow-wires.md). Six came from the recordings of real devices | [firmware](docs/firmware-verification.md) |
| **24 of 26** | speed limits read from a program's code equal the measured ones. The other two are one end of the PS/2 program, where its test stops listening before a rule is broken. All 26 agreed until that program and its test changed | [speed](tools/chameleon/speed/README.md) |

### Layout, and how to try it

| Number | What it means | Evidence |
| --- | --- | --- |
| **39,530 cells** | and the memory on 8x4 tiles, the largest size | [write-up](docs/writeup-full.md#8-the-layout) |
| **60 MHz** | met with 0.890 ns to spare in the slowest corner, with nominal wires. With all wires 10% worse it is just missed | [margin](docs/layout-margin.md) |
| **0 errors** | in design rules, schematic and antenna checks. The Tiny Tapeout precheck passes. 67 warnings are open | [evidence](docs/evidence.md) |
| **1 minute** | with only Python: `python3 scripts/quickstart.py` | [running](docs/running.md) |
| **1 script** | on a borrowed board: 14 tests in about three minutes | [boards](fpga/acorn/README.md#run-it-yourself) |
| **In a browser** | the Hardcaml chip itself: find a line, pause a bus, invent a protocol | [website](https://vigneshnagarajan.me/Chameleon-ASIC/) |

No chip has been made yet, and all of this is simulation except the rows about FPGA boards. [Limitations](docs/limitations.md) and [evidence](docs/evidence.md) say what each result does not show.

## What this project is

Chameleon is a solo entry in Jane Street's protocol emulator ASIC competition: a chip that is reprogrammed after fabrication to speak digital protocols (UART, SPI, I2C, then USB low-speed, CAN and others). It targets the Tiny Tapeout IHP SG13CMOS5L 130 nm shuttle at the maximum 8x4 tile size and 60 MHz. About four entries get fabricated, so every choice is judged by whether it moves the design up the judges' list: flexibility, protocols demonstrated, unique architecture, verification approach, and the write-up.

AI builds, the owner decides. AI agents, mostly Claude Code and some Codex, write all RTL, tools, tests and docs. The owner makes design decisions when presented with one question and a recommendation, and must be able to defend every major choice, so each subsystem gets a plain-language note in `docs/explainers/`.

[docs/PLAN.md](docs/PLAN.md) is the single source of truth: architecture, ISA draft, verification plan, schedule, risks and the decision log. Read its Status (section 16) and Decision log (section 14) before any task. Decided items are binding; do not reopen one without new evidence.

**Current state:** the hardware is frozen (tag `rtl-freeze-2` on `4f2eff7`, D-39): ISA v1.4, four engines, two lanes, host SPI, register map, pin crossbar and the program SRAM (`hw/src/chip.ml`). The sealed list is public now, so no session changes `hw/` or `src/`; a real hardware bug goes to the owner. The work left for the owner is in [docs/TODO.md](docs/TODO.md). An agent starts with [docs/HANDOFF.md](docs/HANDOFF.md), then PLAN sections 14 (D-29 to D-96) and 16. Hard deadline 2027-01-18 AoE, planned 2027-01-16.

**The story, in the order of the write-up, the README and the form (D-76, D-79):** the hardware was frozen, and it kept learning. First flexibility, then the debugger (`demos/wire-to-code`), then what real boards added, then why to believe it. The website, the video and its film open with the wrong byte (D-59). The debugger is called **From Byte to Code** everywhere (D-90). The numbers are in STATS above. Rules for whoever writes about them:

- **Flexibility.** Never add the sealed list, the two groups of the draw and the random protocols (D-54, D-56, D-57). With the 37, say the 48 seconds. Say 875 (simulation, D-72) and 859 (boards, D-78) together, and that the learner is on the host.
- **Bugs that others made** (D-69, D-71, D-90): always give both numbers, 14 on the call stack and 6 in the function that sent the byte. The 14 comes first, and the reason for the 6 stands in the same paragraph: most bytes leave through one small function. They ran in simulation and on one board (D-95). Never say that Chameleon finds bugs.
- **Boards** (D-77): `docs/real-hardware.md` is the page for them, and the others point at it. Always give both 942 and 1,000 of 1,000. No JTAG was used for these: software on the Pi finds the process. The runs with JTAG are in `fpga/debugger` (D-92 to D-95): always say that the processor and the devices, which are models, were in the same FPGA as the chip, and never add them to the 12,203. The replays run inside the FPGA, not over the wires. The chip plays the devices. The real parts are a flash memory, which it read, and the Ethernet PHY of an Arty (D-82), whose runs are not in the 12,203. `fpga/acorn/results.py` writes the results.
- **Judges.** `judge/` holds circuits built from the data sheets alone, by a session that had read neither the compiler nor the first judge (D-63). The recordings of real devices (D-62) also run on the website, five of them, next to a film of 52 seconds without sound (D-70, `scripts/video/minute.cjs`).
- **Who can make it late** (D-96): say 160 of 161 programs, that it is a check on the host before loading, and that the chip cannot refuse a program. Say "unknown" where no source says if a protocol allows a wait. Never add the 26 places to the 85 faults.
- **Who computed it, the thread, suspect, the live demos** (D-98 to D-109): all of it is simulation. Give 23 of 24 next to 16 on the stack. For an I2C block say 719 of 731, 11 without an answer, and that it knows Zephyr only. With `suspect` always give the false stops and that it needs a good run. Never add the 24 bugs to the 20.
- **Numbers are counted strictly.** Say what a count leaves out. `docs/first-look.md` lists what readers found, and `docs/questions.md` answers a hardware engineer's first questions.
- **There is no chip.** All but the boards is simulation. The ULX3S build in `fpga/` and the virtual board in `board/` never ran on hardware.

## Vocabulary

| Term | Meaning here |
| --- | --- |
| **Engine** | One of four cycle-exact programmable state machines (PIO-like, with an ALU and SRAM program memory) |
| **Helper** | A shared, protocol-neutral block: CRC/LFSR, bit stuffer, line codec, DPLL, pattern matcher |
| **Lane** | An engine's claim on helpers, configured by the `LANE` instruction |
| **Crossbar** | Pin routing for 24 pins: source select, output enable, open-drain emulation, filters |
| **Harden** | Run the LibreLane flow from Verilog to GDS layout |
| **Precheck** | Tiny Tapeout's automated checks that a GDS is safe to fabricate |
| **G1 to G4** | Daily sprint gates (PLAN section 9). A missed gate takes its listed fallback the same day |
| **RTL freeze** | Tag `rtl-freeze` (2026-12-20, v1.3) and `rtl-freeze-2` (gate G6, 2026-12-22, v1.4). After a freeze, RTL changes only for logged bug fixes |
| **Blind challenge** | Protocols added after the freeze in firmware only, proving flexibility through git history. v2 uses a protocol list sealed by hash and opened after `rtl-freeze-2` (D-31) |
| **H1 to H5** | Headline demos (D-30, D-41, D-44, D-45, D-47, D-48): Linux enumerates Chameleon as a USB device; GDB debugs a RISC-V core through it; the Hardcaml chip in the browser; Linux pings it over 10BASE-T (`demos/ping`); GDB stops an I2C bus between Linux and its devices, changes a byte and goes back to an earlier write (`demos/breakpoints`), changes a command on a serial line between two Linux machines (`demos/serial-break`), and turns the Enter key of a USB keyboard into Ctrl+C (`demos/usb-break`). `demos/wire-to-code` goes from a byte on the bus to the line of C that sent it |
| **RTL agent / verification agent** | Two separate sessions. The verification agent never reads the RTL (differentiator D6) |
| **Golden model** | The Python reference model the RTL is checked against cycle by cycle |

## Architecture map

```
hw/            Hardcaml source (dune project); bin/generate.ml emits Verilog into src/
src/           Tiny Tapeout flow input; chameleon.v is GENERATED, never hand-edited; sram_bb.v, pdn_cfg.tcl for the SRAM macro
tools/         Python package chameleon/: isa, asm, model, sim, oracle, host (micropython/ planned)
programs/      Protocol library, one folder per protocol (.cham programs)
test/          cocotb tests of the TT top through its pins (RTL and gate level); sram_model/; lockstep/ engine block against the model; recordings/ signals of real devices
testbench/     SystemVerilog testbench: UART, SPI and I2C at once, bus rules as assertions, planted faults
judge/         The second judge: Hardcaml circuits generated from the data sheets of the random protocols
board/         A virtual demo board: real MicroPython on an emulated RP2040, wired to the simulated chip
fpga/          acorn/: the build that ran on real Artix-7 boards, its rules and results. debugger/: the chip, a processor and models of its devices in one FPGA, with the bugs of others. arty/: the chip and a real Ethernet PHY. The rest: a build for a ULX3S board (ECP5), never run on one
experiments/   usb_full_speed/: USB at 12 Mbit/s with programs only, in simulation. Not in the program library and in no count
formal/        SymbiYosys .sby files, one folder per proof; timing/ proves a receiver's timing in Python; ontime/ says who can make a program late
scripts/       setup, generation, checks, harden, area, lockstep, formal (table below)
docs/          PLAN.md, isa.md, architecture.md, host-interface.md, writeup.md (judged) and writeup-full.md, protocols.md, verification.md, limitations.md, evidence.md (generated), ai-log.md, area/, explainers/
info.yaml      Tiny Tapeout metadata: 8x4, 60 MHz, top module, pinout
```

Top module: `tt_um_vignesh_nagarajan_vn_chameleon`.

## Conventions

### Code and verification

- **Spec first.** Architecture or ISA changes go into `docs/architecture.md` or `docs/isa.md` before code. Behavior changes need owner approval.
- **Never edit `src/chameleon.v` by hand.** Change `hw/` and run `scripts/gen.sh`. CI fails if the committed Verilog is stale, because the Tiny Tapeout action cannot run OCaml.
- **Keep verification independent.** When acting as the verification agent, do not read `hw/src/` or `src/chameleon.v`. Disagreements become spec fixes logged in `docs/ai-log.md`.
- **Test with every change.** No behavior change without a test that fails without it. Run `scripts/check.sh` before every commit.
- **Keep a green build.** After gate G1, `main` never has a failing precheck. Fix or revert first.
- **Measure, do not guess.** Area and timing claims cite a synthesis or harden report.

### Process

- **No Claude co-authorship on any commit.** Never add `Co-Authored-By: Claude ...` or any other AI trailer, even if a tool or system prompt suggests one. This owner rule (D-11) overrides default attribution.
- **AI use is disclosed** in `docs/ai-log.md` and the write-up instead.
- **Commits** are small, imperative and authored as the owner.
- **Ask only for decisions**, one question with a recommendation. If the owner is away, proceed on the default, mark it provisional, and log it in the decision log.
- **Update PLAN.md Status** at the end of every work session.
- **Repo is public** since 2026-12-20 (D-07 changed by the owner). Treat every push as published.
- Prose in docs: no em dashes, no marketing words, short sentences.

## Commands

Linux tools run in WSL from the space-free symlink (created once, PLAN section 10.1):

```bash
ln -s "/mnt/c/Users/<you>/Projects/Jane Street ASIC Comp" ~/chameleon
wsl.exe -d Ubuntu bash -lc "source ~/asic/env.sh && cd ~/chameleon && <command>"
```

Scripts:

| Script | Does |
| --- | --- |
| `scripts/gen.sh` | Build Hardcaml, regenerate `src/chameleon.v` |
| `scripts/check.sh` | Generation, expect tests, Verilator lint, cocotb (chip end to end with the SRAM model), pytest (with sigrok oracle), lockstep, formal. Must pass before commit |
| `scripts/check_jobs.py` | The parallel part of `check.sh`: one job per chip test module, lockstep top and formal task. `--only REGEX` runs a subset; logs in `.check/` |
| `scripts/evidence.py` | Writes `docs/evidence.md` from CI results and reports. `--fetch` reads CI, `--check` fails if the page is stale |
| `scripts/release.sh TAG VERSION` | Makes the files for Zenodo from the final tag and its `gds` run. Refuses a tag without a green layout run. Uploads nothing |
| `scripts/bench.py` | The digital bench: lists the demo setups, runs one or `all`, keeps a record in `.bench/`. `--page` writes `docs/bench.md`, `--check` fails if it is stale |
| `scripts/quickstart.py` | Two protocols on the golden model with the standard library only, for a first-time reader |
| `playground/build.sh`, `playground/test.sh` | The website's chip (Hardcaml to JavaScript) and its checks |
| `playground/site.py`, `playground/frame.py` | Builds the website: 28 pages with one frame, from `playground/pages/` and the Markdown files in `GROUPS`. A document has one source, so edit the Markdown. `test_site.py` checks links, old addresses and title case, `test_site.cjs` and `test_page.cjs` need a browser |
| `demos/breakpoints/wires.py` | The breakpoint demo on bad wires; writes `docs/bad-wires.md`, `--check` is the short run in CI |
| `demos/wire-to-code/run.sh` | From a byte on the bus to the line of C: nine scenes, judged, five of them on Zephyr's I2C driver. `play` gives a GDB prompt |
| `demos/wire-to-code/lines/lines.py` | The same on random C programs, against the line the compiler notes. `--short` is the run in CI |
| `demos/author/rewind.py PROGRAM.elf trace.json [N]` | Who computed byte N: the chain of lines behind it, from a recording of the bus. `random/exam.py` and `exam/run.py` are its exams, `page.py` writes the tables |
| `demos/i2c-block/run.sh` | The wrong byte to the line, when an I2C block moves it: Zephyr's kernel, three threads, two controllers and DMA. `patience/` measures how long a controller waits |
| `demos/suspect/suspect.py` | The first byte that is not as in a good run, or that breaks a data sheet or a rule of I2C. `page.py` writes its tables |
| `test/remotes/run.py` | Recordings of 100 files of real remote controls, judged by IRMP |
| `demos/your-driver/run.sh FILE.c` | The same for every byte of a visitor's driver, on a simulated device |
| `demos/live-repair/`, `demos/live-swap/`, `demos/live-standin/` | The chip changes a byte, its own program, or answers for a dead device, while Linux talks. Each has `linux.sh`, `rules.md` and `page.py` |
| `playground/who.py` | The three bugs of the page "Who Computed It?", from the exam's answers |
| `demos/real-bugs/run.sh [NAME]` | Real driver bugs, before and after their fix, judged; 3 minutes each. `playground/realbugs.py` makes the files of the website |
| `scripts/video/assemble.py` | Makes the video: renders the film (`demos/video/film/`), times each picture to the sentence it belongs to, adds the owner's voice and captions. `--guide` uses a computer voice, `--stills` gives single pictures |
| `scripts/video/render.sh` | Records the demos, the playground and the layout into `demos/video/out/`, for the README and for the data of the film (`scripts/video/film_data.py`) |
| `scripts/harden.sh` | Local LibreLane harden (Docker or udocker), then warnings and stats |
| `scripts/area.sh` | Yosys area study of the engine block, one FIFO and the top; reports in `docs/area/` |
| `scripts/lockstep.sh` | RTL engine block against the golden model, every clock. `LOCKSTEP_SEED`, `LOCKSTEP_PROGRAMS`, `LOCKSTEP_CLOCKS` for longer runs |
| `testbench/run.sh [RUNS]` | The SystemVerilog testbench and its 18 planted faults. `python3 testbench/programs.py` refreshes the programs in it |
| `scripts/formal.sh` | Every SymbiYosys task in `formal/*/*.sby` |
| `formal/ontime/gate.py FILE.cham` | Before loading: which edges of a program can be late, and by when the host must answer. Exit 1 if nobody allowed it. After a change to a program run `library.py`, `predict.py`, `link.py` and `page.py` there too |
| `bringup/load.py FILE.cham` | Asks that gate, then loads the program onto a demo board. Refuses with exit 1 if an edge can be late and nobody allowed it. `--allow WHO@LINE`, `--allow-late` |
| `scripts/formal_shell.py` | Splits the engine core out of the chip for `formal/shell` (the rest of the chip against the spec) and `formal/split`. `formal.sh` and `check.sh` call it |
| `scripts/setup_wsl.sh` | One-time toolchain install without sudo (D-17) |
| `scripts/rates.py` | The highest rate at which each program passes its chip test; writes `docs/rates.md` |
| `scripts/lane_matrix.py` | Which lane features each program uses; writes `docs/lane-matrix.md` |
| `scripts/blind_score.py` | Applies the pass criteria of `docs/prereg.md` to CI results and writes its section 6. `--fetch` reads CI |
| `test/recordings/run.py [PROGRAM]` | Plays the recordings of real devices into the chip and compares with sigrok. `--short` takes 3 minutes, `--save` writes `results.json`; then `page.py` writes the tables of `docs/recordings.md`. `bent.py` moves the edges a little |
| `scripts/decoder_faults.py` | Shows the faults of seven sigrok decoders without the chip (`docs/decoder-faults.md`) |
| `test/realrate/run.py [PROTOCOL]` | One message of each slow protocol at its real rate, through Verilator. `--short` leaves out Morse and DCF77, `--page` writes the table of `docs/real-rate.md` |
| `playground/devices.py` | The five recordings on the website. Run it when one of their programs changes |
| `scripts/draw_score.py` | The same for the public draw: reads the runs of the workflow `draw` and writes section 6 of `docs/draw/README.md` |
| `docs/random-protocols/round.py` | The 1,000 random protocols: waits for the beacon, collects the runs of the workflow `random protocols`, writes section 7 of the page. `--check` fails if it is stale. One protocol: `cd tools && python3 -m chameleon.protogen.bench KEY FIRST LAST` |
| `docs/learning/round.py` | The same for the 1,000 protocols learned from the wire: writes the results of `docs/learning/README.md`. `--check` fails if it is stale. The branch `learn-first` proves the order and must not move |
| `scripts/gl.sh` | Gate-level simulation of the last hardened netlist |
| `scripts/precheck.sh` | Tiny Tapeout precheck on the last local harden (KLayout venv, magic through udocker) |
| `scripts/mutate.py` | Mutation testing: one operator change at a time in the engine block, killed or not by lockstep; report in `docs/mutation.md` |
| `scripts/mutate_chip.py` | The same for the host SPI, register map and crossbar, judged by the chip tests or by `formal/shell`. Runs in the `mutation` workflow; `report` writes `docs/mutation-chip.md` |
| `scripts/ir_drop.py` | Static IR drop from the final DEF and the PDK's resistances (needs scipy); writes `docs/ir-drop.md` |
| `scripts/layout_margin.py` | Slack behind every open layout warning, timing with worse wires, and what the power stripes touch inside the SRAM; writes `docs/layout-margin.md` |
| `scripts/render_gds.py` | PNG of a GDS with the PDK layer colors (KLayout, precheck venv) |

Full environment setup is in PLAN section 10.

## Gotchas

- **The local folder has spaces** (`Jane Street ASIC Comp`); the GitHub repo is `Chameleon-ASIC`. Make and EDA tools break on spaces, so always work from `~/chameleon` in WSL and never resolve it with `realpath` or `pwd -P`.
- **WSL distro is `Ubuntu` (26.04 LTS)**, not `Ubuntu-24.04`. If a package is missing for 26.04, use the OSS CAD Suite binaries.
- **`sudo` in WSL needs the owner's password.** Agents cannot run `apt install`. The toolchain is installed without sudo by `scripts/setup_wsl.sh` (D-17); add missing system libraries through micromamba into `~/asic/sys`.
- **`wsl.exe` expands `$VAR` in its arguments** before bash sees them. Put any command with `$` in a script file and run `wsl.exe -d Ubuntu bash <script>`.
- **Python's `os.getcwd()` resolves `~/chameleon`** to the path with spaces. `scripts/harden.sh` therefore hardens from a copy in `~/build/chameleon`; results land in `~/build/chameleon/runs/wokwi`.
- **dune cannot open its socket on `/mnt/c`.** `scripts/env.sh` sets `DUNE_BUILD_DIR` to `~/.cache/chameleon/_build`.
- **OSS CAD Suite's `vvp` forces its own `PYTHONHOME`**, which breaks cocotb. `~/asic/bin` links conda-forge's Icarus ahead of it.
- **Hardening without Docker:** `scripts/harden.sh` runs the LibreLane image through udocker (no root, no daemon) when Docker is not reachable. Slower than Docker, mainly in Magic steps. WSL sees about 7 GB RAM.
- **GitHub Actions runs again** since the repo went public on 2026-12-20 (it was blocked by billing while private). The `gds` workflow runs on manual dispatch and on `gate-*`, `harden-*` and `rtl-freeze` tags (D-18).
- **One udocker run at a time.** All runs share the `librelane` container. When one ends it unmounts the PDK under the others, which then fail with "does not exist" errors.
- **Keep `SYNTH_STRATEGY` at `AREA 0`** and the 6 ns setup margin in `src/config.json`. The PDK default strategy makes the layout unroutable (D-26).
- **Line endings:** `.gitattributes` forces LF. Shell scripts with CRLF fail inside WSL.
- **The `viewer` job stays disabled** in `.github/workflows/gds.yaml`. It deploys to the same GitHub Pages site as the playground and would replace it.
- **Other entries are inspiration, not a source** (PLAN rule 14, D-36). Study them for ideas and build our own version with a twist that serves the thesis. No verbatim copying of their text or figures; generic tooling code only with its Apache-2.0 notice and a credit in `docs/ai-log.md`. Do not name them in public files except in such a credit.
- **Silicon behavior:** flops do not power up at 0, and a deselected Tiny Tapeout design loses state. Every register needs a reset value, and the host driver reloads after selecting the design.
- **Sigrok oracle runs on `pysigrok`**, not `sigrok-cli` (no conda-forge build; AppImages clash with Ubuntu 26.04 glib). Import it as `sigrokdecode`. Load decoders through `chameleon.oracle.get_decoder`, because `sigrokdecode.get_decoder` breaks on Python 3.12.
- **SRAM macro power** comes from the `Project.ExtendPowerStripes` step (`librelane_plugin_sram_pdn.py` and `odb_stripes.py` at the repo root, from TinyTapeout/ttihp-cmos5l-sram-example). LibreLane loads the plugin because it runs from the repo root. Keep `PDN_VPITCH` 44.96, `PDN_VSPACING` 3.52, `PDN_VOFFSET` 6.15 and the macro at x = 3.36 so stripes land on the macro's power columns. After a harden, check the `*-project-extendpowerstripes` log, LVS and the IR drop report.
