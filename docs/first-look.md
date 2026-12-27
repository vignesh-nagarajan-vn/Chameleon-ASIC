# First Look

A cold read of `README.md` (commit `4caedde`) and the website on 2026-12-26, done as a hardware engineer who meets the project for the first time. The reader is an AI agent. It had seen the project's `CLAUDE.md` but no other document, demo or source file.

## After 30 seconds I think it is

A chip that sits in the middle of an I2C bus, freezes the bus when a chosen byte appears, and halts the processor at the same moment. GDB then shows which C code is behind the byte. It can do that because it is a small programmable I/O chip, so the debugger is a program and not a special circuit.

The headline and the thermostat question give me the first half at once. The second half, that the debugger is only a program and the hardware was frozen before it, took longer. The README says "a protocol emulator" in paragraph four, and the frozen hardware comes in a table after that.

## Where I got lost

1. **The first picture.** It shows two clock lines but no data and no bytes. The question is about a 21, and the 21 is not in the picture. I had to trust the caption that byte 9 is the bad one.
2. **Two times at once.** The left box is the past, the right box is now, and the arrow points left. I read left to right first and got the story backwards.
3. **No source line.** The picture says `thermostat.c:30`, but not what line 30 says. The bug itself is never on the first screen. I could not judge if the answer is right.
4. **Nothing to click.** The website opens with a still picture, and the first control is a full screen further down. Then there are five demos in a row, each with its own words.
5. **Numbers in the first claims.** 37 of 37, 16 of 19 and 55 of 56 arrive in one table row. I needed a second read to see that they are three different lists.
6. **On a phone** the picture's text is too small to read, and the menu takes two lines before the headline.

## What I doubt

1. **"You wrote the program it debugs."** The README says so itself: the thermostat and its memory chip are the author's. The I2C driver is too. A driver written for the demo can be written to wait at the right place. This is the strongest objection to the main demo.
2. **How often is the named line right?** One bug, one line. Nothing says how the tool does on code nobody arranged.
3. **It stops the bus for 342 ms.** Many real drivers time out long before that. Which ones survive?
4. **"37 of 37" is a perfect score.** The README is open about its limits: the judge is a decoder, some hardware was built after the hash, and most programs were written without the standard. That helps more than the score does.
5. **All of it is simulation.** This is said early and plainly, so it is a limit and not a doubt.

## The number that impressed me most

**37 protocols from a sealed list, opened after the hardware was frozen, with no gate changed for them.** It is the only number I could not explain away with "you chose the test".

Second: 508 of 508 pings answered, because Linux is the judge and I know what a ping is. The 81.9 million random clocks are good work, but they did not change my mind about what the chip can do.

## What I would change first

- Put the wrong byte, the C line that wrote it and one button on the first screen.
- Debug a driver that the author did not write.
- Give one number for how often the line is right.
- Say "the debugger is a program, written after the hardware was frozen" next to the headline.

## Two more rounds, 2026-12-27

After the new opening (D-59), six more AI readers got only the text of the write-up or of the README, as it looks on the page, with no other context. Each round had three: a judge with five minutes, a doubting chip designer, and a software engineer who does not know hardware. They are not people, and they cannot say how a person feels. They are good at finding the sentence that needs a second read.

| | Round 1 | Round 2, on the changed text |
|---|---|---|
| **Remembered** | The 21 over the 80, `GDB was here`, `rm` turned into `ls`, the run in which letting the byte go first gave the wrong answer | The same four |
| **Lost** | The numbers of the exam, the Ethernet paragraph, the tables of checks and layout | How 130 became 84, 75, 19 and 56 |
| **Doubted** | Where an old call stack comes from. Whether two proof exceptions matter. How many protocols were left out as too fast | How long a stop takes. How sigrok can be wrong and still judge. The 8.3 ns of the Ethernet receiver against the standard's 13.5 ns |
| **Trusted** | "You have only my word", and the Ethernet bug that a real Linux had accepted | The same, and the list of limits |

