# Video Script

Target length: 3 minutes 40 seconds, in eight sections. Read at a normal pace: about 520 spoken words. Each section has the words to say and the shots to show over them.

Before recording, run `python scripts/evidence.py` and compare the numbers marked **(n)** with [docs/evidence.md](../../docs/evidence.md). They change as work lands. Rewrite any sentence that does not sound like you.

## Render the pictures

```bash
scripts/video/render.sh quickstart playground figures
```

```bash
scripts/video/render.sh h1 h2 h4
```

```bash
GDS=path/to/tt_um_vignesh_nagarajan_vn_chameleon.gds scripts/video/render.sh die
```

Everything lands in `demos/video/out/`, which git ignores. The terminal clips are real runs, recorded with timestamps and replayed. The corner of the picture shows the speed-up. Needs Node with Playwright; H1 needs QEMU, H2 needs OpenOCD and GDB, H4 needs `ping` and `ip` (their READMEs list the packages).

## 1. The question (0:00 to 0:25)

> This is Linux. It just found a new USB keyboard, loaded a driver for it, and read a line of text from it. The keyboard is not a keyboard. It is a chip I designed, running a program. With another program, the same chip speaks Ethernet. It has no USB block and no Ethernet block. So how do you know it really works? You don't ask me. You ask Linux.

| Shot | Asset | Seconds |
|---|---|---|
| Linux log scrolls, stop on `RESULT typed 'chameleon typed this'` | `h1.webm` | 18 |
| Title card: Chameleon, a chip judged by software it did not write | `chameleon-block.png`, zoomed out | 7 |

## 2. What it is (0:25 to 0:55)

> Chameleon is a protocol emulator. You load a program, and its pins speak that protocol. Four small engines run the programs, one instruction each, in turn, with exact timing. Next to them sit two lanes. A lane does the work that happens on every single bit: checksums, bit stuffing, line coding, recovering the clock. The lanes do not know what USB is. They know a polynomial, a stuffing rule and a line code, and those are just registers.

| Shot | Asset | Seconds |
|---|---|---|
| Block diagram, highlight engines, then lanes, then crossbar | `chameleon-block.png` | 15 |
| Lane datapath | `lane.png` | 15 |

## 3. One chip, many protocols (0:55 to 1:20)

> That is why the programs are short. CAN is thirteen words. JTAG is three. Here is the actual hardware description, compiled to JavaScript and running in a browser. This is an I2C read, with the clock held by the other device, and these are the chip's real pins, cycle by cycle. You can open this page and try it.

| Shot | Asset | Seconds |
|---|---|---|
| Playground, UART then I2C | `playground-uart.webm`, `playground-i2c.webm` | 18 |
| CAN trace with the sigrok labels | `trace-can.png` | 7 |

## 4. Judges I did not write (1:20 to 1:55)

> My tests could be wrong in the same way as my chip. So the judges are programs that have never heard of it. sigrok decodes the pins. Linux pings the chip over Ethernet, and the chip answers by itself. And this is GDB, debugging a RISC-V processor. It sets a breakpoint, stops, steps. Every clock on that debug cable, more than half a million of them, comes out of Chameleon.

| Shot | Asset | Seconds |
|---|---|---|
| Linux pings the chip, stop on `500 received, 0% packet loss` | `h4.webm` | 8 |
| GDB session, stop on the breakpoint and the backtrace | `h2.webm` | 20 |
| The three demo chains | `judges.png` | 7 |

## 5. Agents that check each other (1:55 to 2:35)

> AI agents wrote the code. That is allowed, and it is also a problem: who checks the AI? I split them. One agent wrote the hardware. A second agent wrote a model of the same chip from the specification, and it was never allowed to read the hardware. Then we compare the two on every clock, for millions of clocks **(n)**. When they disagree, someone is wrong, and it goes in a log. It has happened about fifty times **(n)**. Once, the hardware sent a broken checksum, and the model caught it. Then a third agent read only the protocol standards and tested the programs again. It found eleven mistakes **(n)**, one of them in a program that Linux had been happy with. All of it is in the repository.

| Shot | Asset | Seconds |
|---|---|---|
| Verification flow | `verification.png` | 20 |
| Scroll through the V rows in `docs/ai-log.md`, stop on V-42 (bug B-02) | screen capture of GitHub | 20 |

## 6. The sealed list (2:35 to 3:00)

> The last question is whether I picked easy protocols. So I did not pick. A script chose thirty-seven of them by fixed rules, and I published only the fingerprint of the list. Then the hardware was frozen. Then the list was opened, and the programs were written. All thirty-seven pass. The table lists every one of them.

The count comes from `docs/prereg.md` section 6. Check it on the day of recording.

| Shot | Asset | Seconds |
|---|---|---|
| The hash in `docs/prereg.md`, then the freeze tag, then the opening commit | screen capture of GitHub | 12 |
| The results | `docs/images/sealed.svg`, then a scroll through `docs/prereg.md` section 6 | 13 |

## 7. The layout (3:00 to 3:20)

> And it is a real layout. It fills the largest size this shuttle offers, meets sixty megahertz in the slowest corner, and passes the fabrication checks. The block in the corner is the memory all four engines share.

| Shot | Asset | Seconds |
|---|---|---|
| Slow zoom from the whole die to the SRAM edge | `die.png` | 20 |

## 8. Try it (3:20 to 3:40)

> If you have a minute, clone the repository and run one Python file. It needs nothing installed. If you have ten, open the evidence page. It lists every claim I made here, and what each check does not prove. Thanks for watching.

| Shot | Asset | Seconds |
|---|---|---|
| Quickstart run | `quickstart.webm` | 10 |
| Scroll the evidence page to the "Does not check" column | screen capture of `docs/evidence.md` | 10 |

## Things not to say

- Not "compliant": USB and Ethernet are functional, with no electrical testing.
- Not "on silicon": everything here is simulation of the RTL or the routed netlist.
