# Video Script

Target length: about 4 minutes 20 seconds, in eight sections. About 720 spoken words, so about 160 a minute. Record each section as its own file (`1.wav` to `8.wav`), so one can be redone alone. Section 1 is the opening of the [README](../../README.md), and sections 3 to 5 are its three claims. Each section has the words to say and the shots to show over them.

Before recording, run `python scripts/evidence.py` and compare the numbers marked **(n)** with [docs/evidence.md](../../docs/evidence.md). They change as work lands. Rewrite any sentence that does not sound like you.

## Render the pictures

```bash
scripts/video/render.sh quickstart playground pages figures
```

```bash
scripts/video/render.sh h1 h2 h4 h5 code
```

```bash
GDS=path/to/tt_um_vignesh_nagarajan_vn_chameleon.gds scripts/video/render.sh die
```

Everything lands in `demos/video/out/`, which git ignores. The terminal clips are real runs, recorded with timestamps and replayed. The corner of the picture shows the speed-up. Needs Node with Playwright; H1 needs QEMU, H2 needs OpenOCD and GDB, H4 needs `ping` and `ip`, H5 needs QEMU and GDB (their READMEs list the packages).

## Put it together

```bash
python scripts/video/assemble.py --voice demos/video/voice
```

This cuts `demos/video/out/chameleon.mp4` and its captions (`chameleon.srt`). The voice files are `1.wav` to `8.wav` (`.mp3`, `.m4a` and `.flac` work too). Each section lasts as long as its voice, and its shots stretch with it. A section without a voice stays silent at its planned length, so a rough cut works at any time. The order and lengths of the shots are in [shots.json](shots.json).

## 1. Which line wrote it? (0:00 to 0:38)

> An alarm should go off at eighty degrees. But the thermostat reads twenty-one from its memory chip. Which line of code wrote that? So I set a breakpoint. Not in the program. On the wire. My chip sits there, and it pauses the bus with the wrong byte on it. Then it halts the processor. GDB shows me the code that is reading the twenty-one. Now I go back. And there is the line that wrote it. A temperature log, one entry too far. The chip is called Chameleon. The thermostat is a small program of mine, and everything you see here is a simulation.

| Shot | Asset | Seconds |
|---|---|---|
| The problem: a thermostat, a memory chip and the wrong limit between them | `problem.png` | 10 |
| Chameleon on the wire and on the debug port | `pause.png` | 8 |
| GDB: the live call stack, `reverse-continue`, then `log_reading` at `thermostat.c:30`. The long waits are cut, and the picture says so | `code.webm`, from 3 s | 9 |
| The held wire and both call stacks, side by side | `wire-to-code.png` | 11 |

## 2. Why it can do that (0:38 to 1:11)

> How can a chip do that? It is a protocol emulator. You load a small program, and its pins speak that protocol. So it can stand in the middle, and say to both sides: wait. On this bus, a device may do that. Nothing on the chip was built for debugging. Four small engines run the programs with exact timing. Two lanes do the work on every bit: checksums, bit stuffing, line codes. They do not know what USB is. They know a polynomial and a stuffing rule, and those are just registers.

| Shot | Asset | Seconds |
|---|---|---|
| Block diagram, highlight engines, then lanes, then crossbar | `chameleon-block.png` | 20 |
| Lane datapath | `lane.png` | 13 |

## 3. It pauses other devices (1:11 to 1:53)

> Now a bus where I wrote neither end. Linux asks a monitor for its name. The answer comes one letter at a time. I stop at each letter, and change it. Twelve letters, and then the checksum. And Linux says: the monitor is called, GDB was here. That is Linux's own driver, a monitor that is part of QEMU, and a standard copy of GDB. It works on a serial line too. A laptop types: delete everything. I change three letters, and the server lists the files instead. And in the cable of a USB keyboard, I catch the Enter key, and turn it into Control C.

| Shot | Asset | Seconds |
|---|---|---|
| Linux on the left, GDB on the right. The bus stops at about 7 s, the last letter changes at 17 s, `GDB was here` comes at 18 s. The long waits are cut, and the picture says so | `monitor.webm` | 25 |
| The page: `rm -rf /data` stops, three letters change, `ls -rl /data` goes on | `line.webm` | 11 |
| Both cables: Enter goes in, Linux gets NAK, Ctrl+C comes out | `usb.png` | 6 |

## 4. Protocols I did not pick (1:53 to 2:31)

