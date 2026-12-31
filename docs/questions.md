# Questions a Hardware Engineer Asks

Short answers, each with the page behind it. Several of these came from readers of the [write-up](writeup.md). The answers rest on simulation, on reports of the layout tools and, where they say so, on runs on [FPGA boards](../fpga/acorn/README.md).

**Has it run on hardware?** Yes, on FPGA boards, and not yet as a chip. I own no board, so I borrowed five from [fpgas.online](https://fpgas.online/). The frozen RTL ran on them at 60 MHz, 11,759 recorded runs in all. Nine of Linux's own drivers used it over real wires, it read a real flash memory, it learned 859 of 1,000 invented protocols from a real wire, and every recorded test gave the same pins as in simulation, on each clock ([rules and results](../fpga/acorn/README.md)).

**How can an engine with 15 million instructions per second receive 10 Mbit/s?** It does not look at the bits. A lane samples the pin at 60 MHz, three times for each half of a Manchester bit, and moves its sample point with every edge. It decodes, finds the start of the frame and computes the CRC. The engine takes the finished words, 32 bits at a time ([architecture](architecture.md)). The price is little room for edges that move: 8.3 ns, where the standard asks for 13.5 ([proof](../formal/timing/README.md)).

**What if both lanes are taken?** Then a third protocol has to do its bit work with instructions, or wait. Most protocols never ask for a lane: 22 of 158 programs use one ([which ones](lane-matrix.md)). CAN as a full node, USB and Ethernet in both directions each take both, so only one of these fits at a time.

**What if the memory is full?** The four engines share 1,024 words. Half of all programs have 33 words or fewer, and the largest, a USB keyboard, has 397. The host can load a new program while up to three engines run. If all four run, a write is dropped and a status bit says so ([host interface](host-interface.md)).

**How fast is each protocol?** The full write-up has a [table](writeup-full.md#2-a-chip-that-knows-no-protocol) of the common ones. [rates.md](rates.md) says what stops each one, also with 10 ns of delay in every pad.

**How long does a pin take to react?** An input is seen three clocks after it changes at the pad, 50 ns, because it passes two flip-flops against metastability and one register. An output changes two clocks after its instruction. An engine looks every fourth clock ([architecture](architecture.md)).

**Does an open-drain bus work?** The crossbar has a mode for it: it drives low, or lets go. The pull-up resistors belong on the board. A 5 V bus needs a level shifter, and USB, Ethernet, CAN and RS-485 need their own transceivers or circuits. Of these, only Ethernet has been tried, [through a real part](../fpga/arty/README.md).

**Simulation is slow. Does Linux not run into its timeouts?** It could. The chip runs about 70 times slower than in life in the [Ethernet demo](../demos/ping/README.md), and in some runs the bridge stops Linux while the chip works. So a timeout that Linux would hit on a desk may not show ([what the bench cannot show](bench.md#what-a-simulated-bench-does-not-show)). For I2C one scene measures it.

**You wrote the program that it debugs, so does it work on real bugs?** I took 20 bugs that Zephyr had already fixed, by a rule that was public before the first run. 18 of them sent a wrong byte, and the chip stopped on each. In 6, the innermost line of the driver was in the code that the fix had changed, and in 14 some line of the call stack was. In the other 4 it was not. Somebody has to know which byte is wrong, and a stand-in takes the place of the kernel ([each bug](../demos/real-bugs/README.md)).

**Is that better than reading the source?** Not shown. For nine of these bugs, AI agents got the symptom and the tool, and all nine named the right line. One more agent got the source and no tool, and named the same nine ([blind readers](../demos/real-bugs/blind.md)). What the tool adds is a way to test a guess: change a variable in GDB, and look at the byte on the bus.

**Why does one byte take 42 ms in the debugger?** Most of it goes into reading the registers and the stack of the processor over JTAG, for every byte written ([demo](../demos/wire-to-code/README.md)). A breakpoint alone stops only at the bytes that it names.

**Are 32 slew warnings safe?** The slowest edge takes 3.21 ns, and the cell library describes edges up to 2.51 ns. So the tool had to extrapolate the delay of those paths. It would have to be wrong by more than 1.17 ns to matter ([each warning](layout-margin.md)).

**How much area and power?** The chip takes 0.588 mm² before placement, and 0.140 mm² of it is the SRAM ([area](architecture.md#8-area-measured-for-the-engine-block)). The power report says 23.8 mW, with assumed activity and not with a real program ([IR drop](ir-drop.md)).

**What happens on the day a chip arrives?** A script loads a self-test, and a table says which wire to check for each row that fails. A [longer test](../board/gates/README.md#a-longer-first-day-test) then notices 84 % of all stuck gates in simulation, in under a minute. Both already run on a [virtual board](../board/README.md) with the real MicroPython ([explainer](explainers/28-the-first-day-rehearsed.md)).

**What do you expect to break first?** The Ethernet receiver, because it has the least room. Then anything that depends on how evenly the pins pass both edges, and I know of no measurement of that for this process ([pin delays](pin-delay.md)).
