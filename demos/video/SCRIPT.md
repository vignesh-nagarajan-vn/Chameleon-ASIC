# Video Script

Target length: about 4 minutes 20 seconds, in eight sections. About 710 spoken words, so about 170 a minute. Record each section as its own file (`1.wav` to `8.wav`), so one can be redone alone. Each section has the words to say and the shots to show over them.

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

## 1. Stop the wire (0:00 to 0:42)

> This is Linux, asking a monitor for its name. The answer comes back on two wires, one letter at a time. Now I set a breakpoint. Not in a program. On the wire. And the bus stops, in the middle of the answer. Change the letter. Let it go. Stop at the next one. Twelve letters, and then the checksum. And Linux says: the monitor is called, GDB was here. I wrote neither end of this. That is Linux's own driver, a monitor that is part of QEMU, and a standard copy of GDB. Between them sits a chip I designed. It is called Chameleon, and everything you see here is a simulation of it.

| Shot | Asset | Seconds |
|---|---|---|
| Linux on the left, GDB on the right. The bus stops at about 7 s, the last letter changes at 17 s, `GDB was here` comes at 18 s. The long waits are cut, and the picture says so | `monitor.webm` | 26 |
| What a stop looks like on both sides of the chip, from the run with a thermometer: 21 on one, 91 on the other | `wire.webm`, or its end as a still: `breakpoint.png` | 9 |
| Title card: Chameleon | `chameleon-block.png`, zoomed out | 7 |

## 2. How it can do that (0:42 to 1:12)

> A device on this bus may hold the clock to say: wait. So the chip says wait, to both sides. Nothing on the chip was built for this. Chameleon is a protocol emulator: you load a program, and its pins speak that protocol. Four small engines run the programs with exact timing. Two lanes do the work that happens on every bit: checksums, bit stuffing, line codes. The lanes do not know what USB is. They know a polynomial and a stuffing rule, and those are just registers.

| Shot | Asset | Seconds |
|---|---|---|
| Block diagram, highlight engines, then lanes, then crossbar | `chameleon-block.png` | 18 |
| Lane datapath | `lane.png` | 12 |

## 3. One chip, many protocols (1:12 to 1:56)

> That is why the programs are short. CAN is thirteen words. JTAG is three. A breakpoint on a serial line is ninety-eight. Here a laptop types: delete everything. The command waits in the chip. I change three letters, and the server lists the files instead. This is the actual hardware description, compiled to JavaScript, in a browser. Open the page and stop it yourself. It even works in the cable of a USB keyboard. There I catch the Enter key, and turn it into Control C.
>
> And GDB can go back. A limit in a memory chip should be eighty. It reads twenty-one, and Linux logged nothing. I stop the wire, and type: reverse continue. There is the write that did it. A temperature log, one entry too far.

| Shot | Asset | Seconds |
|---|---|---|
| CAN trace with the sigrok labels | `trace-can.png` | 5 |
| The page: `rm -rf /data` stops, three letters change, `ls -rl /data` goes on | `line.webm` | 16 |
| Both cables: Enter goes in, Linux gets NAK, Ctrl+C comes out | `usb.png` | 7 |
| Linux and GDB again: `reverse-continue` lands on byte 44, the write to `0x500020`, with the log above it | `reverse.webm` | 16 |

## 4. No lab, so I built one (1:56 to 2:32)

> I am a first-year student, and I could not pay for a lab bench. There is no board on my desk. So I built the bench from software that I did not write. It has never heard of my chip, so it does not know what I expect. Linux finds a USB keyboard and reads what it types. It is the chip. Linux pings it over Ethernet, and the chip answers by itself. And here the chip sits on two cables of one RISC-V processor: its bus, and its debug port. A wrong byte comes in. The chip holds the bus and stops the processor. Now GDB shows me the line of C that is reading it. I go back, and there is the line that wrote it.

