<h1 align="center"><img src="docs/logo.svg" height="40" alt=""> Chameleon ASIC</h1>

<h3 align="center">A chip that learns new protocols after it is made,<br>and finds the line of code behind a wrong byte on a wire.</h3>

<p align="center">
  <a href="docs/writeup.md"><img src="https://img.shields.io/badge/Read_the_Final_Write--up-1a5fb4?style=for-the-badge&logo=readthedocs&logoColor=white" alt="Read the Final Write-up"></a>
  <!-- The YouTube button: put the link of the video here when it is up. Until then it opens the film of 52 seconds on the website -->
  <a href="https://vigneshnagarajan.me/Chameleon-ASIC/#minute"><img src="https://img.shields.io/badge/YouTube_Demo-FF0000?style=for-the-badge&logo=youtube&logoColor=white" alt="YouTube Demo"></a>
  <a href="https://vigneshnagarajan.me/Chameleon-ASIC/"><img src="https://img.shields.io/badge/Try_It_in_the_Browser-2e7d32?style=for-the-badge&logo=googlechrome&logoColor=white" alt="Try It in the Browser"></a>
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/tree/rtl-freeze-2"><img src="https://img.shields.io/badge/Frozen_Hardware-24292f?style=for-the-badge&logo=github&logoColor=white" alt="Frozen Hardware"></a>
</p>

<p align="center">
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/test.yaml"><img src="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/test.yaml/badge.svg"></a>
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/gds.yaml"><img src="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/gds.yaml/badge.svg"></a>
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/docs.yaml"><img src="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/docs.yaml/badge.svg"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache%202.0-1a5fb4.svg"></a>
  <a href="https://doi.org/10.5281/zenodo.25703352"><img src="https://img.shields.io/badge/DOI-10.5281%2Fzenodo.25703352-1682D4?logo=zenodo&logoColor=white" alt="DOI: 10.5281/zenodo.25703352"></a>
</p>

## Why Chameleon

Chips talk in protocols, such as USB or I2C, and normally somebody picks them before a chip is made. **Chameleon has no whole protocol built in.** It takes a small program, and then its pins speak that protocol. I froze the hardware, so that only programs could change, and only then opened a sealed list of 37 protocols that I had not picked. **It learned all 37:** I had a new program written for each.

The most surprising of its programs is a debugger. I call it **From Byte to Code**: it holds the wire between two other devices with a wrong byte still on it, and asks the processor behind it which line of code is sending. The chip has no special hardware for this.

