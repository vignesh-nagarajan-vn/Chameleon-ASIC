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

Chips talk in protocols, such as USB or I2C, and normally somebody picks them before a chip is made. **Chameleon knows none.** It takes a small program, and then its pins speak that protocol. I froze the hardware, and only then opened a sealed list of 37 protocols that I had not picked. **It learned all 37 of them.**

[![The finished layout of the chip runs four programs one after another: UART, USB, a USB charger, and a breakpoint that stops a wire. The wires that switch light up, and the signal on the pins runs below. The hardware changes by 0 lines.](docs/images/die.gif)](https://vigneshnagarajan.me/Chameleon-ASIC/inside.html)

Four programs on the finished layout, in a slowed-down simulation. Each light is a wire that switches ([look inside](https://vigneshnagarajan.me/Chameleon-ASIC/inside.html)).

It can also debug the devices around it. In this demo, with a bug of my own, a thermostat's memory answers 21, not 80. Chameleon pauses the wires with that byte still on them and halts the processor. Then GDB, the standard debugger, goes back to the write that caused it, and names the line of code that did it:

<table align="center"><tr><td>
  <img src="docs/images/wire-to-code.svg" width="800" alt="Three steps. On the wire, the memory chip answers 21 where 80 should be, and the chip holds the clock. Now, update_alarm at thermostat.c line 37 reads it. Before, log_reading at line 30 wrote it: a third reading in a log for two, and right behind that log sits the limit.">
</td></tr></table>

| Result | What it means |
|---|---|
| **37&nbsp;of&nbsp;37** | protocols from the sealed list pass, on the design and on the finished layout ([rules and results](docs/prereg.md)) |
| **927&nbsp;of&nbsp;1,000** | protocols invented by a public random number run. The other 73 are refused as too fast ([results](docs/random-protocols/README.md)) |
| **859&nbsp;of&nbsp;1,000** | others were learned by listening on real wires, on five FPGA boards with a learner on the host computer ([boards](fpga/acorn/README.md#learning-from-a-real-wire)). An earlier 1,000 in simulation gave 875 ([rules and results](docs/learning/README.md)) |
| **18&nbsp;of&nbsp;18** | wrong bytes from known driver bugs were stopped on the wire. In 14, the function that was later repaired was among the calls behind the byte. In 6, it was the one that sent it ([each bug](demos/real-bugs/README.md)) |
| **508&nbsp;of&nbsp;508** | pings from Linux are answered over [10BASE-T Ethernet](demos/ping/README.md) in simulation. There Linux also takes the chip for a [USB keyboard](demos/usb/README.md), with its own driver, and reads the line that the chip types |
| **1,505&nbsp;of&nbsp;1,505** | recordings ran on five real FPGA boards with no clock different from the simulation. Nine of Linux's own drivers work with the design there, and it reads a real flash memory ([boards](fpga/acorn/README.md)) |
| **2,000&nbsp;of&nbsp;2,000** | pings from Linux are answered over a real Ethernet cable, on a sixth board. The chip sets up and drives that board's Ethernet part, which makes the signals on the cable ([results](fpga/arty/README.md#results)) |
| **4&nbsp;billion** | possible instruction words, all there are, are proved to do what the specification says, from every state and for any length of time, with two known exceptions ([proof](docs/explainers/25-the-engine-proof.md)) |
| **60&nbsp;MHz** | is met by the routed layout, with 39,530 cells and a memory on 8x4 tiles, the largest size allowed. It has no design rule errors and passes the Tiny Tapeout precheck ([layout](docs/writeup.md#6-the-layout-and-who-decided-what)) |

**It runs on real hardware.** I own no FPGA board, so I borrowed five from [fpgas.online](https://fpgas.online/), which lends them over the internet for free. The frozen design ran on them at 60 MHz, [11,759 recorded runs](fpga/acorn/README.md#results) in all, and Linux and GDB work with it there over real wires. No chip has been made yet, and the other results on this page are simulation. For each claim, [claims and evidence](docs/evidence.md) links the run behind it, and says what that run does not show.

## Explore

| To | Open |
|---|---|
| **Read the whole story** | **[The final write-up](docs/writeup.md)**, ten minutes, or its [full version](docs/writeup-full.md) |
| **Play with it** | [Find the line](https://vigneshnagarajan.me/Chameleon-ASIC/), [pause a bus](https://vigneshnagarajan.me/Chameleon-ASIC/#stop), [invent a protocol](https://vigneshnagarajan.me/Chameleon-ASIC/#invent) or [write one](https://vigneshnagarajan.me/Chameleon-ASIC/#try), all in the browser |
| **Run it yourself** | [One minute with only Python](docs/running.md), then the [tests, demos and layout](docs/running.md#tests-demos-and-the-layout), then a [borrowed board](fpga/acorn/README.md#run-it-yourself) |
| **See the demos** | [Wire to code](demos/wire-to-code/README.md), [I2C breakpoints](demos/breakpoints/README.md), [a serial line](demos/serial-break/README.md), [a USB cable](demos/usb-break/README.md), [a RISC-V core](demos/jtag-gdb/README.md) |
| **Understand the chip** | [Architecture](docs/architecture.md), [instruction set](docs/isa.md), [host interface](docs/host-interface.md), [datasheet](docs/info.md), [explainers](docs/explainers) |
| **Add a protocol** | [Step by step](docs/adding-a-protocol.md), [assembler and tools](tools/chameleon), [example programs](programs), [all protocols](docs/protocols.md) |
| **Check the checking** | [Verification](docs/verification.md), [formal proofs](formal/proofs.md), [testbench](testbench/README.md), [recordings of real devices](docs/recordings.md), [FPGA boards](fpga/acorn/README.md) |
| **Ask hard questions** | [What a hardware engineer asks](docs/questions.md), [limitations](docs/limitations.md), [decision log](docs/PLAN.md#14-decision-log), [AI log](docs/ai-log.md) |

This is my solo entry in the [Jane Street protocol emulator ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/), written in [Hardcaml](https://github.com/janestreet/hardcaml). I designed Chameleon and directed its construction. AI agents, mostly Claude Code, wrote the RTL, tools, tests and docs.
