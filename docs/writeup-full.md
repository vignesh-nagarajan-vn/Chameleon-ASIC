# Chameleon: A Chip That Learns New Protocols After It Is Made (Full Version)

**The write-up is [writeup.md](writeup.md).** This longer version has more of the method, of what went wrong, and of the limits.

<!-- YouTube: the video's link goes here. Until then the button opens the film of 52 seconds on the website -->
[![YouTube Demo](https://img.shields.io/badge/YouTube_Demo-FF0000?style=for-the-badge&logo=youtube&logoColor=white)](https://vigneshnagarajan.me/Chameleon-ASIC/#minute) [![Live Website](https://img.shields.io/badge/Live_Website-1a5fb4?style=for-the-badge&logo=googlechrome&logoColor=white)](https://vigneshnagarajan.me/Chameleon-ASIC/) [![Frozen Hardware](https://img.shields.io/badge/Frozen_Hardware-24292f?style=for-the-badge&logo=github&logoColor=white)](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/tree/rtl-freeze-2) [![DOI: 10.5281/zenodo.25703352](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.25703352-1682D4?style=for-the-badge&logo=zenodo&logoColor=white)](https://doi.org/10.5281/zenodo.25703352)

**I froze a chip. Then it learned 37 protocols that I had not picked.** Chameleon is a protocol emulator, a chip whose pins speak whatever protocol a small program describes. The list was sealed before the freeze and opened after it. The chip learns by getting a new program, and the hardware stays as it is. No chip has been made yet, but the frozen design runs at 60 MHz on five real FPGA boards.

**The most surprising of its programs is a debugger. I call it From Byte to Code.** It holds the wire between other devices with a wrong byte still on it, and asks the processor behind it which line of code is sending.

The [competition's post](https://blog.janestreet.com/protocol-emulator-asic-competition/) says that such a chip is useful for hardware debugging and reverse engineering. This debugger does the first, and a learner the second: the chip listens to an invented protocol, software on the host works out its data sheet, and then the chip speaks the protocol ([section 4](#4-the-exam)).

**Jump to:** [What a protocol is](#1-what-a-protocol-is) · [The chip](#2-a-chip-with-no-protocol-built-in) · [No lab](#3-no-lab-so-i-built-one) · [Flexibility](#4-the-exam) · [From Byte to Code](#5-from-byte-to-code) · [Real boards](#6-what-real-boards-added) · [Verification](#7-agents-that-check-each-other) · [Layout](#8-the-layout) · [Decisions and use of AI](#9-who-decided-and-who-built) · [Limits](#10-limits) · [Try it](#11-try-it)

**Today the wire and the code are two worlds.** Picture a thermostat. It should sound an alarm at 80 degrees, and it keeps that limit in a small memory chip next to the processor. The two talk over a pair of wires. One day the thermostat asks for the limit, and the memory answers 21. The memory is not broken: it returns exactly what it was told to store. So somewhere in the program, a line of code wrote a 21 over the 80. Which one?

A logic analyzer shows the 21 on the wire, but not who sent it. A debugger shows the code, but not the wire. In between, a person guesses, adds a print, and tries again. Chameleon joins them, and the question changes from "what is on the wire?" to "which line put it there?":

![Today: 21 is on the wire, and a person guesses at the code. With Chameleon: the wire is held, and GDB goes back to thermostat.c, line 30](images/byte-to-code.svg)

It holds the wires with the 21 on them, and halts the processor through its debug port. GDB, the standard debugger, shows the function that asked for the limit. Then it goes back in time. The chip had paused at every byte written before, so the host has the call stack of each one. The 21 is a temperature, and the program logs those just in front of the limit. The log has room for two, and this was the third:

![Three steps. On the wire, the memory chip answers 21 where 80 should be, and the chip holds the clock. Now, update_alarm at thermostat.c line 37 reads it. Before, log_reading at line 30 wrote it: a third reading in a log for two, and right behind that log sits the limit](images/wire-to-code.svg)

This bug is my own. So I took 20 that others had made and repaired in Zephyr, a small operating system. In most of them, the call stack behind the wrong byte showed the code that was repaired ([section 5](#from-the-wire-to-the-line-of-code)).

**Why should a protocol emulator do this?** Only something that speaks the protocol can hold a conversation politely, in the middle of a byte, with a pause that the protocol allows. The chip has no breakpoint hardware. The debugger is two programs for the chip, and a server on the host that answers GDB. One program has 3 words. The other has 230. It first ran the day after the freeze, and was finished a day later. So the debugger is also my best proof that the chip is flexible. **The hardware never changed, and it kept learning.**

## 1. What a Protocol Is

A **protocol** is the grammar of the talk between chips: who speaks when, how long a bit lasts, how a message begins and ends. Usually each one is a fixed block of hardware, chosen before the chip is made. A **protocol emulator** turns that around. Load a small program, and its pins speak whatever it says. The hard part is time. A processor that is interrupted for one microsecond has missed a whole bit, even on the slowest USB.

The best-known answer is the PIO of the RP2040 microcontroller: tiny state machines with exact timing. I started there:

| | PIO ([RP2040 data sheet](https://datasheets.raspberrypi.com/rp2040/rp2040-datasheet.pdf), chapter 3) | Chameleon |
|---|---|---|
| Program memory | 32 words for four state machines, twice | 1,024 words for four engines |
| Data memory | None | The same 1,024 words |
| Arithmetic | Counts down, inverts, tests if equal | Adds, subtracts, masks, compares |
| Checksums, line codes | By instruction, bit by bit. The DMA beside it can compute a checksum | Two lanes do them in hardware |
| Instructions per second | Up to 200 million each | 15 million each |
| Help from beside it | Two processors and a DMA | None. The host is behind an SPI link |

## 2. A Chip With No Protocol Built In

![Chameleon block diagram: host SPI interface, shared program SRAM, four engines on one pipeline, two lanes for bit-level work, and a crossbar to 19 pins](images/chameleon-block.svg)

**Four engines make the decisions.** An engine is a very small processor in which every instruction takes a known time, so a program knows exactly when an edge appears on a pin. Here a UART sends one byte: a start bit, eight data bits and a stop bit.

```
    pull block      side 1     ; the line rests high until a byte arrives
    set x, 7        side 0 [1] ; start bit: low for two ticks
bitloop:
    out pins, 1                ; one data bit
    jmp x--, bitloop           ; eight times
    nop             side 1     ; stop bit: this and the next pull
```

`side` moves a pin in the same instruction, and `[1]` waits one more tick, the time unit of an engine.

**One memory feeds all four.** The engines take turns on a single pipeline, each at 15 million instructions per second, a quarter of the 60 MHz clock. So one memory of 1,024 words is enough for all. Programs, tables and network packets lie side by side in it.

**Two lanes do the work on every bit.** Some work would eat up an engine: a checksum (**CRC**), the extra bit after a run of equal ones (**bit stuffing**), or a **line code** such as Manchester, with an edge in each bit. A lane does all of this from register settings, and also recovers the sender's clock. No protocol is in there by name, though one of its line states is there for USB. So a slow engine can still speak a fast protocol ([measured](rates.md), and [read from the code](../tools/chameleon/speed/README.md)):

| Protocol | Fastest rate that passes in simulation | Words of program | Lanes |
|---|---|---|---|
| UART | 7.5 Mbit/s out, 3.75 Mbit/s in | 6 and 11 | None |
| SPI | 5 MHz as controller, 1.76 MHz as target | 9 and 22 | None |
| I2C | 625 kHz as controller, by the I2C timing rules, 833 kHz as target | 28 and 97 | None |
| CAN, a full node | 1 Mbit/s, the highest of classic CAN | 71 and 88 | Both |
| USB low speed | 1.5 Mbit/s, its only rate | 25 out, 24 in | Both |
| 10BASE-T Ethernet | 10 Mbit/s, its only rate | 57 out, 69 in | Both |

A **crossbar** connects engines and lanes to 19 pins, and a host loads the programs over SPI. The chip is made for a Tiny Tapeout shuttle in IHP's 130 nm process, at the largest size on offer. More is in [architecture.md](architecture.md), [isa.md](isa.md) and [six steps to a new protocol](adding-a-protocol.md).

**One source in Hardcaml.** In [Hardcaml](https://github.com/janestreet/hardcaml), a circuit is a value in an OCaml program. So the same source gives the Verilog for the layout and the chip that runs on the website. Hardcaml's own simulator was too slow in a browser, 2,500 clocks per second at best. So a small [backend](../playground/js_backend.ml) of 400 lines prints the circuit as plain JavaScript, more than a hundred times faster. Loading the breakpoint program takes about a second now, and would have taken over half a minute.

A new backend needs its own check. My first one ran random programs on the chip in both simulators and compared the pins. It missed 5 of 13 rules of the backend that I had broken on purpose, because a wrong value deep inside often never reaches a pin. Now 500 random circuits are compared on every signal. They caught all 15 rules that I broke for them, and found one real mistake, in a form that the chip does not use ([how](explainers/19-the-chip-in-a-web-page.md)).

Hardcaml also makes the circuits that judge the invented protocols in [section 4](#4-the-exam). And it has one trap that I met. In a `mux`, a number picks one value from a list. If the list is too short, Hardcaml repeats the last value, without an error. So eight reserved addresses read the status register and not 0. A chip test had read one of them and passed, because that register was 0 at the time. A [proof](explainers/16-the-shell-proof.md) found it. No program uses these addresses, so the frozen chip keeps the fault. But it is worth filling such a list to its end.

## 3. No Lab, So I Built One

I am a first-year college student, and I could not pay for a lab bench: no FPGA board, no logic analyzer, no drawer of parts to test against. What I had was a laptop, so I started in simulation, and [borrowed real boards](#6-what-real-boards-added) later. But a simulation with only my own tests proves little, because my tests can be wrong in the same way as my chip. So I looked for software that has never heard of my chip, and wired it to the pins of the simulated chip:

| At the other end of the wires | What it had to accept |
|---|---|
| Linux, with its own USB driver | The chip is a keyboard. Linux finds it and reads the line it types ([demo](../demos/usb/README.md)) |
| Linux's network stack | The chip answers 508 of 508 pings over 10BASE-T Ethernet, by itself ([demo](../demos/ping/README.md)) |
| GDB and OpenOCD | They debug a RISC-V core through its JTAG port. The chip drives it in 3 words ([demo](../demos/jtag-gdb/README.md)) |
| sigrok, a logic analyzer | It reads the pins in 280 chip tests. In many, it must also reject a damaged frame |

The bridges between these programs and the pins are mine, and [the digital bench](bench.md) lists every part and who wrote it. This gave me the first of two rules: **the judge is software I did not write.** AI agents wrote the code, so the second is: **whoever builds a part does not get to approve it.**

## 4. The Exam

Flexibility is easy to claim. If I choose the protocols, I will choose the ones that work. So I needed an exam with questions I could not pick.

**First, a sealed list.** sigrok has 130 decoders. An AI session took out 93 by written rules, among them what I had built, what only adds meaning to another protocol, what is no protocol, what is too fast and what needs too many pins ([all 130, with the reason](prereg/list.txt)). 37 were left. I published the list's fingerprint, a SHA-256 hash, so nobody could change it. The chip got loads and stores, its last change, and was frozen. After that, the list was opened.

![The sealed list: 37 of 37 protocols passed, in list order](images/sealed.svg)

<!-- interactive: sealed-list -->

**All 37 pass, with new programs and no change to the chip.** They run from infrared remotes and RFID tags to LIN, DALI, HDMI-CEC and USB Power Delivery, and the largest takes 319 of the 1,024 words. A pass needs a program, a test on the design and on the gates of the finished layout, without delays, a sigrok decode of the pins, and a check that must fail. A script applies the rules, not a person ([rules and results](prereg.md)).

**Two things soften this number.** 19 of the 37 programs use those loads and stores. [Their specification](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/commit/013606a) was committed four hours before the hash, and [their hardware](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/commit/d921a96) 48 seconds after it. A second CRC setting followed 78 seconds after the hash, and a bug fix, B-02, six hours later. The sessions that built the hardware were not given the list. And 23 slow protocols ran faster than in life, the radio clock DCF77 by 60,000 times. Each also passed [at its real rate](real-rate.md).

**So I took a second exam without that weak spot.** The chip had been frozen for three days when I pushed the rules for a [public draw](draw/README.md) of 75 more names from sigrok's catalogue. 41 minutes later, a public random number set their order. 17 of 19 signal formats pass, eight of them simple ones such as a pulse. One of the 17 was finished five days after the others, when I could build its decoder. Of the other two, one runs below its real rate, and one is misread by its decoder. 55 of 56 command sets pass, most on a bus that the chip already spoke. I never add these groups to each other or to the 37.

**It does not take the author.** An AI agent that knew nothing of the project got a copy of it, [the guide](adding-a-protocol.md) and a description of a two-wire display bus. After 12 minutes its program of 20 words passed at the chip's pins. It had to guess five things, and the guide says them now ([notes](first-look.md#a-stranger-with-the-guide)).

**Then I took the choice away from people.** A catalogue holds only protocols that somebody wrote down. So a public random number invented 1,000 one-wire protocols, each with its own line code, framing, checksum and speed. A compiler turns each one into a sender and a receiver. It was public, with the rules, 17 minutes before the number. **927 of the 1,000 run without an error**, none fails, and the other 73 are refused as too fast ([rules and results](random-protocols/README.md)). Each of the 927 then ran ten more times, with other values and other edges. In these 9,270 rounds none failed either. You can [invent one](https://vigneshnagarajan.me/Chameleon-ASIC/#invent) in your browser.

Compiler and test came from one AI session. So a second session, which had seen neither of them, built [another judge](../judge/README.md) from the data sheets alone: a Hardcaml circuit for each protocol. All 927 pass there too. A [second public number](../judge/second-number/README.md) then drew 1,000 others: 938 pass, 62 are refused, and none fails. I never add the two. The circuits also show the price of flexibility: the whole chip is as large as 41 average ones, and can be taught any of the 927.

**The chip can also translate.** It hears one of these protocols on one pin, and says the same bits in another on a second pin. The host loads the program and starts it, and then takes no part. The bits come across, but not what they mean. Another public number drew the pairs: **471 of 500 pass**, 29 are refused, and none fails ([rules and results](translator/README.md)). This is a simulation, and it goes in one direction.

**Then the chip got no data sheet at all.** Another public number invented 1,000 protocols. The rules and the learner were public before it. The chip recorded up to 24 frames of each protocol, and the learner, which is software on the host, wrote a data sheet from the times of the edges. **For 875 of the 1,000, the chip then sent new messages that the inventor's receiver accepted.** It also refused the same damaged frames as the inventor ([rules and results](learning/README.md)):

![Protocol 312 on one wire. The chip hears a frame as the times of its edges. The learner finds a head, a length, a payload and a CRC. The chip then sends a new message, and the inventor's receiver accepts it](learning/figure.svg)

The learner gave up on 64, was wrong on 7, and 54 were too fast. In 70 of the 875 no check covers the damage, so the inventor accepts the damaged frames too. And the learner was written for this family of protocols. Of ten that exist, it learned seven, but not NEC, LIN and CEC. From a public recording of one remote control, the chip learned to send four key codes that nobody had pressed, and sigrok reads them. From another remote, the learner wrote a wrong data sheet and did not notice.

**Then the same exam ran over real wires.** Five Raspberry Pis played the inventor, each with a clock of its own, and the chip was the frozen design on five FPGA boards. A new public number drew 1,000 new protocols, after the rules were pushed. **It learned 859 of them.** The simulation learns 864 of the same ones, and 994 of the 1,000 end the same way in both. Of the six others, two had heard other frames than the simulation. The other four were learned in each of 5 to 14 later runs, but they still count as misses ([rules, results and the six](../fpga/acorn/README.md#learning-from-a-real-wire)).

**What a pass does not mean.** Three more things weaken these numbers, and the second one goes against a rule of my own:

- **Most programs were written without the standard.** Only 6 of the 37 had it open. 30 were [compared later](standards.md), 8 with a secondary source.
- **The random protocols break my first rule.** Compiler and judges are mine. They show how far the chip bends, not that it meets a standard.
- **A judge can be wrong.** When sigrok and a program disagreed, I opened the document of the part. Sometimes the program was wrong, and for [seven decoders](decoder-faults.md) the judge was. I have changed no result because of it, in either direction.

## 5. From Byte to Code

With no lab, I kept wanting one tool in particular. In a program you can set a **breakpoint**: stop here, look at the values, change one, go on. I wanted that for the wire itself. But a wire does not wait. If you stop one side of a conversation, the other side talks on or gives up.

I2C has a way out. A slow device may hold the clock line low, and the controller should wait until it lets go. This is called **clock stretching**, and any device may do it, though some controllers cannot wait. So Chameleon goes in between and passes every byte on. When a byte matches a breakpoint, it holds the clock low for the controller and stops the clock of the device. Linux's own driver would wait for a whole second.

To set the breakpoint, the host writes four instructions into the program while it runs. The server on the host shows the bus to GDB as memory, so a standard GDB works without a plugin: `rwatch` stops on a read, `set var` changes the byte on the wire, and `continue` lets it go.

### Nothing of mine at either end

In my first runs, the controller and the sensor were models of my own. But if I had misread the I2C rules, chip and partners would be wrong together, and the run would still pass. So I looked for ends that I had not written. Linux can drive I2C over a printer port, an old trick.

This is the run I trust most. Linux asks a monitor for its name. It makes every edge with its own driver, and the monitor is part of QEMU, an emulator. Only the bridge between the two is mine. GDB stops the bus at each letter and changes it, and Linux reads `GDB was here`:

![Linux on the left, GDB on the right. The bus stops at each of twelve letters, GDB changes them and the checksum, and Linux reads GDB was here](images/monitor.gif)

Other buses can wait too. A [serial line](../demos/serial-break/README.md) has a wire that says "not now". One Linux machine sends `rm -rf /data`, GDB changes three letters, and the other runs `ls -rl /data`. A USB device may say "nothing yet", so in the [cable of a keyboard](../demos/usb-break/README.md) GDB turns Enter into Ctrl+C.

**Simulated wires are too kind.** The I2C demo first ran with the chip's glitch filter switched off, and nobody noticed. On a real bus the clock rises slowly, and a little noise on the way up looks like several clocks. I only saw that when I made the simulated wires worse on purpose. Now the demo runs with the filter, and a separate test runs on [bad wires](bad-wires.md), with noise, slow edges and short spikes.

### From the wire to the line of code

GDB can also go back through the bytes that passed, because the host keeps them. So it finds the write that left a wrong value in a memory chip. But a byte does not carry the name of its sender. The wire alone cannot say which line of the program sent it.

Here it pays off that four engines can do several things at once. One program sits in the I2C bus of a RISC-V microcontroller. Another drives its JTAG port, the wires through which a debugger can halt it and look inside. For one byte, this happens:

1. The byte arrives, and the chip holds the clock line low.
2. The processor waits in a loop for the clock. So it cannot leave the call that moves this byte.
3. The host asks for a halt, the chip carries the JTAG signals, and GDB reads the call stack.
4. Only then does the chip let go of both. If it let go first, GDB would show a later call.

To know the past, the chip does this at each byte written. Reading the stack over JTAG holds the bus for 42 ms each time, and for 347 ms in the first picture, where GDB asks more. A byte takes 0.1 ms. A program with a deadline would notice, and an SMBus part may give up after 25 ms.

**The chip does what must happen in time, and the host does what can wait.** I chose this split. The host is too slow to catch a byte. So the chip compares each one while the clock is low, and holds both sides of the bus. The processor is stuck then, so its halt can wait: the host asks for it, and the chip carries the JTAG signals. The history and the talk with GDB are software on the host too. That is why the debugger needs no hardware of its own.

**Why not a spare microcontroller?** It could hold the clock line too, while any debugger halts the processor ([how](explainers/22-from-the-wire-to-the-code.md#without-the-chip)). Nobody has tried that here. What Chameleon shows is that a frozen chip can take on this job, with no hardware made for it.

**Does it only work because I wrote the program?** So I tried it on programs that nobody chose, and on bugs that others made.

**Linux, on a real wire.** 200 more random programs ran as processes of Linux on a Raspberry Pi, with an [FPGA board](#6-what-real-boards-added) on its bus. Two other processes used the same bus, and the chip also played the devices on it. GDB stopped the bus. No JTAG is needed there: software on the Pi asks Linux which process is waiting, and GDB named the right line for **942 of 1,000 bytes** ([rules and result](../fpga/acorn/README.md)). The misses came from reads that rely on an address sent in an earlier transfer, after another device was used in between. The program in the chip kept only one such address. Now it keeps one for each device, and in a second run, with 200 new programs and a rule pushed first, GDB named the right line for **all 1,000 bytes**. I knew the cause of the misses by then, so 942 is the number to judge by. The hardware did not change. That program was repaired once more later. On one board it then got 998 of 1,000 bytes of new programs. The two misses came from the compiler, which had joined two equal calls into one. With 200 other programs, compiled so that every call stays, it was all 1,000 ([the last runs](../fpga/acorn/again/RESULTS.md)).

**Programs nobody chose.** A script wrote 100 random C programs, and a compiler noted the true line of every bus call. GDB named the same line for **3,358 of 3,364 bytes**. In the other six, the optimizer had removed the function from the call stack ([method and every seed](../demos/wire-to-code/README.md#random-programs)).

**Bugs that others made.** A rule that was public before the first run chose the 20 in [Zephyr](https://github.com/zephyrproject-rtos/zephyr), and the fix is the answer key. The kernel is a stand-in of mine. The chip stopped at the wrong byte in all 18 that send one, and in 14 the repaired code was in the call stack it showed. In 6 of these it was in the very function that sent the byte. That was a simulation.

**Then all 20 ran on an FPGA board,** one of the five below. The chip, the processor and a model of each device were in the same FPGA, so the bus and the JTAG port were wires inside it, and four wires to a Raspberry Pi only recorded the bus. The prediction was pushed first. The chip stopped at the same 18 bytes, and GDB named the same lines, so it was 14 and 6 again. Two planted faults were noticed ([rules and results](../fpga/debugger/README.md)). It is the same test on real hardware, and not a new set of bugs.

A driver is like a post office: most letters leave through one small function, and the code that wrote the letter is a call or more further up. **So the stack is the answer, not only its last line.** `lp5562` shows it best. A program switches an LED off, and it goes to full brightness. One line of the stack sends that byte. The next one up is the bug: `LED_BRIGHTNESS_MAX`, where a 0 belongs.

The misses taught me the limit. `bma4xx` and `bmi270` keep a value and send it later, so the stack shows the sender and not the author. In the others, the fault was in a macro and in a table ([each bug](../demos/real-bugs/README.md)).

**So who computed the byte?** The chip has recorded every byte on the bus. The host runs the same program a second time with these bytes as its input, and goes back from the wrong byte to each line that made it. I built this with the four misses in mind, so they prove nothing. I tried it on 24 other bugs that Zephyr, NuttX and esp-idf-lib had already fixed, with the rule and my prediction of 20 pushed first. The repaired code was in the chain of lines in **23 of 24**, on the call stack in 16, and in the function that sent the byte in 6. In 19 the changed line or constant itself is in the chain, and in 4 another line of the same function ([who computed it](../demos/author/README.md)). All of that is simulation, and the program has to drive the pins itself.

![A byte that was stored early and sent late: the stack shows the sender, the chain shows the author](images/who-computed.svg)

**When an I2C block moves the bytes,** as in most products, the processor has gone on and its stack shows something else. But the thread that asked mostly still waits in its call, because the chip does not let its transfer end. The debugger finds that thread in the memory of Zephyr's kernel. In 60 random programs, with polling, with interrupts and with DMA, it named the right line for **719 of 731** bytes, had no answer for 11, and was wrong once. It never named a wrong thread. If the program asked and did not wait, it says that it does not know. This ran in simulation only ([I2C block](../demos/i2c-block/README.md)).

**Somebody has to know which byte is wrong,** or have a recording from when it worked. Then the chip can stop at the first byte that differs. In the 20 bugs, 18 send a wrong byte: it stopped at 17 of them, once at an earlier byte, and named the missing byte in the other two bugs. The 17 were 14 until I repaired the score after the run. In the 24 others it stopped at 19, and I had predicted 21 to 24. The good run was the repaired driver, which is the easy case. After a warm start it also stopped 5 and 7 repaired drivers for nothing ([suspect](../demos/suspect/README.md)).

**Would reading the source do?** On nine of the bugs, an AI agent with only the source and the symptom did [as well](../demos/real-bugs/blind.md). So I made five programs in which the source should not settle it. On the simulated board, 10 of 10 fresh AI readers with the debugger named the right line, and were 96 of 100 sure. With the source alone it was 7 of 10, where I had expected 3, and these were 62 sure. Ten in each group are few, and four of the five mistakes are planted by me ([the test](../demos/needed/README.md)). The debugger also allows a check before anybody changes the driver: in `bma4xx`, a reader changed one variable in GDB, and the right byte came out on the bus. On [the website](https://vigneshnagarajan.me/Chameleon-ASIC/real-bugs.html) you can guess the line in three of the bugs.

**What it opens up.** A bus can have a breakpoint, a watchpoint and a history, like a program. I have shown all of them on I2C, the breakpoint also on a serial line and, in simulation, in a USB cable. In simulation the chip can also [repair a wrong byte](../demos/live-repair/README.md) in the wire by itself, get [another program](../demos/live-swap/README.md) in the middle of a transfer, and [answer for a sensor](../demos/live-standin/README.md) that has died, all while Linux talks. To follow a byte through several processors is only an idea.

**What was there before.** Holding a bus, changing bytes in flight and running a debugger backwards are all known ideas. [Commercial trace tools](https://repo.lauterbach.com/publications/advanced_debug_with_powerintegrator.pdf) can already line up pins and code by time, if the processor records its steps, and logic analyzers and debuggers that trigger each other are old. Chameleon stops a conversation between two devices that it does not play, and needs only an ordinary debug port to follow the byte into the code.

It needs a bus and a program that can wait. That rules out CAN and Ethernet.

## 6. What Real Boards Added

I have no lab and no FPGA board, so I borrowed five over the internet from [fpgas.online](https://fpgas.online/), for free. An FPGA is a chip that takes on the circuit it is given. Each board has one, and a Raspberry Pi at the other end of the wires. The frozen design ran on them at 60 MHz, and the rules were pushed before the first board was loaded. [Real hardware](real-hardware.md) goes through everything that was on the other side of the wire.

**The best part was a fault that every test had missed.** On the first day, Linux read 255 from an I2C program that had passed them all. It let the clock line go 0.13 µs after the data line. My simulated lines rise at once, but this real one needs 0.4 µs. Now the program waits for the line. Then I let every line with a pull-up rise slowly in simulation, and ran the tests again. [Six more programs](slow-wires.md) had a fault of this kind, and all six are repaired. The 13 recordings that use them ran on a board again, without a difference ([results](../fpga/debugger/again/README.md)). So one real wire made the simulation better at finding faults.

**A second limit was in the program that watches the bus.** I had written it down as an expected miss before the run, and the board showed what it costs: the 58 bytes that GDB missed in section 5. Both times I changed a program, and never the hardware.

**The judges were not mine.** When the chip plays a memory or a clock for Linux, the judge is a driver that people use every day, and it does not know that my chip exists. Nine of Linux's own drivers work with it over the wires. It also answered every request of `pymodbus`, an industrial client, and read every infrared key that Linux sent.

**It met its first real part.** Each board has a flash memory, made by Spansion, from which its FPGA starts. My chip read it with a program from before the freeze: the maker, the type, and 1,000 of 1,000 random pieces on five boards, compared with what another tool had read. It never writes there. The boards are not mine, so a guard in the FPGA stops every command that is not a read.

**The second real part was for Ethernet.** A sixth borrowed board, of another kind, has a part from TI that turns bits into the signals on a network cable. My chip set it up with a program from the sealed list, and talked to it with two new ones. Then Linux pinged the chip over a real cable, with up to 1,472 bytes, and [2,000 of 2,000](../fpga/arty/README.md#results) pings were answered. The rules were pushed before that run, and it is not among the 12,203. In rehearsals the part sometimes woke up with a wrong address, because my FPGA build had left one of its pins open. I fixed the build, and the chip did not change. The part makes the signals on the cable, so this does not test 10BASE-T from the chip's own pins.

**The boards also make the simulation worth more.** They repeated 1,505 recordings of my tests and of devices, among them those of all 37 sealed protocols, of the public draw, and of all 927 random ones that run. No output pin differed from the simulation on any clock, 7.5 billion on each board and 37.4 billion in all. One recording differed at first, because the recorder had written its last line twice. To test the comparison itself, I planted one error in each of 2,400 further replays, and the boards reported every one at the right clock. So the hardware does what the simulation did. A replay cannot show that my models of USB or Ethernet are right, and an FPGA is not the final chip.

| On five boards | Runs |
|---|---|
| Recordings of simulated tests and of devices, 1,505 on each board, compared on every clock | 7,525 |
| Recordings with one planted error, all noticed | 2,400 |
| Invented protocols to learn from a real wire | 1,000 |
| Random C programs, traced from the wire to a line | 800 |
| Tests with Linux, GDB and the self-test | 458 |
| Tests with a flash memory, `pymodbus` and `ir-ctl` | 20 |
| **Together** | **[12,203](../fpga/acorn/README.md#results)** |

The sum says how much was run, and not how well it went. The bugs that others made and the 13 new recordings are not in it. The first two rows, 9,925 runs, are replays inside the FPGA, not over the wires. The other 2,278 are live tests. All but the 32 self-tests run over real wires, though the flash memory sits on the board itself. Of the 458 tests 442 passed. Ten of the 16 misses came from one board in one run, where Linux did not get the pins. Of the 1,000 protocols, 859 were learned.

## 7. Agents That Check Each Other

The design started as text: a specification of instructions and timing. One agent wrote the **RTL** from it, the description that becomes hardware. A second wrote a model in Python from the same text, and never read the RTL. The two are compared on every output and every clock. Each open question becomes a numbered entry, 57 so far, and whichever side is wrong has to change.

Random tests find most faults, but never show that none is left. For one rule at a time, a **formal proof** can. A solver looks at every possible input and state, and finds a case that breaks the rule or shows that there is none. In the strongest one here, the engine follows its instruction set for all four billion instruction words, from every state, with no limit on time ([proof](explainers/25-the-engine-proof.md)). Two exceptions that nothing here runs into [stay](isa.md#where-the-frozen-chip-differs).

Do the checks themselves work? A script breaks the chip, one small change at a time, and sees which check notices (**mutation testing**).

| Check | Result |
|---|---|
| The engine against its rules | Proved for every instruction word, from every state, with two exceptions |
| Engines and lanes against the model | 92.2 million random clocks, run once without and once with the lanes, so 184.3 million compared. No mismatch left |
| Faults planted on purpose | Proofs catch 527 of 527 in the host port, register map and crossbar, and 155 of 160 random ones in the engines. The other 5 are harmless. In the engine core with its lanes, the random runs above notice 148 of 150 |
| Tests through the chip's pins | 837 of 837, reaching every line of the RTL. Two of them pass by showing a known limit. Second readers wrote 387 |
| The I2C breakpoint program | On clean wires, no byte is lost or changed unless the host asks, in any of 13 million states ([proof](explainers/21-proving-the-breakpoints.md)) |
| The netlist, after layout | Proved equal to the RTL. All 215 chip tests pass on it too |

**Who can make it late?** A program moves its pins at exact times, until it waits for somebody. So I let a script walk through every path of every program. For 160 of 161 it says which edges can come late, who can cause it, and by how many clocks the host must have its next word ready. Another agent wrote a checker from the instruction set alone, and it accepts all 160 answers. I published 902 deadlines before I measured any. On the model, 780 are right to the clock, 56 hold with room to spare, and 66 could not be measured. The compiler that writes programs for invented protocols gets the same answer by machine: for all 927 that it accepts, a late host can only delay the start of a frame. Then I tried what a late host really does, and found 26 places where a program does harm in silence. An audio program swaps left and right for good, and a USB charger program overwrites a message that nobody has read yet. They are [listed](../formal/ontime/README.md#what-it-found), and not repaired, because a changed program loses its score. The chip cannot refuse such a program. A command on the host can warn before it is loaded.

One chip can speak several protocols at the same time. In 2,000 random rounds of three, 113,310 bytes and words of traffic crossed the pins and none was wrong. No rule of the buses, such as "SDA may only move while SCL is low", was ever broken. The same rules noticed all 18 faults that I had planted ([testbench](../testbench/README.md)):

![UART, SPI and I2C at the same time: 100 microseconds of eight recorded wires, with the bytes that each carries](images/buses.svg)

No single check was enough. Each of these two caught something that the others had let through:

- **The model** found a wrong checksum after two "send" commands in a row.
- **A second reader** found that the chip sent its Ethernet address replies to the wrong field of the request. A real Linux kernel had accepted them, because on an ordinary host the two fields are equal. No test against that kernel would have shown it.

Agents, most of whom had not opened the firmware, wrote new tests for programs that had already passed. Data sheets, other judges, slow wires and the recordings below found more. That makes **85 faults. 83 are fixed, and 2 are documented limits** ([all of them](firmware-verification.md)).

But a test and a program written from the same standard fit each other, and real devices do not always follow it. So I played 416 recordings of them into the simulated chip, from phone chargers to a mouse, all from sigrok's public collection. [Five of them](https://vigneshnagarajan.me/Chameleon-ASIC/#devices) play in your browser. **Six programs failed that had passed every test.** All six are fixed, and each fix has a test that fails without it.

The one that taught me most held the bus forever. A controller that has read enough should refuse the last byte, and then stop. The one in a USB thermometer accepts it, and stops anyway. My program believed the standard: after an accepted byte it waited for the next clock, and none came. Now it looks for a stop in reads too. A standard says what a device should do, and only a recording shows what it does.

407 of the 416 recordings hold a message that sigrok can read. In 373 of these, the chip hears everything that sigrok hears. Most of what it misses comes from one stage lighting adapter, whose pauses are shorter than the DMX512 standard allows ([all results](recordings.md)).

[verification.md](verification.md) goes through the layers one by one. [Claims and evidence](evidence.md) links each claim to its run and says what it does not show.

## 8. The Layout

A design that works can still fail as a layout: the wires may not fit, or a signal may arrive too late.

![The routed layout: the program SRAM at the lower left, logic above it and across the rest of the 8x4 tiles, and vertical power stripes extended over the SRAM](images/floorplan.svg)

An early layout was short of 13,764 tracks, mostly for horizontal wires, which have only one metal layer here. I tried to spread the cells out, and it got worse, because every wire got longer. So I had to ask which cells drive the long wires. Most were buffers. The tool had added them for speed before any cell had a place, and some wires crossed 1.6 mm of the chip to reach only three cells. I changed one setting, to save area instead of time, and all wires fit.

The design itself had made it worse. The state of each engine sat in a fixed place, with long wires to the shared pipeline and back. Now the four states move around a ring, and each one passes the pipeline when it is its turn, which also saved 19% of the logic ([how](explainers/06-making-it-route.md)). I had thought of a chip as cells to count. Here the wires decided, and they also held back the speed. [Two more steps](explainers/06-making-it-route.md#getting-to-60-mhz) brought it to 60 MHz.

**Slack** is the time that is left when a signal arrives. It has to be positive even in the worst corners, such as a slow chip on a hot day at low voltage:

| Item | Layout to submit ([run](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51630964140), tag `rtl-freeze-2`) |
|---|---|
| Size | 39,530 standard cells and the SRAM, about 1.0 mm² |
| Setup slack at 60 MHz | +0.890 ns in the slow corner, so at most 63.4 MHz there. 60 MHz still holds with wires 5% worse than nominal, and is just missed at 10% |
| Hold slack | +0.091 ns in the fast corner |
| Design rules, schematic, antenna | 0 errors |
| Tiny Tapeout precheck | Passed |
| Open warnings | 67, none of them an error ([each one explained](layout-margin.md)) |

**The first day is rehearsed.** If this chip gets made, it comes back on a small board, and somebody has to wake it up. The script for that already runs on a [virtual board](../board/README.md), and it noticed each of 11 broken ones. Then I asked how good the script is, and held gates of the finished layout at 0 or 1, one at a time. It noticed only 21%. So a second script now runs random programs, and notices 84% in under a minute ([how](../board/gates/README.md)).

## 9. Who Decided and Who Built

I designed Chameleon and directed its construction. AI coding agents, mostly Claude Code and some Codex, wrote the code, tests and documents. [Every session](ai-log.md) is logged. The [log](PLAN.md#14-decision-log) says which decisions I made and which I delegated. Four shaped the chip most:

- **One memory for four engines.** Four would take 41% more SRAM area.
- **Two identical lanes.** A free pool of blocks would bend further, but it is harder to route and to verify.
- **Short queues.** The engines came out 50% larger than estimated. So I cut the queues to the host from four words to two and kept all four engines, because a protocol can live with a short queue, but not without an engine to run on.
- **A second freeze.** The first chip had no room for tables, so a USB device needed the host to answer for it. A second memory meant a new floorplan, too late for that. But every engine has a fixed moment to fetch its next instruction. A load or store uses it.

## 10. Limits

- **No silicon.** On the FPGA boards ([results](../fpga/acorn/README.md)) my chip plays the devices, and Linux is the other side. For the bugs that others made, the processor and a model of each device were in the same FPGA as the chip. It has met only two real parts: the flash memory of those boards, which it only read, and the Ethernet part of a sixth.
- **Functional, not compliant.** USB and Ethernet have had no electrical or compliance testing. My 10BASE-T receiver is proved to accept edges that move by [8.3 ns](../formal/timing/README.md), and the standard allows 13.5 ns. So a noisy line could still defeat it.
- **Similar models on both sides.** Agents that are kept apart can still misread a sentence in the same way. So I trust the outside judges most.
- **More faults are likely.** Almost every new kind of check found some, and I doubt they found all.

The full list, [limitations.md](limitations.md), has one row for each part of the project and says plainly what it cannot do.

## 11. Try It

- **In a browser:** [find the line behind a byte](https://vigneshnagarajan.me/Chameleon-ASIC/find-the-line.html), [pause a bus](https://vigneshnagarajan.me/Chameleon-ASIC/pause-a-bus.html), [write a protocol](https://vigneshnagarajan.me/Chameleon-ASIC/write-a-program.html) or [type at the board's Python prompt](https://vigneshnagarajan.me/Chameleon-ASIC/board/#stopbus)
- **In a minute, with only Python:** `python3 scripts/quickstart.py`
- **The debugger, on Linux:** `bash demos/wire-to-code/run.sh play`
- **On a borrowed FPGA board:** [one script](../fpga/acorn/README.md#run-it-yourself) loads the design and runs 14 tests
- **Every check:** `bash scripts/check.sh`

## 12. Thank You

Thank you to Ben Devlin and Anish Singhani, who organized this competition and answered my questions by email, and to the whole FPGA hardware team at Jane Street. I learned a lot from it, about chips and about how to doubt my own results, and I am grateful for the experience.

I could not buy a lab, so thank you also to [fpgas.online](https://fpgas.online/) for lending me one. Linux and GDB have now met this design on a real wire. I would like to see them meet the chip.
