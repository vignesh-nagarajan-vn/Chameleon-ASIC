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
No reader has been started yet.
<!-- end of results -->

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
