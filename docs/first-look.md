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

All three asked for a run on real hardware. That was the largest hole until 2026-12-28, when the design ran on [FPGA boards](../fpga/acorn/README.md).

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

A second one had only the README and the website, on a desktop and on a phone.

| Found | Changed |
|---|---|
| The website never says what is inside the chip, how fast it is, or how it differs from PIO | A short section "What is inside", with the block diagram and the rates |
| "400,000 chips a second" | "Symbols". The word for the levels of a line code means something else on this page |
| The README and the website tell the same story with two different bugs | The website says so |
| The virtual board does not say how long a run takes. Afterwards its pin plot is empty | It says so before the first press, counts the rows of the self-test, and then shows the last thing that moved |
| On a phone the wide waveforms are cut without a hint | A line under them says that they scroll |
| "8 only measure or display, and 1 had a program by then" | The README names the 75 that were left and links the rest |

Then the session read the write-up once more for what it says about the work of others, which no test of ours can check. The table against PIO was unfair: the RP2040 may run at 200 MHz and not only 133, and its state machines can invert and compare. Three inner pages said that PIO cannot speak USB. It does, with help from the processor. All are corrected.

## A sixth round, the reader who clicks

One AI reader got the task to follow every link of the write-up, and to say where a page does not keep what the link promises.

| Found | Changed |
|---|---|
| The recording of the General Motors computer was counted after a repair: spikes removed, and 32 us taken off every pulse. As recorded, the chip reads 38 of its 191 messages | The table counts the recording as it is, and the page says what the repair does. 382 recordings are heard in full instead of 383, and 43,965 messages instead of 44,118. A look at the rest of the table then found nine recordings in which sigrok reads nothing, so there was nothing to miss. Without them it is 373 of 407 |
| "In up to 90 million states", but the linked page says 13 million. The larger number belongs to another search | 13 million |
| 938 of 1,000 is not on the page that the link opens | It is now in its first paragraph |
| Both exceptions of the engine proof "when a program overwrites an instruction". In one of them it is the host | "When an instruction is overwritten" |
| The judge's page said that the area of the chip leaves out the memory. It is included | The sentence is gone |
| Five pages keep their result for the end: the sealed list, the random protocols, the faults, the USB keyboard, the first power-up | It is in their first lines |
| Two pages were unfair to TI's PRU | The sentences are gone, or say less |

Its best page was the [demo from the wire to the code](../demos/wire-to-code/README.md).

## A seventh round, what the counts leave out

After the repaired recording, one more AI reader looked for the same kind of flaw behind twelve other numbers: inputs prepared in silence, empty cases that pass, retries, runs that are left out. It read the scripts and not only the pages. It found no false pass, and these details that no page had named:

| Number | What was missing |
|---|---|
| 122.9 million random clocks without a mismatch | A run that finds one stops and is not counted. The last one found a fault of the model on 2026-12-25 |
| 3,358 of 3,364 bytes traced to their line | A random program with too few or too many bytes is drawn again, before the chip sees it |
| 927 wrong details noticed by the second judge | In 917 both directions fail, in ten only one does |
| 1,000 of 1,000 results equal between the two judges | 73 of them are refusals by the same compiler. It is 927 of 927 now |
| 229,310 bytes and words compared in the testbench | About half are the chip's ID and the program read back, and not traffic |
| 817 of 817 chip tests | Two of them expect to fail, because they show a documented limit |
| "sigrok reads the pins in most chip tests" | It is 280 of 830. Counted by logging every call of a decoder. Of the tests by the authors of the programs it is more than half, of those by second readers almost none, because they build their own judge |
| LIN at its real rate, read by sigrok | The script dropped a message of sigrok, "Checksum invalid", if there was one. There was none: without the filter the run passes too, and the filter is gone |

An eighth reader followed the links of the README, the form and the website, which the sixth had left out.

| Found | Changed |
|---|---|
| The form claimed "the rest of sigrok's catalogue". It is 71 of the other 75 that the rules allowed | "Most of sigrok's other decoders", and the README names the two groups apart, as this repository promises |
| "The largest program has 319 words." That is the largest of the sealed list | The USB keyboard has 397 |
| "233 words make the debugger" leaves out the server on the computer | The README and the form say it |
| The I2C target at 845 kHz on one page and 833 on another | 833, the rate that holds for every start |
| The PIO of the RP2040 "has 32 words". It has two blocks of that kind | The write-up and the website say so |
| Three links of the README open a bare list of files | Each folder has a short index |

