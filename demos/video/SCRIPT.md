# Video Script

Target length: about 3 minutes 17 seconds, in seven sections. About 540 spoken words, so about 160 a minute. Record each section as its own file (`1.wav` to `7.wav`), so one can be redone alone. Section 1 is the opening of the [README](../../README.md). Section 2 is the headline (D-55): flexibility comes right after the opening. Each section has the words to say and the shots to show over them.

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

This cuts `demos/video/out/chameleon.mp4` and its captions (`chameleon.srt`). The voice files are `1.wav` to `7.wav` (`.mp3`, `.m4a` and `.flac` work too). Each section lasts as long as its voice, and its shots stretch with it. A section without a voice stays silent at its planned length, so a rough cut works at any time. The order and lengths of the shots are in [shots.json](shots.json).

## 1. Which line wrote it? (0:00 to 0:32)

> An alarm should go off at eighty degrees. But the thermostat reads twenty-one from its memory chip. Which line of code wrote that? So I set a breakpoint. Not in the program. On the wire. My chip pauses the bus with the wrong byte on it, and halts the processor. The debugger shows me who is reading that byte. Then it goes back, to the line that wrote it. And here is the thing: this debugger is only a program. It was written after I froze the chip.

| Shot | Asset | Seconds |
|---|---|---|
| The problem: a thermostat, a memory chip and the wrong limit between them | `problem.png` | 9 |
| Chameleon on the wire and on the debug port | `pause.png` | 6 |
| GDB: the live call stack, `reverse-continue`, then `log_reading` at `thermostat.c:30`. The long waits are cut, and the picture says so | `code.webm` | 9 |
| The held wire and both call stacks, side by side | `wire-to-code.png` | 8 |

## 2. It learned that later (0:32 to 1:10)

> Chameleon is a protocol emulator. You load a small program, and its pins speak that protocol. So can it learn one that nobody planned for? I did not want to pick easy ones. From a catalogue of a hundred and thirty, fixed rules left thirty-seven. I published only the fingerprint of that list. I froze the hardware. Then the list was opened, and the programs were written. All thirty-seven pass **(n)**. After that I tried the rest of the catalogue, in an order set by a public random number. Of nineteen new signal formats, sixteen pass **(n)**. Of fifty-six command sets for real parts, fifty-five **(n)**.

The counts come from `docs/prereg.md` section 6 and `docs/draw/README.md` section 6. Say the two groups apart, never as one number.

| Shot | Asset | Seconds |
|---|---|---|
| The page: 130 names, the rules strike them out one after another, 37 are sealed, then each one passes | `exam.webm` | 25 |
| The rest of the catalogue: 16 of 19 and 55 of 56 | `draw.png` | 13 |

## 3. Why it can (1:10 to 1:30)

> Four small engines run the programs, with exact timing. Two lanes do the work on every bit: checksums, stuffing, line codes, clock recovery. Nothing in there knows a protocol. And it is a real layout. It fills the largest size this shuttle offers, meets sixty megahertz in the slowest corner, and passes the fabrication checks.

| Shot | Asset | Seconds |
|---|---|---|
| Block diagram, highlight engines, then lanes | `chameleon-block.png` | 11 |
| Slow zoom from the whole die to the SRAM edge | `die.png` | 9 |

## 4. It pauses other devices (1:30 to 1:58)

> Now a bus where I wrote neither end. Linux asks a monitor for its name. I stop at each letter, and change it. And Linux says: the monitor is called, GDB was here. That is Linux's own driver, a monitor that is part of QEMU, and a standard copy of GDB. It works on a serial line too. A laptop types: delete everything. I change three letters, and the server lists the files instead.

| Shot | Asset | Seconds |
|---|---|---|
| Linux on the left, GDB on the right. The bus stops at about 7 s, the last letter changes at 17 s, `GDB was here` comes at 18 s. The long waits are cut, and the picture says so | `monitor.webm` | 19 |
| The page: `rm -rf /data` stops, three letters change, `ls -rl /data` goes on | `line.webm` | 9 |

## 5. No lab, so I built one (1:58 to 2:24)

> I am a first-year student, and I could not pay for a lab bench. So everything here is simulation, and I built the bench from software that I did not write. It has never heard of my chip. Linux finds a USB keyboard, and reads what it types. It is the chip. Linux pings it over Ethernet, and the chip answers by itself, five hundred and eight times out of five hundred and eight **(n)**.

| Shot | Asset | Seconds |
|---|---|---|
| Linux log, stop on `RESULT typed 'chameleon typed this'` | `h1.webm` | 13 |
| Linux pings the chip, stop on `500 received, 0% packet loss` | `h4.webm` | 13 |

## 6. Agents that check each other (2:24 to 2:59)

> AI agents wrote the code. So who checks the AI? I split them. One agent wrote the hardware. A second wrote a model of the same chip, and was never allowed to read the hardware. The two agree on eighty-two million random clocks **(n)**. Then I broke the hardware around the engines on purpose, in five hundred and twenty-seven places, one at a time. A proof caught every one **(n)**. And other agents went over the finished programs. They found sixty-one mistakes **(n)**, one of them in a program that Linux had been happy with. All of it is on record.

| Shot | Asset | Seconds |
|---|---|---|
| Verification flow | `verification.png` | 19 |
| Scroll through the V rows in `docs/ai-log.md`, stop on V-42 (bug B-02) | `page-ailog.webm` | 16 |

## 7. Try it (2:59 to 3:17)

> If you have a minute, open the page, and pause a bus in your browser. It is the actual hardware description, compiled to JavaScript. If you have ten, open the evidence page. It lists every claim I made here, and what each check does not prove. Thanks for watching.

| Shot | Asset | Seconds |
|---|---|---|
| A visitor stops the bus on the page and types 42 | `stop.webm` | 9 |
| Scroll the evidence page to the "Does not check" column | `page-evidence.webm` | 9 |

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