What changed because of it:

- The opening says why GDB can go back: the chip had kept the call stack of every write. Section 5 gives the price, 42 ms for each byte.
- The part with the most numbers became one sentence and a table. The Ethernet paragraph is gone.
- The three things that weaken the result of the exam are a list now, so nobody can miss them.
- The four steps from the byte to the call stack are numbered. Two readers called this the best idea on the page, and both had needed to read it twice.
- The Ethernet receiver is now said to take less than the standard asks for. Before, the two numbers only stood side by side.

## A third round, the same night

Three more AI readers: a tired chip engineer with the write-up, a verification lead who looks for inflated claims with both pages, and a visitor with pictures of the website. The verification lead found the most, because nobody before had read the two pages side by side.

| Found | Changed |
|---|---|
| The README said that the debugger was written after the freeze, on hardware not made for it. The write-up said that only the larger half was | Both pages say it the same way now: 230 of the 233 words came the day after the freeze. The JTAG half is older |
| Two different results for planted faults inside the engines, 148 of 150 and 155 of 160. Both are right, but they are two checks | Both pages give the proof, 155 of 160. The other one is in [verification.md](verification.md) |
| The caveat that hurts most, that only 6 of the 37 programs were written with the standard open, stood only in the README | It is in the write-up's list of what a pass does not mean |
| "A few that looked too fast" hides the size of the cut | The write-up gives every count from 130 to 37 |
| The architecture was undersold, and the page explained UART to people who know it | A table against the PIO of the RP2040, with the row that PIO wins. The basics are shorter |
| The website's intro pushed the code below the fold, and never said that 21 is a temperature | Two sentences less, and the answer says it |

All three asked for a run on real hardware. That is still the largest hole.

## A fourth round, after the second judge came in

Two AI readers: a tired chip engineer with the write-up, and a verification lead who compared both pages with everything they link to. The second one found more than any reader before.

| Found | Changed |
|---|---|
| The sealed list's weakest point stood only on the evidence page: slow protocols were tested faster than in life, one of them 60,000 times | It is one of the five things to know before trusting the 37, on both pages |
| "1,000 circuits are 24 times as large as the chip" is unfair, because nobody would build them all | The sentence is the other way around: the chip is as large as 41 of them. Checking it showed a wrong label. The chip's number includes its memory, and the page said that it did not |
| The 77 faults were all credited to agents that had not opened the firmware. Some were found by sessions that had, and nine by data sheets and recordings | Both pages name all the sources |
| "The model's author never read the RTL" is true, but where the text was silent the model took over what the RTL did | The write-up says so |
| "Unchanged Zephyr driver" hides that a small stand-in replaces the kernel | Both pages and the limitations say so |
| "No breakpoint program loses data" is proved like that only for I2C. The README had an old program size, 314 instead of 319 words | Corrected |

Asked whether the entry would be among the best four of thirty, the engineer said yes, "probably third or fourth", and that an entry of the same flexibility on an FPGA would beat it.

## A fifth round, on the corrected text

One AI reader had only the write-up, as a judge who reads the ninth one that day.

| Found | Changed |
|---|---|
| "What is the fastest rate of each protocol? This is my first question, and there is no table" | Section 2 has one. For I2C it does not give the 1.67 MHz at which the chip test still passes, but the 625 kHz up to which the program keeps the times of the standard |
| The page said "all 23" before it had said that 23 protocols were tested fast | It says both in one sentence |
| It did not become clear that loads and stores came between the hash and the freeze | The story of the sealed list tells it in that order |
| The table against PIO is unfair without the processors next to it | A sentence under the table names them |
| "Unchanged, on a stand-in for its kernel": is it Zephyr or not? | "The few kernel functions that it calls are mine" |
| Too many numbers in section 4 | One table became a sentence |

It put the entry between third and sixth of thirty, and missed an FPGA run most.