Then the session typed the transcript of [the demo](../demos/wire-to-code/README.md#what-gdb-shows) into `run.sh play`, as a visitor would. The stop on the wire worked, and the step back did not: the page never said that the command `monitor record writes` has to come first. `play` now types it, and the page says so.

## An eighth round, the first minute

Three AI readers got the top of the README: one with the still picture, one with a film of 52 seconds in its place, one with both. All three could say what the project does and what is special about it. The one who saw both wanted the still, because a reader arrives in the middle of a film that repeats. So the still stays and the film is folded under it. All asked for the same three things, and picture and film have them now: who kept the earlier writes, why line 29 let a third reading in, and that the limit sits right behind the log.

Three more read the write-up and answered the same six questions:

| Question | Answers |
|---|---|
| Remembered | The 21 over the 80 and line 30. The held clock keeps the program inside the call. 37 of 37 from a hashed list. `GDB was here`. The recordings broke six programs that had passed |
| Began to skim | At the round after the 37, and at the table of the layout |
| Doubted | 19 of the 37 programs use hardware from after the hash. 23 ran faster than in life. 42 ms on one line and 347 on another, without a reason. Every bug that is traced was planted |
| Strongest point against it | Simulation only. The best feature is mostly software on the host and two programs |
| Nobody would miss | The table of decisions, the paragraph about three protocols at once, the row of open warnings |

Changed: the two weak points stand right after the 37. The two times are explained. A paragraph says why the debugger needs the chip and what stays on the host, and another what a reader can use without it. The table of decisions is three lines.

### The same questions, after the changes

Three new AI readers, the same roles and the same six questions. The write-up now had the 20 bugs from Zephyr and the paragraph about the debugger.

- **Remembered:** the same as before, and in the same order. No reader named the Zephyr bugs among the six things.
- **Skimmed:** still from the random protocols on, and section 5 brought all three back.
- **Doubted:** nobody says any more that every bug was planted. Now the doubt is the result: 6 of 18 is less than the title promises, and somebody must know the wrong byte. The hardware from after the hash is still the first or second doubt.
- **Strongest point against it:** the same. Simulation only, and a debugger that is mostly software on the host.
- **Place among thirty:** two say third or fourth, and one says among the four. Before, all three said third or fourth.
- **Read twice, by all three:** the sentence with the 6 and the 14 of 18.

Changed after that: the sentence says in plain words what was counted. The clause "built after the hash" stands right behind the 37. The hint for a reader's own work is a recipe now. No reader has seen these last changes.

## A ninth round, the problems behind the decisions

The write-up now tells what went wrong on the way to six decisions. Three AI readers got it: a judge with thirty entries to read, a student who has never designed a chip, and one who could open every page behind it.

- **Remembered by the judge and the student:** the 21 over the 80, 37 of 37, 927 of 1,000, and the thermometer that hung the bus. That last one is new in full length.
- **The new stories:** both say that they help. Best: the thermometer and the layout. Weakest for both: the simulator for the website. It is two sentences now.
- **Skimmed:** the judge from the table of checks in section 6 to the thermometer.
- **Doubted:** still the title against 6 of 18, and that nothing has met a real wire.

The third reader compared text and sources, and found mistakes, most of them older than this round:

| The page said | What is true |
|---|---|
| The hardware for loads and stores was built after the hash | It was committed 48 seconds after it, so both were made at the same time. README, form and write-up say so now |
| I2C passes at 625 kHz | That is the limit by its timing rules. The test passes up to 1.67 MHz |
| A device may always hold the clock | Some controllers cannot wait |
| One change made the chip meet 60 MHz | It took two |
| The decisions are mine | Some were delegated, and the log marks them |

It also missed a sentence that the limits page has: on nine bugs, an AI agent with only the source did as well as with the tool. The write-up has it now. No reader has seen these last changes.

## A tenth round, flexibility first

The write-up opens with the 37 protocols now, and the debugger comes second (D-79). Two rounds of three new AI readers got only the text as it looks on the page: a judge with five minutes, a chip designer who doubts everything, and a software engineer who has never seen a bus. They work inside this repository, so they may have seen the project's `CLAUDE.md` before the text. The places are guesses, because no reader has seen the other entries.

| | Before, in the rounds above | First round | Second round |
|---|---|---|---|
| Remembered by all three | The 21 over the 80, 37 of 37 | 37 of 37 | 37 of 37, the 21 over the 80 |
| Remembered by one or two | 927 of 1,000, "GDB was here", the thermometer | The 21, the fault that a real wire found, the 48 seconds | A fault or a match on the boards, 875 learned by listening |
| Their guess of the place | Mostly third or fourth | Judge 2 to 3, designer 4 to 6, engineer 3 to 6 | Judge 2 to 3, designer about 4, engineer 2 to 3 |

- **Changed after the first round:** a slip about when a processor can leave a call, the need for flow control on the serial line, and the words around the netlist tests.
- **Changed after the second:** five exams in a row blurred into one, so they stand in one table with what each leaves out. Six sentences that two or three of them had to read twice are new. The page says that the runs with Linux's USB and Ethernet are simulation.
- **Doubted in both, and not answered by words:** the learner is software on the host. The chip is slow for its size, and SPI as a target reaches 1.76 MHz. AI agents wrote the code and its tests. The debugger is mostly a program on the host.

Two auditors then compared the text with its sources and with the scripts behind the numbers. They checked about 300 numbers and found mistakes, some of them older than this round:

| The page said | What is true |
|---|---|
| 143.4 million random clocks | 71.7 million random ones, run once without and once with the lanes |
| 37.4 billion clocks on the boards | The same 7.5 billion on each of five boards |
| `i2c_target` has 93 words | 97, since the fix that the boards led to |
| 527 of 527 faults around the engines, 155 of 160 inside | The host port, the register map and the crossbar, and the engines without the lanes |
| The list has one weak spot | 23 slow protocols were also tested faster than in life, and a bug fix came after the hash |
| The rules took out three kinds of protocol | Also what needs too many pins, which is a limit of the chip |
| In the other 4 bugs the repaired function was not on the call stack | In two of them no function was repaired, but a macro and a table |
| 57 disagreements became rulings | Most were open questions, and one of them is still open |

The page also did not say that most runs of the debugger are simulation. All of this is corrected here, in the full version and in the form. No reader has seen the last changes.

## An eleventh round, From Byte to Code

The website became a documentation site, and the debugger got one name and one figure (D-89, D-90). All readers here are AI agents with a fresh context. None of them can say how a person would read it.

**Ten seconds on the first screen of the website,** two readers, one after the other. What is this, what is special about it, where would you click?

- **The first:** "It goes from a bad byte on a wire back to the line of source code. That is clear and memorable." But the headline was about a wrong byte, and the picture below it started with a UART. It said that they told different stories. This reader may have seen the project's `CLAUDE.md`.
- **Changed:** the layout starts with the stopped wire.
- **The second:** "The headline is strong and I got it straight away." It would click "Find the Line". It was not sure which processor was meant, and it said that the site looks like the documentation of a product, while the content is more of a competition entry.

**Five minutes for the new README, Overview and write-up,** three readers: a judge with thirty entries, a hardware engineer who doubts everything, and a software engineer who has never seen a bus.

| | Judge | Hardware engineer | Software engineer |
|---|---|---|---|
| Remembers | The frozen bus with the 21, the sealed list, a student without a lab | The 21 and line 30, the sealed list, the slow wire: "that story made me trust the author" | The 21 and line 30, the sealed list, the post office |
| Unique | "The wire-to-source debugger" | The combination, on hardware that was frozen first. Each part alone is old | "A breakpoint on a wire that ends in a call stack" |
| Does not believe | The headline says "the line", and on bugs of others it is "a list of suspects" | That the debugger is "one of those programs", when most of it is on the host | The same headline, against 6 of 18 |

- **All three stumbled over one thing.** The memory sends the 21, and the line that wrote it ran earlier. The figure went straight from the held byte to that line. Now its arrow says "back to the write", and the text says that the memory only returns what it was told to store.
- **Also changed:** the Overview says that part of the debugger runs on a computer next to the chip, and that you say which byte is wrong. The pages say that no JTAG was used on the boards, and that a later repair of the breakpoint program has not run on one. The README has the 48 seconds. "Politely" is explained: with a pause that the protocol allows.
- **Not answered by words:** the headline still says "the line". That is true for the thermostat and for the random programs. For the bugs of others it is the call stack in 14 of 18, and the text next to it says so. A cheap microcontroller could hold a clock line too, and the [explainer](explainers/22-from-the-wire-to-the-code.md#without-the-chip) says that nobody has tried it here.

**Then one more reader compared the changed sentences with their sources,** by its own estimate about 190 sentences and 60 numbers. It counted the table of the 18 bugs again and got the same. It found these mistakes, and they are corrected:

| The page said | What is true |
|---|---|
| I learned the cause of the 58 misses after the first run | I had written it down before that run |
| Two of the six repaired programs had run on the boards | Two had talked to Linux there. All six were in the replays |
| Both of the programs for `pymodbus` and `ir-ctl` are from the sealed list | There are more than two. All are from it |
| One program goes from byte to code | Two do, and the host software |
| Nothing is lost while the bus is held | A controller can give up, and then a change can get lost |
| The other results in the README are simulation | Some rows were on boards, and they say so |
| The breakpoint on a serial line is simulation | It ran on five boards too |
| The chip has met one real part (two older pages) | A flash memory and an Ethernet part |

It could not check what depends on the date of the freeze, because its copy of the repository had no tag. No reader has seen the last changes.

## A twelfth round, the shorter README and the write-up

The README had just been cut to five results, and the write-up had a new section about Hardcaml. Three AI agents with a fresh context read them: a judge with five minutes, an FPGA engineer who doubts, and a student. They were not fully blind, because each got the project's `CLAUDE.md` in its context automatically.

**What they remembered.** All three: 37 protocols from a sealed list, and the wrong byte that is held on the wire until GDB names the line of C. The judge also kept the four engines that take turns, and the engineer called the slow data line on the real bus the most credible passage.

**What they called unique.** The judge: a chip that sits inside a live talk between two devices, stops it within the rules of the bus, and ties the byte to a call stack. The engineer: exams that the author could not pick, with the misses published.

**What they did not believe.** The judge and the student: that "learns" means one thing. The student: that I designed it, when AI wrote everything. The engineer had a list, below.

**Where they stopped.** The student gave up in section 6 of the write-up, at the paragraph about the `mux`. The judge could not tell which of two ways to build the lanes "bends further". The engineer's first question about the debugger was: why not a Pico? The write-up did not answer it.

**What did not hold.** Each point was compared with its source before a sentence changed:

| The page said | What is true |
|---|---|
| The hardware knows no protocol | None is built in, and no name is in the code. But the lanes have parts that suit some protocols, and one line state is there for USB |
| PIO leaves checksums to the processors | The DMA of the RP2040 can compute them. PIO leaves addition and tables to the processors |
| The chip must halt the processor in time | Only the hold is urgent. The host asks for the halt, and the chip carries the JTAG signals |
| The proofs miss only five planted faults | That is 155 of 160 in the engines, without the lanes. Outside the engine core it is 527 of 527. The lanes were judged by random tests |
| The last instruction of the UART is the stop bit | It is half of it. The next `pull` is the other half |
| An early layout had too many wires | Too many horizontal ones, for the one metal layer that carries them |

**True, but it left something out.** Now the pages say it:

- The sealed list ran on the gates of the layout without delays.
- 60 MHz counts on nominal wires, and is just missed with all wires 10% worse.
- Of the 407 recordings that sigrok can read, the chip hears every message in 373.
- On the real wire the chip also played the devices, and 942 of 1,000 stays the number to judge by.
- Analyzers and debuggers that trigger each other are old.

**Also changed:**

- The write-up says that a spare microcontroller could hold the wire too, and what Chameleon shows instead: a frozen chip can take on this job.
- The README says what is inside the chip, and names three limits of the debugger.
- The `mux` paragraph starts with what a `mux` is.
- Words such as FPGA, host, UART and JTAG are explained where they first appear. "Precheck", "shuttle" and "backend" are gone from the write-up.
- "Learned" had two meanings. Now the pages say when somebody wrote a new program, and when software on the host worked out the rules by listening.

**Left as it is:**

- The titles still say that the chip "learns". The sentences below them say how.
- Nobody has built the version with a spare microcontroller, so the pages do not say how well it would work.
- The README has no block diagram. The write-up has one, and the README was meant to stay short.
- To make room, the write-up lost the command sets of the public draw, the paragraph about the translator, the fault count of sigrok's decoders, the replays on the boards, the proof that the netlist is the design, the test with broken gates and the 12 minutes of the AI agent with the guide. All of them are in the [full version](writeup-full.md) or on their own pages.

One more agent compared every changed sentence with its source.

## A thirteenth round, the new parts of the debugger

On 2027-01-01 the pages had got the results of one long day: who computed a byte, an I2C block, `suspect`, and a test of whether the tool is needed. Three AI agents with a fresh context read them: a judge with five minutes, an FPGA engineer who doubts, and a first-year student. A fourth one compared about 60 new numbers with the raw files. They were not fully blind, because each got the project's `CLAUDE.md` in its context automatically.

**What they remembered.** The judge: the held byte that leads to a line of C, the sealed list, 927 random protocols without a failure, and the slow data line that the simulation had missed. The judge would put the entry among the best four, "narrowly".

**The strongest reasons against it.** The judge: much of the memorable part is GDB, JTAG and software on the host, and a spare microcontroller might hold the clock line too. The engineer would not use the debugger on a product today, and would read the source first. My own test supports that for simple bugs.

**What was wrong,** and is corrected:

| The page said | What is true |
|---|---|
| A check of late hosts led to 26 faults, next to "85 faults, all but two fixed" | The 26 are not among the 85, and none of them is repaired |
| `suspect` found 17 of the 20 wrong bytes | Only 18 of the 20 bugs send a wrong byte. It stopped at 17 of these and named the missing byte in the other two bugs. The 17 were 14 before I repaired the score |
| With an I2C block the second run finds who computed the byte | That tool needs a program that moves the pins itself. With an I2C block only the sender is found |
| If the second run is another one, the answer is "I do not know" | Usually. And in the random I2C programs all 175 misses were a wrong line |
| The processor stands still, so its memory cannot change | DMA goes on and can write to it |
| The evidence page has every claim | Its new rows were missing in the commit that they read |

**True, but it left something out.** Now the pages say it:

- The repaired code is in the chain of 23 of 24 bugs, in 19 as the changed line or constant itself, and in 4 as another line of the same function.
- GDB was told the register and its right value before it stopped the 18 wrong bytes.
- HDMI-CEC of the sealed list was tested at 250 times its real rate, apart from one message.
- 10 of 10 against 7 of 10 readers could be chance, and for nine real bugs the source alone was enough.
- While the stand-in takes over, a few transfers end with an error.

**Words that stopped the student** have an explanation now, or are gone: nominal wires, Zephyr, I2C block, RTL, ELF file. [Your Driver](../demos/your-driver/README.md) says what `--regs` means and that you look for the wrong byte yourself.

**Left as it is:**

- The title says that the chip "learns" new protocols "after it is made", and none has been made. The pages below it say so.
- The README and the write-up still tell the same story twice, because many readers see only one of them.
- Nobody has compared the debugger with a logic analyzer and messages in a log.

## A stranger with the guide

An AI agent that had read nothing else got a fresh clone, [adding-a-protocol.md](adding-a-protocol.md) and the task to send to a TM1637 display, a two-wire bus that is not in the library. After 12 minutes its test passed at the chip's pins, 8 of them spent on the example of the guide. The program has 20 words. Its own decoder and sigrok's `i2c` with reversed bits read the same bytes, and a planted fault failed 4 of its 5 tests. It knew the bus from a description in the task and not from the data sheet. The program is not in the library.

It had to guess five things, and the guide says them now: where an open-drain wire goes on `uio`, what `pad_out` returns, how sigrok splits the first byte, which fault to plant, and how to mark the last byte. Two times in the guide were too short, and a clone with `--depth 1` failed a check. On 2027-01-01 [four more](../experiments/strangers/README.md) tried the guide after these changes, with protocols that a public random number had picked. All four finished in 33 to 50 minutes.