| Shot | Asset | Seconds |
|---|---|---|
| Linux log, stop on `RESULT typed 'chameleon typed this'` | `h1.webm` | 13 |
| Linux pings the chip, stop on `500 received, 0% packet loss` | `h4.webm` | 9 |
| GDB on the bus and the processor, it ends on the line that wrote the byte (`log_reading`, `thermostat.c:30`) and the six checks. The long waits are cut, and the picture says so | `code.webm` | 14 |

## 5. Agents that check each other (2:32 to 3:12)

> AI agents wrote the code. That is allowed, and it is also a problem: who checks the AI? I split them. One agent wrote the hardware. A second agent wrote a model of the same chip from the specification, and it was never allowed to read the hardware. Then we compare the two on every clock, for millions of clocks **(n)**. When they disagree, someone is wrong, and it goes in a log. It has happened about fifty times **(n)**. Once, the hardware sent a broken checksum, and the model caught it. Then other agents tested the finished programs again. They found fifty-nine mistakes **(n)**, one of them in a program that Linux had been happy with. All of it is in the repository.

| Shot | Asset | Seconds |
|---|---|---|
| Verification flow | `verification.png` | 20 |
| Scroll through the V rows in `docs/ai-log.md`, stop on V-42 (bug B-02) | screen capture of GitHub | 20 |

## 6. The sealed list (3:12 to 3:37)

> The last question is whether I picked easy protocols. So I did not pick. From a catalogue of a hundred and thirty, fixed rules left thirty-seven. I published only the fingerprint of that list, and the hardware was frozen. Then the list was opened, and the programs were written. All thirty-seven pass **(n)**. A second reader tested every one of them again, and found fifteen more faults **(n)**. They are fixed, and they are all on record.

The count comes from `docs/prereg.md` section 6 and the faults from `docs/firmware-verification.md`, third and fourth rounds (FV-12 to FV-26). All fifteen are fixed since 2026-12-23, and the count includes the fixes.

| Shot | Asset | Seconds |
|---|---|---|
| The page: 130 names, the rules strike them out one after another, 37 are sealed, then each one passes | `exam.webm` | 25 |

## 7. The layout (3:37 to 3:57)

> And it is a real layout. It fills the largest size this shuttle offers, meets sixty megahertz in the slowest corner, and passes the fabrication checks. The block in the corner is the memory all four engines share.

| Shot | Asset | Seconds |
|---|---|---|
| Slow zoom from the whole die to the SRAM edge | `die.png` | 20 |

## 8. Try it (3:57 to 4:17)

> If you have a minute, clone the repository and run one Python file. It needs nothing installed. If you have ten, open the evidence page. It lists every claim I made here, and what each check does not prove. Thanks for watching.

| Shot | Asset | Seconds |
|---|---|---|
| Quickstart run | `quickstart.webm` | 10 |
| Scroll the evidence page to the "Does not check" column | screen capture of `docs/evidence.md` | 10 |

## Things not to say

- Not "compliant": USB and Ethernet are functional, with no electrical testing.
- Not "on silicon": everything here is simulation of the RTL or the routed netlist.
- Not "no device can tell" about the breakpoints: some controllers give up when the clock is held for long, SMBus ones after 25 ms.
- Not "the bus runs backwards": the bus stands still, and GDB goes back through the bytes that passed.
- Not "two Linux machines" over the clip of the page: there the laptop and the server are models. They are Linux in [demos/serial-break](../serial-break/README.md).
- Not "nothing here is mine": the chip and the wires between the programs are. In sections 1 and 3 the thermometer, the memory chip and the controller that asks them are my models too.
- Not "typed by hand" over the monitor: a script gives the commands, because that Linux driver waits one second for a held clock.
- Not "any processor" over the line of C: this program makes the bus itself and waits for the clock. With DMA it would not work. The program with the bug and the memory chip are mine, the processor core is not.
- Not "the first" or "the only": we have not seen it elsewhere, and that is all we know.
