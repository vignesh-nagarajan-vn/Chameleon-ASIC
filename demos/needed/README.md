# When the Source Does Not Tell

In [the first test with blind readers](../real-bugs/blind.md), readers with only the source found every bug. So that test did not show that anybody needs the wire.
This is a harder one. In each case the mistake cannot be settled by reading, because what happens depends on things that are not in the source: what is stored in a device, and when something comes.

**These cases were made for that purpose**, four of the five by us. So the result will not say how often such mistakes happen. It will say whether the tool settles one when there is one.

## The rules

Written and committed before the search for cases, before any case was made, and before any reader was started.

### The cases

A case is one of these five kinds:

- **shared**: a buffer that somebody else fills before it is sent
- **stale**: an old value is used after it has changed
- **overwritten**: a function writes over a structure that is not its own
- **order**: at the start, things happen in the wrong order
- **thread**: a second thread uses the same device in between

A case needs all of this:

1. A wrong byte goes over the I2C bus. A script checks it, without looking at any line of the source.
2. The same symptom fits at least three places in the source, and the source alone does not say which of them it was.
3. The program has several files and a few hundred lines. It always does the same on the simulated board.
4. The true lines are fixed in a file before the first reader starts.

**Public bugs come first.** [`search.py`](search.py) looks at Zephyr, NuttX, RIOT and esp-idf-lib, at the same states of their history as [the author exam](../author/exam/list.md#the-rule) and [`riot.md`](../real-bugs/riot.md). It takes a fix if

- it changes one `.c` file of a driver, by at most 40 lines, and that file mentions I2C;
- its message has one of these words: *stale*, *race*, *shared buffer*, *overwrite* or *overwritten*, *clobber*, *out of sync*, *init order* or *initialization order*, *reentrant*, *shadow*, *cached*.

I read the newest 15 of each project, so 60 at most, and no more. A fix for a memory-safety bug is out, and is not named.
If a public bug meets the four points above, it is a case. Where none does, I plant one in a program of my own, and the table says so.

The aim is six cases. Four are the least. A case is thrown out before the first reader starts if the wrong byte does not appear, or if the debugger itself does not start with it. It is not thrown out because the tool gives no answer.

### The readers

The readers are AI agents (Claude), and not people. Each one is fresh, gets one case, and has one try. There are two groups, with two readers each for every case:

| | TOOL | SOURCE |
|---|---|---|
| The complete source, and what the registers of the devices mean | yes | yes |
| The symptom, as a user says it | yes | yes |
| What is stored in the devices, and when things happen | only what it finds with GDB | no, and the text says so |
| `./gdb.sh`, a session with GDB on the simulated board | at most 6 | no |
| Looking at the source | without a limit | without a limit |

Both get the same question: **which line did it?** That is the line that made the wrong value, or that put it where it was sent from, in the run that the user saw. It is not the question of what else could be better in this program.
Both end with one line of the source and with how sure they are, from 0 to 100.

### The scoring

`score.py` compares the line with the true lines. There are one to four for each case, because some mistakes have two ends, such as taking a copy and writing it back. They are all in one function.

- **The number that counts:** the answers that name a true line, for each group.
- The second number: the answers in the right function.
- Next to them: how sure the readers were when they were right, and when they were wrong.

Every reader that is started is in the table. A reader that gives no answer counts as wrong. A reader is started again only if its session broke for a cause outside of the test, and the page says so.

A source reader can name a real weakness that did not act in this run. That counts as wrong here, and the page has to say that such an answer is not useless.

**The page is published also if SOURCE wins**, or if both do equally well.

### What I expect

With two readers in each group for every case: TOOL names a true line in 9 of 10, SOURCE in 3 of 10. I expect SOURCE to be less sure, and to say so.
I know the tool, and I make the cases. Nobody should take this for a neutral test. What speaks for it is that the rules, the cases and the true lines stand in the history before the first answer.

## The cases

Written after the rules, and before any reader was started. I am an AI too (Claude Code), and not one of the readers.

**The public search gave one case.** It found 21 fixes: 15 of Zephyr, where the limit ended it, 3 of NuttX, 2 of RIOT and 1 of esp-idf-lib. One fits: [`3e56dc6816`](https://github.com/zephyrproject-rtos/zephyr/commit/3e56dc681647dd27403009b19aa97fb1bd5b1b52), a buffer that all threads share in an LED driver. The others change how a reading is converted, a bus driver for another processor, the answer to the caller, or a byte that the rule about the same symptom in three places leaves out.

So there are five cases, one of each kind: the driver of that fix in a program of ours, and four that are planted in programs of ours. The aim was six. A second case of one kind would have been hurried.

| Case | The program | Files of C | Lines |
|---|---|---|---|
| `relays` | the controller of a small greenhouse | 10 | 536 |
| `station` | a monitor for the temperature of a room | 10 | 460 |
| `panel` | the front panel of a machine | 9 | 499 |
| `matrix` | a panel with a running text, a level meter, lamps in the keys and a few other lamps | 10 | 481 |
| `lights` | the lamps at a front door | 12 | 897 |

What all of them have in common:

- **The same weakness stands in several places, or several parts do the same thing in their own way.** Any of them can give what the user sees. What is stored in the EEPROM, what the devices answer, and how late they are decides which one it is.
- The user's words do not hold the wrong byte. They say what somebody sees.
- The true line of each case, and the byte, are in [`truth.toml`](truth.toml), which the readers do not get.

**What was checked:** `bytes.py` runs each program twice on the simulated board. The wrong byte goes over the bus in 5 of 5, and both runs are the same. No case was thrown out.

**What I saw before the readers:** I started the debugger with each case, to see that it works there. That also showed me what `monitor author` says at the wrong byte. In `lights` it does not name the true line. No case was changed or thrown out for its answer. These changes were made while the debugger was tried:

- The programs are shorter than at first, and the threads have small stacks. The session of a reader would have taken too long.
- A session may take 20 minutes, and not 10.

**What is easier here than in a real product:** the programs move the two pins themselves, with no I2C block, no interrupts and no DMA. The threads change only when one of them waits, and the kernel's time stands still while one works. So every run is the same, and the second run of `monitor author` can follow. Its [limits](../author/README.md#what-it-does-not-do) say what it cannot do.

## Results

<!-- results: score.py --write -->
| Group | Readers | Named a true line | Named the right function | How sure, when the line was true | How sure, when it was not |
|---|---|---|---|---|---|
| TOOL | 10 | **10 of 10** | 10 of 10 | 96 | no such reader |
| SOURCE | 10 | **7 of 10** | 7 of 10 | 62 | 43 |

| Case | Reader | Sessions | The line it named | A true line? | The right function? | Sure | What it said |
|---|---|---|---|---|---|---|---|
| `relays` | TOOL 1 | 4 | src/air.c:16 | **Yes** | Yes | 96 | After the vent pulse, air() writes back the relay states it saved before its sleep, which switches on the heater and inner fan that climate() had switched off meanwhile. |
| `relays` | TOOL 2 | 3 | src/air.c:16 | **Yes** | Yes | 96 | After its vent pulse, `air()` wrote back the copy of all relays it had saved before the pulse, which undid the heater-off and fan-off that `climate()` had sent meanwhile. |
| `relays` | SOURCE 1 |  | src/lamp.c:18 | **No** | No | 36 | The lamp thread saved the state of all relays while heater and fan were on, slept while the lamp was lit, and then wrote that old state back after the climate thread had turned both off. |
| `relays` | SOURCE 2 |  | src/air.c:16 | **Yes** | Yes | 40 | The air-change thread saved the state of all relays while heater and inner fan were on, slept while climate() switched them off, and then wrote the old state back, which switched both on again for good. |
| `station` | TOOL 1 | 1 | src/average.c:9 | **Yes** | Yes | 99 | The EEPROM sets an averaging window of 11 samples, but the array holds 6, so the 11th sample (24 degrees) is written over `station.alarm` and sent to the sensor as its limit. |
| `station` | TOOL 2 | 2 | src/average.c:9 | **Yes** | Yes | 98 | With a window of 11 from the EEPROM, the 11th temperature sample is stored past the end of samples[6], onto station.alarm, so the sensor gets 24 degrees as its limit instead of 45. |
| `station` | SOURCE 1 |  | src/average.c:9 | **Yes** | Yes | 77 | The averaging window from the EEPROM is larger than the 6 places of `samples`, so the 11th sample (24 degrees) is written past the array onto `station.alarm` and replaces the 45. |
| `station` | SOURCE 2 |  | src/average.c:9 | **Yes** | Yes | 75 | The averaging window from the EEPROM is larger than the 6 places of `samples`, so the 11th temperature reading (24) is written past the array onto `station.alarm`, and the sensor gets 24 instead of 45 as its limit. |
| `panel` | TOOL 1 | 1 | src/resume.c:27 | **Yes** | Yes | 98 | The clock chip was ready late, so `resume_start` ran after `settings_start` and replaced the user's brightness of 208 with the old remembered value 22. |
| `panel` | TOOL 2 | 2 | src/resume.c:27 | **Yes** | Yes | 98 | The clock was not ready at first, so `resume_start()` ran again after the settings were loaded and replaced the user's brightness of 208 with the old value 22 from the clock's memory. |
| `panel` | SOURCE 1 |  | src/light.c:25 | **No** | No | 50 | The light sensor was not ready on its first turn, so its part ran again after the settings were loaded and replaced the user's bright value with a dark guess from the light in the room. |
| `panel` | SOURCE 2 |  | src/light.c:25 | **No** | No | 42 | The light sensor was not ready at its first turn, so `light_start()` ran again after `settings_start()` and replaced the user's bright setting with its low guess from a dim room. |
| `matrix` | TOOL 1 | 2 | src/dimmer.c:18 | **Yes** | Yes | 95 | While the meter waited for the bus between choosing its bank and writing its bar, the dimmer replaced bank 1 with the function bank (0x0B), so that bar went to the wrong bank and the visible one stood still for a step. |
| `matrix` | TOOL 2 | 3 | src/dimmer.c:18 | **Yes** | Yes | 90 | The dimmer thread switched the matrix controller to the function bank (0x0B) between the meter's bank selection and its row write, so one bar update went into the wrong bank and the meter stood still for a step. |
| `matrix` | SOURCE 1 |  | src/dimmer.c:18 | **Yes** | Yes | 52 | After the temperature measurement had held up the bus, the dimmer chose the function bank between the meter's bank message and its bar message, so one bar went to the function bank and the old bar stayed. |
| `matrix` | SOURCE 2 |  | src/dimmer.c:18 | **Yes** | Yes | 55 | While the temperature measurement held the bus, the meter and the dimmer queued up, and the dimmer's choice of the function bank came between the meter's bank choice and its bar, so the bar was written to the wrong bank and the old one stayed. |
| `lights` | TOOL 1 | 3 | src/drivers/led/lp50xx.c:181 | **Yes** | Yes | 92 | While mood()'s porch message waited for the bus in the LED driver's shared chan_buf, another thread's call for the battery lamp overwrote its register number (0x0B became 0x11), so the second porch lamp's blue was written to the door lamp. |
| `lights` | TOOL 2 | 2 | src/drivers/led/lp50xx.c:181 | **Yes** | Yes | 93 | While mood() waited for the bus, night()'s call of the LED driver overwrote the register number in the shared buffer chan_buf (0x0B became 0x11), so the night blue of the second porch lamp was sent to the door lamp. |
| `lights` | SOURCE 1 |  | src/drivers/led/lp50xx.c:181 | **Yes** | Yes | 72 | While the porch thread waited for the bus with its message in the driver's shared `chan_buf`, another thread's lamp write (the battery's) replaced the start register with that of the battery lamp, so the porch's second blue colour landed on the door lamp. |
| `lights` | SOURCE 2 |  | src/drivers/led/lp50xx.c:181 | **Yes** | Yes | 66 | While `mood` waited for the bus with its porch message in the driver's shared `chan_buf`, another thread's write for the battery lamp replaced the start register in it, so the blue of the second porch lamp was sent to the door lamp, which is never rewritten while the door stays closed. |

### The true lines

| Case | Kind | From | What did it | The other places |
|---|---|---|---|---|
| `relays` | stale | planted | `src/air.c`, line 13 or 16. The thread copies the state of all relays, waits, and writes the copy back. The heater and its fan went off in between. | `water.c`, `lamp.c` and `horn.c` do the same with their own relays. What is set in the EEPROM and the temperature decide which one hits. |
| `station` | overwritten | planted | `src/average.c`, line 9 or 10. The average is set to 11 samples, and there is room for 6. The last one lands on the limit of the alarm. | The number of days in `peaks.c` and the length of the table in `corrections.c` can do it too, and the night and the radio set the limit in their own ways. |
| `panel` | order | planted | `src/resume.c`, line 27. The clock is ready last, so the brightness from before the loss of power covers the one of the menu. | `display.c`, `power.c` and `light.c` set a dim value too, and each of them can be late. |
| `matrix` | thread | planted | `src/dimmer.c`, line 18. The thread chooses its own bank after the meter has chosen one, and before the meter sends its bar. | `text.c`, `keys.c` and `status.c` choose a bank in the same way. When each has its turn is in the EEPROM. |
| `lights` | shared | [a fix in Zephyr](https://github.com/zephyrproject-rtos/zephyr/commit/3e56dc681647dd27403009b19aa97fb1bd5b1b52), the program around it is ours | `src/drivers/led/lp50xx.c`, line 181 or 182 or 184. The driver builds each message in one buffer for all threads. While the first one waits for the bus, another one fills it. | `night.c` can make the dark colour blue, `colour.c` gives all threads the same three bytes, and `mood.c` lights as many lamps as the EEPROM says. |
<!-- end of results -->

### What came out, next to what I expected

- **Reading was better than I thought: 7 of 10, and not 3.** In `station` and `lights` both source readers worked the whole story out from the source, and gave it 66 to 77 of 100. So I did not reach my aim there: the source says more than I had believed when I made these two cases.
- **Where several places fit equally well, reading became a guess.** In `relays` and `panel` the source readers named the right kind of mistake, and the wrong one of four places in 3 of 4 answers. They said so themselves: they were 36 to 50 sure. The one that was right in `relays` was 40 sure.
- **With the tool, 10 of 10, and sure: 90 to 99.** It took 1 to 4 sessions of the 6. So what the tool adds here is mostly the end of the doubt, and not the idea.
- Ten readers in each group are few. 10 against 7 alone could be chance.

**What else happened.** All twenty gave an answer, and nobody was started twice. The computer was busy with other work, so a session took up to 20 minutes. Six sessions of TOOL readers ended without a result, because the reader had stopped waiting. They count as used. I searched the commands of all readers for the folder of this repository, and none had opened it. Every agent here also gets this project's `CLAUDE.md` in its context by itself. It describes the debugger, and said nothing about these five programs. The rules of this page were committed before the search for cases, and pushed to `main` after it, but before any reader.

## What this does not show

- **How often this happens.** The cases are made so that reading does not settle them. In [nine bugs of Zephyr](../real-bugs/blind.md), which others made, reading was enough in all nine.
- **That a source reader is useless.** It can name a real weakness that did not act in this run. That counts as wrong here, and repairing it would still be right.
- **That it needs this tool.** A log with the time of each message, or a debugger without the wire, could settle some of these too. Only reading was compared.
- **A closed room.** The readers are told to stay in their folder. Nothing forces them to.
- **People.** The readers are AI agents.

## Run it

```
demos/needed/build.sh                    the board and the five programs
python3 demos/needed/bytes.py            the wrong bytes, about a minute
python3 demos/needed/readers.py FOLDER   the folders of the readers, outside of this repository
python3 demos/needed/score.py --collect FOLDER && python3 demos/needed/score.py --write
```

The prompt for a reader is its file `TASK.md`, made from [`task.md`](task.md) and [`how-tool.md`](how-tool.md) or [`how-source.md`](how-source.md), with what the user says from [`cases.toml`](cases.toml). The last message of a reader goes into `answer.txt` in its folder, before the scoring.
It needs what [the author exam](../author/exam/list.md#run-it) needs, and OpenOCD and `gdb-multiarch`.
