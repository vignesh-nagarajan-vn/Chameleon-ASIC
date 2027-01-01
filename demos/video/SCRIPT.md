# Video Script

Length: about 6 minutes, in eight sections, about 980 spoken words. The picture is one animated film. It is drawn from recorded data of this repository, and it follows your voice: each picture starts with the sentence it belongs to. So speak at your own pace. Record each section as its own file (`1.wav` to `8.wav`), so one can be redone alone.

Before recording, run `python scripts/evidence.py` and compare the numbers marked **(n)** with [docs/evidence.md](../../docs/evidence.md). Rewrite any sentence that does not sound like you, but keep the number of sentences in a section: the pictures are tied to them.

## Two films

This page is the script of the film with a voice. There is also a cut of 52 seconds without sound, for the README and the website: [film/minute.js](film/minute.js), rendered by `node scripts/video/minute.cjs FFMPEG`. It needs no voice and is finished.

## What changed on 2027-01-01

- **Section 5, the last three sentences.** The bugs that others made take two sentences now, and the last one is new: who worked a byte out, when that code has returned. The number of sentences is the same.
- **Section 8, sentence 2:** "the line of code that worked it out", not "behind it".
- **Section 7 has one wrong word:** of the 85 faults, 83 are fixed, and not 82. The sentence says eighty-three now.

So record `5.wav` and `8.wav` again, and `7.wav` if it exists already.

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

> This is Chameleon, my entry for the protocol emulator competition, whose post says that such a chip is useful for hardware debugging and reverse engineering. You load a small program, and its pins speak that protocol. UART, I2C, USB, CAN, Ethernet. None of these is built in.

## 3. No lab, so I built one and borrowed one

> I am a first-year student, and I could not pay for a lab. No FPGA, no logic analyzer, no box of parts. So I built one from software that has never heard of my chip. In that simulation, Linux finds a USB keyboard and reads what it types, and the keyboard is my chip. Then I borrowed real FPGA boards over the internet, and put the frozen design into them. Now there was a real wire, and nine of Linux's own drivers at the other end **(n)**. The first day found a fault that every simulation had missed. A real wire rises slowly, and my program did not wait for it. So I looked for more of the same, and found six more programs **(n)**. All of them are fixed, and the hardware did not change. On another board, through a real Ethernet part, Linux pinged the chip over a cable. Two thousand pings, two thousand answers **(n)**.

## 4. It learned that later

> So, can it learn a protocol that nobody planned for? If I pick one myself, you should not believe me. So I did not pick. An open-source logic analyzer, called sigrok, has a hundred and thirty decoders. Written rules left thirty-seven. I published only the fingerprint of that list. I froze the hardware. Then I opened the list. All thirty-seven pass **(n)**, with new programs, and no change to the chip. After that I took the rest, in an order set by a public random number. Of nineteen new signal formats, seventeen pass **(n)**. Of fifty-six command sets for real parts, fifty-five **(n)**.

Say the last two groups apart, never as one number.

## 5. Breakpoints for wires

> What I missed most was a debugger for the wire itself. On an I2C bus, a slow device may hold the clock, and the other side has to wait. So the chip goes in the middle, and can hold both. Here, Linux asks a monitor for its name. GDB stops the bus at each letter, and changes it. And Linux reads: GDB was here. That is Linux's own driver, a monitor from QEMU, and a standard GDB. It works on a serial line, too. One machine types: delete everything. Three letters change on the way, and the other one lists the files instead. And the line of code? On a real wire, random C programs ran on Linux, and GDB named the right line for nine hundred and forty-two of a thousand bytes **(n)**. I changed the program in the chip, and with two hundred new ones it was all one thousand **(n)**. Then I took twenty bugs that others had made and fixed, chosen by a written rule, and the chip stopped at all eighteen wrong bytes, in simulation, and then in one FPGA with the processor and a model of the device **(n)**. In fourteen, the repaired code was in the call stack, and in six of those it had sent the byte itself **(n)**. And when the code that worked a value out has long returned, my computer runs the program once more, and follows the byte back to its line, and in simulation that reached the repaired code in twenty-three of twenty-four other bugs, and the call stack in sixteen **(n)**.

## 6. How it works

> Inside are four small engines, and they take turns on one memory. They count, compare, wait, load and store, with exact timing. Two lanes do the work on every bit: checksums, stuffing, line codes, clock recovery. A crossbar connects them to the pins. No protocol is built in, only parts that many of them share. And it is a real layout. Thirty-nine thousand cells, in the largest size this shuttle offers. It meets sixty megahertz in the slow corner, with nominal wires, and passes the fabrication checks.

## 7. Agents that check each other

> AI agents wrote the code, and I made the decisions. So who checks the AI? My rule was: whoever builds a part does not get to approve it. One agent wrote the hardware. A second wrote a model of the same chip, and never read the hardware. They agree on more than eighty million random clocks **(n)**. Then a script broke the hardware around the engines, in five hundred and twenty-seven places, one at a time. A proof caught every one **(n)**. And agents who had not opened the finished programs wrote new tests for them. Together with data sheets, other judges, slow wires and recordings of real devices, they found eighty-five mistakes **(n)**. One was in a program that Linux had been happy with. Eighty-three are fixed, and two are written down as limits.

## 8. Try it

> Today, when a byte is wrong, one tool shows the wire, another one shows the code, and you guess what lies between them. What I have is a chip that learned thirty-seven protocols I did not pick, that goes from a wrong byte to the line of code that worked it out, and that, with a learner on the host, hears an invented protocol and speaks it. You can stop a bus yourself, in your browser. That page runs the actual hardware design, compiled to JavaScript. And the evidence page lists the claims of this video, with what each check does not prove. Thanks for watching.

## Things not to say

- Not "compliant": USB and Ethernet are functional, with no electrical testing.
- Not "on silicon": there is no chip yet. The design ran on FPGA boards, and all else is simulation of the RTL or the routed netlist.
- Not "real devices" about the FPGA boards: there the chip plays the devices, and Linux on a Raspberry Pi is the other side.
- Not "no device can tell" about the breakpoints: some controllers give up when the clock is held for long, SMBus ones after 25 ms.
- Not "the bus runs backwards": the bus stands still, and GDB goes back through the bytes that passed.
- Not "two Linux machines" over the clip of the page: there the laptop and the server are models. They are Linux in [demos/serial-break](../serial-break/README.md).
- Not "over Ethernet from its own pins" about the cable: a real Ethernet part makes the signals on it, and the chip drives that part.
- Not "on a real wire" about the bugs that others made: on the board, the chip, the processor and a model of the device were in one FPGA, so that bus was inside it. The random C programs on Linux are the ones on a real wire.
- Not "Chameleon finds bugs": it goes from a known wrong byte to the code behind it. Say the fourteen and the six together, and never add the twenty-four other bugs to the twenty. Say the 942 and the thousand together.
- Not "nothing here is mine": the chip and the wires between the programs are. In section 1 the thermostat's program and its memory chip are mine too.
- Not "typed by hand" over the monitor: a script gives the commands, because that Linux driver waits one second for a held clock.
- Not "any processor" over the line of C: this program makes the bus itself and waits for the clock. With an I2C block or DMA it takes the kernel to find the thread, and that ran in simulation only ([demos/i2c-block](../i2c-block/README.md)). The program with the bug and the memory chip are mine, the processor core is not.
- Not "the first" or "the only", and no hint that nobody else does it.
