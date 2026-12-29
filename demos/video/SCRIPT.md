# Video Script

Length: about 4 minutes and 40 seconds, in eight sections, about 760 spoken words. The picture is one animated film. It is drawn from recorded data of this repository, and it follows your voice: each picture starts with the sentence it belongs to. So speak at your own pace. Record each section as its own file (`1.wav` to `8.wav`), so one can be redone alone.

Before recording, run `python scripts/evidence.py` and compare the numbers marked **(n)** with [docs/evidence.md](../../docs/evidence.md). Rewrite any sentence that does not sound like you, but keep the number of sentences in a section: the pictures are tied to them.

## Two films

This page is the script of the film with a voice. There is also a cut of 52 seconds without sound, for the README and the website: [film/minute.js](film/minute.js), rendered by `node scripts/video/minute.cjs FFMPEG`. It needs no voice and is finished.

## Make the film

```bash
python scripts/video/assemble.py
```

This reads the voice files from `demos/video/voice` and writes `demos/video/out/chameleon.mp4` and its captions (`chameleon.srt`). The voice files can be `.wav`, `.mp3`, `.m4a` or `.flac`. A section without one is silent, or read by the computer's own voice with `--guide`, for a rough cut. `--from 60 --to 75` renders only those seconds.

The pictures are in [film/film.js](film/film.js). The data they draw is in [film/data.json](film/data.json), collected by `scripts/video/film_data.py` from recordings of the chip's pins and from runs of the demos. A line at the bottom of each picture names the source, and says when something is a drawing and not a recording. Needs Node with Playwright, and ffmpeg or `pip install imageio-ffmpeg`.

The layout picture and four pictures of the website are made once: `GDS=path/to/chip.gds scripts/video/render.sh die` and `node scripts/video/site.cjs`. `scripts/video/render.sh` also records the demos, for the README and for the data.

## 1. Which line wrote it?

> Picture a thermostat, which should sound an alarm at eighty degrees, and keeps that limit in a small memory chip. One day it asks for the limit, and the memory answers twenty-one. So somewhere, a line of code wrote twenty-one over the eighty, but which one? A logic analyzer sees the byte, but not the code. A debugger sees the code, but not the wire. My chip sits on both. It stops the bus with the wrong byte on it, and halts the processor. The debugger shows who asked for that byte. Then it goes back, to the line that wrote it. And this debugger is only a program. Most of it was written after I froze the chip, and so were programs for thirty-seven protocols I did not pick.

## 2. What it is

> This is Chameleon, my entry for the protocol emulator competition. You load a small program, and its pins speak that protocol. UART, I2C, USB, CAN, Ethernet. None of these is in the hardware.

## 3. No lab, so I built one

> I am a first-year student, and I could not pay for a lab. No FPGA, no logic analyzer, no box of parts. So almost everything you see here is simulation. But if the chip and its tests come from the same place, both can be wrong in the same way. So I built my lab from software that has never heard of my chip. Linux finds a USB keyboard, and reads what it types. That keyboard is the chip. Linux pings it over Ethernet, and the chip answers by itself. Five hundred and eight pings, five hundred and eight answers **(n)**.

## 4. It learned that later

> So, can it learn a protocol that nobody planned for? If I pick one myself, you should not believe me. So I did not pick. An open-source logic analyzer, called sigrok, has a hundred and thirty decoders. Written rules left thirty-seven. I published only the fingerprint of that list. I froze the hardware. Then I opened the list. All thirty-seven pass **(n)**, with new programs, and no change to the chip. After that I took the rest, in an order set by a public random number. Of nineteen new signal formats, sixteen pass **(n)**. Of fifty-six command sets for real parts, fifty-five **(n)**.

Say the last two groups apart, never as one number.

## 5. Breakpoints for wires

> What I missed most was a debugger for the wire itself. On an I2C bus, a slow device may hold the clock, and the other side has to wait. So the chip goes in the middle, and can hold both. Here, Linux asks a monitor for its name. GDB stops the bus at each letter, and changes it. And Linux reads: GDB was here. That is Linux's own driver, a monitor from QEMU, and a standard GDB. It works on a serial line, too. One machine types: delete everything. Three letters change on the way, and the other one lists the files instead. And the line of code? A script wrote a hundred random C programs. GDB named the right line for all but six of more than three thousand bytes **(n)**.

## 6. How it works

> Inside are four small engines, and they take turns on one memory. They count, compare, wait, load and store, with exact timing. Two lanes do the work on every bit: checksums, stuffing, line codes, clock recovery. A crossbar connects them to the pins. Nothing in there knows a protocol. And it is a real layout. Thirty-nine thousand cells, in the largest size this shuttle offers. It meets sixty megahertz in the slow corner, and passes the fabrication checks.

## 7. Agents that check each other

> AI agents wrote the code, and I made the decisions. So who checks the AI? My rule was: whoever builds a part does not get to approve it. One agent wrote the hardware. A second wrote a model of the same chip, and never read the hardware. They agree on more than a hundred and thirty million random clocks **(n)**. Then a script broke the hardware around the engines, in five hundred and twenty-seven places, one at a time. A proof caught every one **(n)**. And agents who had not opened the finished programs wrote new tests for them. Together with data sheets, other judges and recordings of real devices, they found seventy-eight mistakes **(n)**. One was in a program that Linux had been happy with. Seventy-six are fixed, and two are written down as limits.

## 8. Try it

> And at the end of December I borrowed real FPGA boards over the internet: the frozen design runs on them, and Linux's own drivers talk to it over real wires. What I have is a chip that learned thirty-seven protocols I did not pick, and how to set a breakpoint on a wire. You can stop a bus yourself, in your browser. That page runs the actual hardware design, compiled to JavaScript. And the evidence page lists the claims of this video, with what each check does not prove. Thanks for watching.

## Things not to say

- Not "compliant": USB and Ethernet are functional, with no electrical testing.
- Not "on silicon": there is no chip yet. The design ran on FPGA boards, and all else is simulation of the RTL or the routed netlist.
- Not "real devices" about the FPGA boards: there the chip plays the devices, and Linux on a Raspberry Pi is the other side.
- Not "no device can tell" about the breakpoints: some controllers give up when the clock is held for long, SMBus ones after 25 ms.
- Not "the bus runs backwards": the bus stands still, and GDB goes back through the bytes that passed.
- Not "two Linux machines" over the clip of the page: there the laptop and the server are models. They are Linux in [demos/serial-break](../serial-break/README.md).
- Not "nothing here is mine": the chip and the wires between the programs are. In section 1 the thermostat's program and its memory chip are mine too.
- Not "typed by hand" over the monitor: a script gives the commands, because that Linux driver waits one second for a held clock.
- Not "any processor" over the line of C: this program makes the bus itself and waits for the clock. With DMA it would not work. The program with the bug and the memory chip are mine, the processor core is not.
- Not "the first" or "the only": we have not seen it elsewhere, and that is all we know.