> But maybe I picked easy protocols. So I did not pick. From a catalogue of a hundred and thirty, fixed rules left thirty-seven. I published only the fingerprint of that list, and the hardware was frozen. Then the list was opened, and the programs were written. All thirty-seven pass **(n)**. Then I tried the rest of the catalogue, in an order set by a public random number. Of nineteen new signal formats, sixteen pass **(n)**. Of fifty-six command sets for real parts, fifty-five **(n)**. And a pass was not the end. Later checks found more faults, even in programs that had passed. They are fixed, and they are all on record.

The counts come from `docs/prereg.md` section 6 and `docs/draw/README.md` section 6. The later faults are in `docs/firmware-verification.md` (FV-12 to FV-26, FV-60) and in sections 8 and 9 of the draw page. Say the two groups apart, never as one number.

| Shot | Asset | Seconds |
|---|---|---|
| The page: 130 names, the rules strike them out one after another, 37 are sealed, then each one passes | `exam.webm` | 25 |
| The rest of the catalogue: 16 of 19 and 55 of 56 | `draw.png` | 13 |

## 5. No lab, so I built one (2:31 to 3:02)

> I am a first-year student, and I could not pay for a lab bench. There is no board on my desk. So I built the bench from software that I did not write. It has never heard of my chip, so it does not know what I expect. Linux finds a USB keyboard, and reads what it types. It is the chip. Linux pings it over Ethernet, and the chip answers by itself. And GDB loads a program into a RISC-V processor through it, and steps through the code.

| Shot | Asset | Seconds |
|---|---|---|
| Linux log, stop on `RESULT typed 'chameleon typed this'` | `h1.webm` | 11 |
| Linux pings the chip, stop on `500 received, 0% packet loss` | `h4.webm` | 9 |
| GDB session, stop on the breakpoint and the backtrace | `h2.webm` | 11 |

## 6. Agents that check each other (3:02 to 3:42)

> AI agents wrote the code. That is allowed, and it is also a problem: who checks the AI? I split them. One agent wrote the hardware. A second agent wrote a model of the same chip from the specification, and it was never allowed to read the hardware. Then we compare the two on every clock, for millions of clocks **(n)**. When they disagree, someone is wrong, and it goes in a log. It has happened about fifty times **(n)**. Once, the hardware sent a broken checksum, and the model caught it. Then other agents tested the finished programs again. They found sixty-one mistakes **(n)**, one of them in a program that Linux had been happy with. All of it is in the repository.

| Shot | Asset | Seconds |
|---|---|---|
| Verification flow | `verification.png` | 20 |
| Scroll through the V rows in `docs/ai-log.md`, stop on V-42 (bug B-02) | screen capture of GitHub | 20 |

## 7. The layout (3:42 to 4:02)

> And it is a real layout. It fills the largest size this shuttle offers, meets sixty megahertz in the slowest corner, and passes the fabrication checks. The block in the corner is the memory all four engines share.

| Shot | Asset | Seconds |
|---|---|---|
| Slow zoom from the whole die to the SRAM edge | `die.png` | 20 |

## 8. Try it (4:02 to 4:22)

> If you have a minute, open the page, and pause a bus in your browser. It is the actual hardware description, compiled to JavaScript. If you have ten, open the evidence page. It lists every claim I made here, and what each check does not prove. Thanks for watching.

| Shot | Asset | Seconds |
|---|---|---|
| A visitor stops the bus on the page and types 42 | `stop.webm` | 10 |
| Scroll the evidence page to the "Does not check" column | screen capture of `docs/evidence.md` | 10 |

## Things not to say

- Not "compliant": USB and Ethernet are functional, with no electrical testing.
- Not "on silicon": everything here is simulation of the RTL or the routed netlist.
- Not "no device can tell" about the breakpoints: some controllers give up when the clock is held for long, SMBus ones after 25 ms.
- Not "the bus runs backwards": the bus stands still, and GDB goes back through the bytes that passed.
- Not "two Linux machines" over the clip of the page: there the laptop and the server are models. They are Linux in [demos/serial-break](../serial-break/README.md).
- Not "nothing here is mine": the chip and the wires between the programs are. In section 1 the thermostat's program and its memory chip are mine too.
- Not "typed by hand" over the monitor: a script gives the commands, because that Linux driver waits one second for a held clock.
- Not "any processor" over the line of C: this program makes the bus itself and waits for the clock. With DMA it would not work. The program with the bug and the memory chip are mine, the processor core is not.
- Not "the first" or "the only": we have not seen it elsewhere, and that is all we know.