The [competition's post](https://blog.janestreet.com/protocol-emulator-asic-competition/) says that such a chip is useful for hardware debugging and reverse engineering. This debugger does the first. For the second, the chip can [learn by listening](docs/learning/README.md): it hears an invented protocol, software on the computer beside it, the host, works out the rules, and the chip speaks it.

**Inside are four small engines.** They take turns on one memory, so a program knows exactly when a pin moves. Two lanes do the work on every bit, such as checksums, from settings. The layout, the plan of the chip, has the largest size that Tiny Tapeout offers and meets 60 MHz if its wires come out as planned ([architecture](docs/architecture.md)).

[![The finished layout of the chip runs four programs one after another: UART, USB, a USB charger, and a breakpoint that stops a wire.](docs/images/die.gif)](https://vigneshnagarajan.me/Chameleon-ASIC/inside.html)

Four programs on the finished layout, in a slowed-down simulation. Each light is a wire that switches ([look inside](https://vigneshnagarajan.me/Chameleon-ASIC/inside.html)).

## From Byte to Code

Today the wire and the code are two worlds. A logic analyzer shows the wrong byte, but not who sent it. A debugger shows the code, but not the wire. In between, a person guesses. Chameleon joins them, and the question changes from "what is on the wire?" to "which line put it there?"

In this demo, with a bug of my own, a thermostat asks its memory for an alarm limit and gets 21, not 80. Chameleon holds the wires. The memory only returns what it was told to store. So GDB, the standard debugger, goes back to the earlier write that caused it: a temperature, in a log that was already full, right in front of the limit ([the demo](demos/wire-to-code/README.md)).

Only something that speaks the protocol can hold a conversation politely, in the middle of a byte, with a pause that the protocol allows. And this is a program, nearly all of it written after the freeze. The chip does what must happen in time, and software on the host does what can wait. It has limits: the bus must be able to wait, and you must know which byte is wrong, or have a recording from when it was right ([how that helps](demos/suspect/README.md)).

**It also works when an I2C block moves the bytes,** a circuit beside the processor, as in most products. Then the processor has gone on, but the thread that asked still sleeps in its call. The debugger asks the operating system for it. In a simulation with the kernel of Zephyr, a small operating system, and three threads, the line was right for **719 of 731** bytes ([how](demos/i2c-block/README.md)). And if the function that worked the value out has returned, a second run of the program on the host follows the byte back to it ([who computed it](https://vigneshnagarajan.me/Chameleon-ASIC/who-computed-it.html)).

The simpler case also works on a real wire, between Linux and an FPGA, a chip that takes on any circuit. There my design played the devices too. GDB named the right line of C for **942 of 1,000** bytes, and that is the number to judge by. After I had changed the program in the chip, it was **all 1,000** in a new run ([both runs](fpga/acorn/README.md#the-second-run)). That program was repaired once more since. On one board it then got 998 of 1,000 with new programs, and all 1,000 with others, compiled so that no two calls are joined into one ([the last runs](fpga/acorn/again/RESULTS.md)).

## Results

| Result | What it means |
|---|---|
| **37&nbsp;of&nbsp;37** | protocols from the sealed list pass, in simulations of the design and of the finished layout, whose gates then switch without delay. About half use loads and stores, which became hardware 48 seconds after the list was sealed. Slow protocols were tested much faster than in life ([rules and results](docs/prereg.md), [the gap](docs/evidence.md)) |
| **927&nbsp;of&nbsp;1,000** | protocols invented by a public random number run. The other 73 are refused as too fast ([results](docs/random-protocols/README.md)) |
| **859&nbsp;of&nbsp;1,000** | others were learned by listening on real wires, on five FPGA boards with a learner on the host ([boards](fpga/acorn/README.md#learning-from-a-real-wire)). An earlier 1,000 in simulation gave 875 ([rules and results](docs/learning/README.md)) |
| **18&nbsp;of&nbsp;18** | wrong bytes from known driver bugs were stopped on the wire, once GDB had been told the register and its right value, in simulation and then on an FPGA board. In 14, the repaired code was in the call stack that the chip showed. In 6 of these it was in the function that sent the byte. A driver sends most bytes through one small function, so the author is often a call further up ([each bug](demos/real-bugs/README.md)). On the board, the chip, the processor and a model of each device shared one FPGA ([the run](fpga/debugger/README.md)) |
| **23&nbsp;of&nbsp;24** | other fixed bugs, in simulation: the way back from the wrong byte to its source has up to eight steps, and one of them is in the code that the fix changed. That code was on the call stack in 16. Which step is the mistake, a person has to see ([rules and results](demos/author/README.md)) |
| **9** | of Linux's own drivers work with the frozen design over real wires, on borrowed FPGA boards. On one more, 2,000 of 2,000 pings from Linux were answered over a real Ethernet cable. That board's Ethernet part makes the signals on it ([real hardware](docs/real-hardware.md)) |
| **All&nbsp;2<sup>32</sup>** | instruction words are proved to do what the instruction set says, from every state of the engines and for any length of time. Two differences are known, and both need a program that is overwritten at the very instruction at which an engine waits. The lanes and the memory are outside this proof ([the proof](formal/isa/README.md)) |
| **160&nbsp;of&nbsp;161** | programs were followed along every path. For each I can say which pin edges can come late, who can cause it, and by when the host must answer. A checker from another author accepts every answer. In 26 places a late host does harm in silence, and these are not repaired. The chip itself cannot refuse a late program ([who can make it late](formal/ontime/README.md)) |

**It has met hardware and software that I did not make.** I am a first-year student without a lab, so I borrowed the boards over the internet from [fpgas.online](https://fpgas.online/). The design also read a real flash memory there, and the first day found [a fault that no simulation had shown](docs/real-hardware.md#the-fault-that-no-simulation-had-shown). No chip has been made yet, and a result here that names no board or real wire is simulation. For each claim, [claims and evidence](docs/evidence.md) links the run behind it, and says what that run does not show.

## Explore

| To | Open |
|---|---|
| **Read the whole story** | **[The final write-up](docs/writeup.md)**, ten minutes, or its [full version](docs/writeup-full.md) |
| **Play with it** | [Find the line](https://vigneshnagarajan.me/Chameleon-ASIC/find-the-line.html), [pause a bus](https://vigneshnagarajan.me/Chameleon-ASIC/pause-a-bus.html), [invent a protocol](https://vigneshnagarajan.me/Chameleon-ASIC/invent-a-protocol.html) or [write one](https://vigneshnagarajan.me/Chameleon-ASIC/write-a-program.html), all in the browser |
| **Run it yourself** | [One minute with only Python](docs/running.md), then the [tests, demos and layout](docs/running.md#tests-demos-and-the-layout), then a [borrowed board](fpga/acorn/README.md#run-it-yourself) |
| **See the demos** | [From byte to code](demos/wire-to-code/README.md), [I2C breakpoints](demos/breakpoints/README.md), [a serial line](demos/serial-break/README.md), [a USB cable](demos/usb-break/README.md), [a RISC-V core](demos/jtag-gdb/README.md), [your own driver](demos/your-driver/README.md), [a new program in the middle of a talk](demos/live-swap/README.md) |
| **Understand the chip** | [Architecture](docs/architecture.md), [instruction set](docs/isa.md), [host interface](docs/host-interface.md), [datasheet](docs/info.md), [explainers](docs/explainers) |
| **Add a protocol** | [Step by step](docs/adding-a-protocol.md), [assembler and tools](tools/chameleon), [example programs](programs), [all protocols](docs/protocols.md) |
| **Check the checking** | [Verification](docs/verification.md), [formal proofs](formal/proofs.md), [testbench](testbench/README.md), [recordings of real devices](docs/recordings.md), [real hardware](docs/real-hardware.md) |
| **Ask hard questions** | [What a hardware engineer asks](docs/questions.md), [limitations](docs/limitations.md), [decision log](docs/PLAN.md#14-decision-log), [AI log](docs/ai-log.md) |

This is my solo entry in the [Jane Street protocol emulator ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/), written in [Hardcaml](https://github.com/janestreet/hardcaml). I designed Chameleon and directed its construction. AI agents, mostly Claude Code, wrote the hardware description, tools, tests and docs.
