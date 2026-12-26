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
